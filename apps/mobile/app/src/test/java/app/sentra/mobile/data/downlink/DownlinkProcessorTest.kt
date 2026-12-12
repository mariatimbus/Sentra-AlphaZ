package app.sentra.mobile.data.downlink

import app.sentra.mobile.data.ChatRepository
import app.sentra.mobile.data.IncidentRepository
import app.sentra.mobile.data.db.IncidentDao
import app.sentra.mobile.data.db.IncidentEntity
import app.sentra.mobile.data.db.MessageDao
import app.sentra.mobile.data.db.MessageEntity
import app.sentra.mobile.data.gateway.Envelope
import app.sentra.mobile.data.gateway.HubKey
import app.sentra.mobile.data.model.DeliveryState
import app.sentra.mobile.data.model.DemoData
import app.sentra.mobile.data.model.IncidentStatus
import app.sentra.mobile.data.transport.MessageTransport
import app.sentra.mobile.data.transport.SendOutcome
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.emptyFlow
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Clock
import java.time.Instant
import java.time.ZoneId
import java.time.ZoneOffset

internal class FakeIncidentDao : IncidentDao {
    val rows = MutableStateFlow<List<IncidentEntity>>(emptyList())
    override suspend fun get(eventId: String, id: String) = rows.value.firstOrNull { it.eventId == eventId && it.id == id }
    override suspend fun insert(incident: IncidentEntity): Long {
        if (get(incident.eventId, incident.id) != null) return -1
        rows.value = rows.value + incident; return 1
    }
    override suspend fun update(incident: IncidentEntity) {
        rows.value = rows.value.map { if (it.eventId == incident.eventId && it.id == incident.id) incident else it }
    }
    override fun observe(eventId: String): Flow<List<IncidentEntity>> = rows.map { l -> l.filter { it.eventId == eventId } }
    override suspend fun dueAcks(eventId: String, now: Instant, limit: Int) =
        rows.value.filter { it.eventId == eventId && it.ackState == DeliveryState.QUEUED && !it.ackNextAttemptAt.isAfter(now) }.take(limit)
    override suspend fun setAckState(eventId: String, id: String, ackMessageId: String, state: DeliveryState, hubPersisted: Boolean, lastError: String?) =
        upd(id, ackMessageId) { it.copy(ackState = state, ackHubPersisted = it.ackHubPersisted || hubPersisted, ackLastError = lastError) }
    override suspend fun scheduleAckRetry(eventId: String, id: String, ackMessageId: String, attempts: Int, next: Instant, lastError: String?) =
        upd(id, ackMessageId) { if (it.ackState == DeliveryState.QUEUED) it.copy(ackAttempts = attempts, ackNextAttemptAt = next, ackLastError = lastError) else it }
    private fun upd(id: String, ack: String, f: (IncidentEntity) -> IncidentEntity) {
        rows.value = rows.value.map { if (it.id == id && it.ackMessageId == ack) f(it) else it }
    }
}

private class MemMessageDao : MessageDao {
    val rows = mutableListOf<MessageEntity>()
    override suspend fun insert(message: MessageEntity): Long =
        if (rows.any { it.eventId == message.eventId && it.id == message.id }) -1 else { rows += message; 1 }
    override suspend fun insertAll(messages: List<MessageEntity>) = messages.forEach { insert(it) }
    override suspend fun count() = rows.size
    override suspend fun get(eventId: String, id: String) = rows.firstOrNull { it.eventId == eventId && it.id == id }
    override fun observeEvent(eventId: String) = emptyFlow<List<MessageEntity>>()
    override fun observeChannel(eventId: String, channelId: String) = emptyFlow<List<MessageEntity>>()
    override fun observeDirect(eventId: String, me: String, peer: String) = emptyFlow<List<MessageEntity>>()
    override suspend fun dueOutbox(eventId: String, me: String, now: Instant, limit: Int) = emptyList<MessageEntity>()
    override suspend fun setState(eventId: String, id: String, state: DeliveryState, hubPersisted: Boolean, lastError: String?) = Unit
    override suspend fun scheduleRetry(eventId: String, id: String, attempts: Int, nextAttemptAt: Instant, lastError: String?) = Unit
    override suspend fun deleteFinishedBefore(eventId: String, cutoff: Instant) = 0
}

internal class FixedClock(var now: Instant) : Clock() {
    override fun instant() = now
    override fun getZone(): ZoneId = ZoneOffset.UTC
    override fun withZone(zone: ZoneId?) = this
}

internal class MemCursor : DownlinkProcessor.Cursor {
    var value = 0L
    override fun get() = value
    override fun set(seq: Long) { value = seq }
}

/** Date reale: o asignare semnată de hub-ul pornit în modul Demo și cheia lui publică (resources/downlink). */
class DownlinkProcessorTest {
    private fun resource(name: String) = javaClass.classLoader!!.getResource("downlink/$name")!!.readText()
    private val record = JSONObject(resource("assignment.json"))
    private val hubKey = HubKey.parse(resource("hub-key.pem"))
    private val clock = FixedClock(Instant.parse(record.getJSONObject("envelope").getString("created_at")).plusSeconds(1))
    private val ioana = DemoData.identities.first { it.id.endsWith("0301") }
    private val noTransport = object : MessageTransport {
        override suspend fun send(envelope: Envelope) = SendOutcome.Retry("no_path")
    }
    private val incidentDao = FakeIncidentDao()
    private val cursor = MemCursor()

    private fun processor(me: app.sentra.mobile.data.model.StaffMember = ioana, key: HubKey? = hubKey) = DownlinkProcessor(
        me = me, hubKey = { key },
        incidents = IncidentRepository(incidentDao, noTransport, me, clock = clock),
        chat = ChatRepository(MemMessageDao(), noTransport, me, clock = clock),
        cursor = cursor, clock = clock,
    )

    @Test fun realHubAssignmentVerifiesAndIsStored() = runBlocking {
        val r = processor().process(record)
        assertTrue(r.toString(), r is DownlinkResult.NewAssignment)
        val row = incidentDao.rows.value.single().toModel()
        assertEquals(IncidentStatus.ASSIGNED, row.status)
        assertEquals("TEST downlink: persoană leșinată la Main Stage", row.description) // diacritice din ă
        assertEquals("00000000-0000-0000-0000-000000000201", row.zoneId)
        assertEquals(2, row.version)
        assertEquals(1L, cursor.value)
    }

    @Test fun sameAssignmentTwiceIsIgnored() = runBlocking {
        processor().process(record)
        assertEquals(DownlinkResult.Ignored("old_version"), processor().process(record))
        assertEquals(1, incidentDao.rows.value.size)
    }

    @Test fun tamperedPayloadFailsSignature() = runBlocking {
        val bad = JSONObject(record.toString())
        val env = bad.getJSONObject("envelope")
        env.put("payload", env.getString("payload").replace("Main Stage", "Parcare"))
        assertEquals(DownlinkResult.Ignored("bad_hub_signature"), processor().process(bad))
        assertTrue(incidentDao.rows.value.isEmpty())
    }

    @Test fun withoutHubKeyNothingIsTrusted() = runBlocking {
        assertEquals(DownlinkResult.Ignored("no_hub_key"), processor(key = null).process(record))
    }

    @Test fun assignmentForSomeoneElseIsIgnored() = runBlocking {
        val radu = DemoData.identities.first { it.id.endsWith("0302") }
        assertEquals(DownlinkResult.Ignored("not_for_me"), processor(me = radu).process(record))
    }

    @Test fun expiredEnvelopeIsIgnored() = runBlocking {
        clock.now = Instant.parse(record.getJSONObject("envelope").getString("expires_at")).plusSeconds(1)
        assertEquals(DownlinkResult.Ignored("expired"), processor().process(record))
    }

    @Test fun acceptQueuesSignedIncidentAckWithVersion() = runBlocking {
        processor().process(record)
        val sent = mutableListOf<Envelope>()
        val repo = IncidentRepository(incidentDao, object : MessageTransport {
            override suspend fun send(envelope: Envelope): SendOutcome { sent += envelope; return SendOutcome.Relayed(hubPersisted = true) }
        }, ioana, clock = clock)
        val id = incidentDao.rows.value.single().id
        val after = repo.decide(id, accepted = true, reason = null)
        val e = sent.single()
        assertEquals("incident_ack", e.type)
        val p = JSONObject(e.payload)
        assertEquals(id, p.getString("incident_id"))
        assertTrue(p.getBoolean("accepted"))
        assertEquals(2, p.getInt("expected_version"))
        assertFalse(p.has("reason"))
        assertNotNull(after.ack)
        assertEquals(DeliveryState.RELAYED, after.ack!!.state)
        assertTrue(after.ack!!.hubPersisted)
    }

    @Test fun declineNeedsReason() = runBlocking {
        processor().process(record)
        val repo = IncidentRepository(incidentDao, noTransport, ioana, clock = clock)
        val id = incidentDao.rows.value.single().id
        assertTrue(runCatching { repo.decide(id, accepted = false, reason = " ") }.isFailure)
        val queued = repo.decide(id, accepted = false, reason = "Sunt la alt pacient")
        assertEquals(DeliveryState.QUEUED, queued.ack!!.state) // offline: rămâne pe telefon, nu „trimis”
    }

    @Test fun laterUpdateChangesStatusAndOlderOneDoesNot() = runBlocking {
        processor().process(record)
        val repo = IncidentRepository(incidentDao, noTransport, ioana, clock = clock)
        val id = incidentDao.rows.value.single().id
        assertTrue(repo.applyUpdate(id, 3, "acknowledged", stillAssigned = true))
        assertFalse(repo.applyUpdate(id, 3, "in_progress", stillAssigned = true))
        assertTrue(repo.applyUpdate(id, 5, "resolved", stillAssigned = false))
        val row = incidentDao.rows.value.single().toModel()
        assertEquals(IncidentStatus.RESOLVED, row.status)
        assertFalse(row.stillAssigned)
    }
}
