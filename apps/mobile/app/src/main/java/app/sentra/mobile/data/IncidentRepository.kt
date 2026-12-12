package app.sentra.mobile.data

import app.sentra.mobile.data.db.IncidentDao
import app.sentra.mobile.data.db.IncidentEntity
import app.sentra.mobile.data.gateway.Envelope
import app.sentra.mobile.data.model.DeliveryState
import app.sentra.mobile.data.model.DemoData
import app.sentra.mobile.data.model.Incident
import app.sentra.mobile.data.model.IncidentStatus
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
 * Incidentele asignate mie (handoff M1-H5): le primesc de la hub (assignment / incident_update, semnate),
 * iar decizia mea (accept / refuz cu motiv) pleacă înapoi ca incident_ack, prin coadă, pe orice drum.
 * Confirmarea tehnică (hub-ul a primit decizia) e ținută separat de starea incidentului (hub-ul a acceptat-o).
 */
class IncidentRepository(
    private val dao: IncidentDao,
    transport: MessageTransport,
    val me: StaffMember,
    private val eventId: String = DemoData.EVENT_ID,
    private val clock: Clock = Clock.systemUTC(),
) {
    private val outbox = OutboxSender(transport)

    fun observe(): Flow<List<Incident>> = dao.observe(eventId).map { list -> list.map { it.toModel() } }

    /** assignment: incident nou pentru mine, sau o versiune mai nouă a unuia cunoscut. Versiunile vechi sunt ignorate. */
    suspend fun applyAssignment(
        id: String, version: Int, status: String, category: String?, description: String,
        zoneId: String?, latitude: Double?, longitude: Double?, priority: String = "urgent",
    ): Boolean {
        val current = dao.get(eventId, id)
        if (current != null && current.version >= version) return false
        val row = (current ?: IncidentEntity(id, eventId, version, status, category, description, zoneId, latitude, longitude, true, clock.instant()))
            .copy(
                version = version, status = status, category = category, description = description,
                zoneId = zoneId, latitude = latitude, longitude = longitude, stillAssigned = true, updatedAt = clock.instant(),
                priority = priority,
            )
        if (current == null) dao.insert(row) else dao.update(row)
        return true
    }

    /** incident_update: o schimbare ulterioară (acceptat, rezolvat, reasignat altcuiva…). */
    suspend fun applyUpdate(id: String, version: Int, status: String, stillAssigned: Boolean): Boolean {
        val current = dao.get(eventId, id) ?: return false // nu știm de el: asignarea vine separat
        if (current.version >= version) return false
        dao.update(current.copy(version = version, status = status, stillAssigned = stillAssigned, updatedAt = clock.instant()))
        return true
    }

    /**
     * Decizia mea. Se salvează pe telefon și pleacă imediat ce există un drum. Refuzul cere motiv (regula hub-ului).
     * O decizie nouă o înlocuiește pe cea veche doar dacă aceea nu a ajuns încă la hub.
     */
    suspend fun decide(id: String, accepted: Boolean, reason: String?): Incident {
        val current = requireNotNull(dao.get(eventId, id)) { "Incident necunoscut." }
        require(accepted || !reason.isNullOrBlank()) { "Spune de ce refuzi." }
        require(IncidentStatus.fromWire(current.status) == IncidentStatus.ASSIGNED && current.stillAssigned) {
            "Incidentul nu mai așteaptă o decizie de la tine."
        }
        require(current.ackState == null || current.ackState == DeliveryState.QUEUED || current.ackState == DeliveryState.FAILED) {
            "Decizia ta a fost deja trimisă."
        }
        val now = clock.instant()
        val row = current.copy(
            ackMessageId = UUID.randomUUID().toString(), ackAccepted = accepted, ackReason = reason?.trim()?.ifBlank { null },
            ackExpectedVersion = current.version, ackCreatedAt = now, ackExpiresAt = now.plus(ACK_TTL),
            ackState = DeliveryState.QUEUED, ackAttempts = 0, ackNextAttemptAt = now, ackHubPersisted = false, ackLastError = null,
        )
        dao.update(row)
        attempt(listOf(row))
        return requireNotNull(dao.get(eventId, id)).toModel()
    }

    suspend fun flushOutbox(): Int {
        val now = clock.instant()
        val due = dao.dueAcks(eventId, now, ChatRepository.BATCH_LIMIT)
        val (expired, live) = due.partition { it.ackExpiresAt != null && now.isAfter(it.ackExpiresAt) }
        expired.forEach { dao.setAckState(eventId, it.id, it.ackMessageId!!, DeliveryState.EXPIRED, false, "expired_before_send") }
        attempt(live)
        return live.size
    }

    private suspend fun attempt(rows: List<IncidentEntity>) =
        outbox.send(rows, id = { it.ackMessageId!! }, envelope = ::envelopeFor) { row, outcome ->
            val ackId = row.ackMessageId!!
            val current = dao.get(eventId, row.id)?.takeIf { it.ackMessageId == ackId } ?: return@send
            when (outcome) {
                is SendOutcome.Relayed ->
                    if (current.ackState!!.canMoveTo(DeliveryState.RELAYED)) {
                        dao.setAckState(eventId, row.id, ackId, DeliveryState.RELAYED, outcome.hubPersisted, null)
                    }
                is SendOutcome.Rejected -> dao.setAckState(eventId, row.id, ackId, DeliveryState.FAILED, false, outcome.reason)
                is SendOutcome.Retry -> {
                    val attempts = current.ackAttempts + 1
                    dao.scheduleAckRetry(eventId, row.id, ackId, attempts, clock.instant().plus(retryDelay(attempts)), outcome.reason)
                }
            }
        }

    private fun envelopeFor(row: IncidentEntity) = Envelope.forIncidentAck(
        messageId = row.ackMessageId!!, eventId = eventId, senderId = me.id, incidentId = row.id,
        accepted = row.ackAccepted!!, reason = row.ackReason, expectedVersion = row.ackExpectedVersion!!,
        createdAt = row.ackCreatedAt!!, expiresAt = row.ackExpiresAt!!, keyId = "",
    )

    companion object {
        /** O decizie veche de o oră nu mai are rost trimisă: dispeceratul a reasignat între timp. Provizoriu. */
        val ACK_TTL: Duration = Duration.ofHours(1)
    }
}
