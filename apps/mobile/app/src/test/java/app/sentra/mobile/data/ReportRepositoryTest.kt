package app.sentra.mobile.data

import app.sentra.mobile.data.db.ReportDao
import app.sentra.mobile.data.db.ReportEntity
import app.sentra.mobile.data.gateway.Envelope
import app.sentra.mobile.data.model.DeliveryState
import app.sentra.mobile.data.model.DemoData
import app.sentra.mobile.data.model.IncidentCategory
import app.sentra.mobile.data.model.Priority
import app.sentra.mobile.data.model.ReportType
import app.sentra.mobile.data.transport.MessageTransport
import app.sentra.mobile.data.transport.SendOutcome
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Clock
import java.time.Duration
import java.time.Instant
import java.time.ZoneId
import java.time.ZoneOffset

private class FakeReportDao : ReportDao {
    val rows = MutableStateFlow<List<ReportEntity>>(emptyList())
    override suspend fun insert(report: ReportEntity): Long {
        if (rows.value.any { it.eventId == report.eventId && it.id == report.id }) return -1
        rows.value = rows.value + report
        return 1
    }
    override suspend fun get(eventId: String, id: String) = rows.value.firstOrNull { it.eventId == eventId && it.id == id }
    override fun observeMine(eventId: String, me: String): Flow<List<ReportEntity>> =
        rows.map { l -> l.filter { it.eventId == eventId && it.senderId == me }.sortedByDescending { it.createdAt } }
    override suspend fun dueOutbox(eventId: String, me: String, now: Instant, limit: Int) =
        rows.value.filter { it.eventId == eventId && it.senderId == me && it.state == DeliveryState.QUEUED && !it.nextAttemptAt.isAfter(now) }
            .sortedWith(compareBy({ if (it.type == "sos") 0 else 1 }, { it.priority.rank }, { it.createdAt })).take(limit)
    override suspend fun setState(eventId: String, id: String, state: DeliveryState, hubPersisted: Boolean, lastError: String?) =
        update(id) { it.copy(state = state, hubPersisted = it.hubPersisted || hubPersisted, lastError = lastError) }
    override suspend fun scheduleRetry(eventId: String, id: String, attempts: Int, nextAttemptAt: Instant, lastError: String?) =
        update(id) { if (it.state == DeliveryState.QUEUED) it.copy(attempts = attempts, nextAttemptAt = nextAttemptAt, lastError = lastError) else it }
    private fun update(id: String, f: (ReportEntity) -> ReportEntity) { rows.value = rows.value.map { if (it.id == id) f(it) else it } }
}

private class RecordingTransport(var outcome: (Envelope) -> SendOutcome) : MessageTransport {
    val sent = mutableListOf<Envelope>()
    override suspend fun send(envelope: Envelope): SendOutcome { sent += envelope; return outcome(envelope) }
}

private class TestClock(var now: Instant) : Clock() {
    override fun instant() = now
    override fun getZone(): ZoneId = ZoneOffset.UTC
    override fun withZone(zone: ZoneId?) = this
}

class ReportRepositoryTest {
    private val start = Instant.parse("2026-12-12T10:00:00Z")
    private val clock = TestClock(start)
    private val dao = FakeReportDao()
    private val transport = RecordingTransport { SendOutcome.Retry("no_path") }
    private val repo = ReportRepository(dao, transport, DemoData.identities.first(), clock = clock)
    private val main = DemoData.zones.first { it.short == "MAIN" }.id

    @Test fun sosIsSavedLocallyBeforeAnyTransportAndStaysPendingOffline() = runBlocking {
        val sos = repo.sos()
        val stored = dao.rows.value.single()
        assertEquals(sos.id, stored.id)
        assertEquals("sos", stored.type)
        assertEquals(Priority.CRITICAL, stored.priority)
        assertEquals(DeliveryState.QUEUED, stored.state) // offline: rămâne în așteptare, nu „primit”
        assertFalse(stored.hubPersisted)
        assertEquals(1, transport.sent.size)
    }

    @Test fun sosEnvelopeFollowsGatewayFormat() = runBlocking {
        repo.sos(description = "Cad din picioare", zoneId = main)
        val e = transport.sent.single()
        assertEquals("sos", e.type)
        assertEquals("critical", e.priority)
        assertEquals(null, e.channelId); assertEquals(null, e.recipientId)
        val p = JSONObject(e.payload)
        assertEquals("Cad din picioare", p.getString("description"))
        assertEquals(main, p.getJSONObject("location").getString("zone_id"))
        assertFalse(p.has("category"))
    }

    @Test fun sosWithoutDetailsHasEmptyPayloadSoHubUsesLastPosition() = runBlocking {
        repo.sos()
        assertEquals("{}", transport.sent.single().payload)
    }

    @Test fun incidentEnvelopeHasCategoryAndDescription() = runBlocking {
        repo.reportIncident(IncidentCategory.FIRE_SAFETY, "  Fum la generatorul food truck-ului ", null, Priority.CRITICAL)
        val e = transport.sent.single()
        assertEquals("incident_report", e.type)
        val p = JSONObject(e.payload)
        assertEquals("fire_safety", p.getString("category"))
        assertEquals("Fum la generatorul food truck-ului", p.getString("description"))
        assertFalse(p.has("location"))
        assertFalse(p.has("incident_id")) // hub-ul derivă ID-ul incidentului din message_id
    }

    @Test fun blankIncidentIsRejectedLocally() = runBlocking {
        assertTrue(runCatching { repo.reportIncident(IncidentCategory.MEDICAL, "   ", null, Priority.URGENT) }.isFailure)
        assertTrue(dao.rows.value.isEmpty())
    }

    @Test fun pendingSosIsDeliveredLaterWithTheSameId() = runBlocking {
        val sos = repo.sos()
        transport.outcome = { SendOutcome.Relayed(hubPersisted = true) }
        clock.now = start.plusSeconds(5)
        assertEquals(1, repo.flushOutbox())
        val stored = dao.rows.value.single()
        assertEquals(DeliveryState.RELAYED, stored.state)
        assertTrue(stored.hubPersisted)
        assertEquals(listOf(sos.id, sos.id), transport.sent.map { it.messageId })
    }

    @Test fun gatewayQueueIsNotShownAsHubReceived() = runBlocking {
        transport.outcome = { SendOutcome.Relayed(hubPersisted = false) } // gateway: "queued"
        repo.sos()
        val stored = dao.rows.value.single()
        assertEquals(DeliveryState.RELAYED, stored.state)
        assertFalse(stored.hubPersisted)
    }

    @Test fun sosIsSentBeforeOtherReports() = runBlocking {
        repo.reportIncident(IncidentCategory.LOGISTICS, "Lipsesc pahare", null, Priority.LOW)
        repo.reportIncident(IncidentCategory.MEDICAL, "Pacient", null, Priority.URGENT)
        repo.sos()
        transport.sent.clear()
        clock.now = start.plusSeconds(5)
        repo.flushOutbox()
        assertEquals(listOf("sos", "incident_report", "incident_report"), transport.sent.map { it.type })
        assertEquals("urgent", transport.sent[1].priority)
    }

    @Test fun rejectedReportShowsReasonAndExpiredIsNotSent() = runBlocking {
        transport.outcome = { SendOutcome.Rejected("report_needs_category_and_description") }
        repo.reportIncident(IncidentCategory.OTHER, "x", null, Priority.NORMAL)
        assertEquals("report_needs_category_and_description", dao.rows.value.single().lastError)
        assertEquals(DeliveryState.FAILED, dao.rows.value.single().state)

        transport.outcome = { SendOutcome.Retry("no_path") }
        repo.sos()
        transport.sent.clear()
        clock.now = start.plus(ReportRepository.ttl(ReportType.SOS)).plus(Duration.ofSeconds(1))
        repo.flushOutbox()
        assertTrue(transport.sent.isEmpty())
        assertEquals(DeliveryState.EXPIRED, dao.rows.value.first { it.type == "sos" }.state)
    }
}
