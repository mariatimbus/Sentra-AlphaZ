package app.sentra.mobile.data

import app.sentra.mobile.data.db.ReportDao
import app.sentra.mobile.data.db.ReportEntity
import app.sentra.mobile.data.gateway.Envelope
import app.sentra.mobile.data.model.DeliveryState
import app.sentra.mobile.data.model.DemoData
import app.sentra.mobile.data.model.IncidentCategory
import app.sentra.mobile.data.model.MAX_REPORT_LENGTH
import app.sentra.mobile.data.model.Priority
import app.sentra.mobile.data.model.Report
import app.sentra.mobile.data.model.ReportType
import app.sentra.mobile.data.model.StaffMember
import app.sentra.mobile.data.model.canMoveTo
import app.sentra.mobile.data.model.retryDelay
import app.sentra.mobile.data.transport.MessageTransport
import app.sentra.mobile.data.transport.SendOutcome
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map
import java.time.Clock
import java.time.Duration
import java.util.UUID

/**
 * Raportare manuală și SOS (handoff M1-H4). Merge fără AI (M3) și fără conexiune:
 * raportul e salvat pe telefon înainte de orice trimitere și pleacă pe orice drum disponibil (BLE sau Wi-Fi).
 */
class ReportRepository(
    private val dao: ReportDao,
    transport: MessageTransport,
    val me: StaffMember,
    private val eventId: String = DemoData.EVENT_ID,
    private val clock: Clock = Clock.systemUTC(),
) {
    private val outbox = OutboxSender(transport)

    fun observeMine(): Flow<List<Report>> = dao.observeMine(eventId, me.id).map { list -> list.map { it.toModel() } }

    suspend fun reportIncident(category: IncidentCategory, description: String, zoneId: String?, priority: Priority): Report {
        val text = description.trim()
        require(text.isNotEmpty() && text.length <= MAX_REPORT_LENGTH) { "Descrierea trebuie să aibă 1–$MAX_REPORT_LENGTH caractere." }
        return create(ReportType.INCIDENT, category, text, zoneId, priority)
    }

    /** SOS: mereu critic; descrierea și zona sunt opționale ca să fie trimis din doi pași. */
    suspend fun sos(description: String = "", zoneId: String? = null): Report =
        create(ReportType.SOS, null, description.trim().take(MAX_REPORT_LENGTH), zoneId, Priority.CRITICAL)

    /** Trimite rapoartele scadente din coadă, SOS primul. */
    suspend fun flushOutbox(): Int {
        val now = clock.instant()
        val due = dao.dueOutbox(eventId, me.id, now, ChatRepository.BATCH_LIMIT).map { it.toModel() }
        val (expired, live) = due.partition { now.isAfter(it.expiresAt) }
        expired.forEach { transition(it.id, DeliveryState.EXPIRED, lastError = "expired_before_send") }
        attempt(live)
        return live.size
    }

    private suspend fun create(type: ReportType, category: IncidentCategory?, text: String, zoneId: String?, priority: Priority): Report {
        val now = clock.instant()
        val report = Report(
            id = UUID.randomUUID().toString(),
            eventId = eventId,
            senderId = me.id,
            type = type,
            category = category,
            description = text,
            zoneId = zoneId,
            priority = priority,
            createdAt = now,
            expiresAt = now.plus(ttl(type)),
            state = DeliveryState.QUEUED,
        )
        dao.insert(ReportEntity.from(report)) // acceptare locală, înainte de orice trimitere
        attempt(listOf(report))
        return report
    }

    private suspend fun attempt(reports: List<Report>) =
        outbox.send(reports, id = { it.id }, envelope = { Envelope.forReport(it, keyId = "") }) { report, outcome ->
            when (outcome) {
                is SendOutcome.Relayed -> transition(report.id, DeliveryState.RELAYED, hubPersisted = outcome.hubPersisted)
                is SendOutcome.Rejected -> transition(report.id, DeliveryState.FAILED, lastError = outcome.reason)
                is SendOutcome.Retry -> {
                    val attempts = report.attempts + 1
                    dao.scheduleRetry(eventId, report.id, attempts, clock.instant().plus(retryDelay(attempts)), outcome.reason)
                }
            }
        }

    private suspend fun transition(id: String, next: DeliveryState, hubPersisted: Boolean = false, lastError: String? = null) {
        val current = dao.get(eventId, id) ?: return
        if (current.state.canMoveTo(next)) dao.setState(eventId, id, next, hubPersisted, lastError)
    }

    companion object {
        /**
         * Cât timp mai are rost să fie trimis un raport întârziat. Provizoriu, de stabilit cu echipa (handoff §9):
         * un SOS vechi de o oră nu mai e util ca alertă, dar un raport de incident rămâne relevant mai mult.
         */
        fun ttl(type: ReportType): Duration = when (type) {
            ReportType.SOS -> Duration.ofHours(1)
            ReportType.INCIDENT -> Duration.ofHours(2)
        }
    }
}
