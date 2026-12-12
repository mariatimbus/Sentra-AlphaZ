package app.sentra.mobile.data.downlink

import app.sentra.mobile.data.ChatRepository
import app.sentra.mobile.data.IncidentRepository
import app.sentra.mobile.data.ReceiveResult
import app.sentra.mobile.data.gateway.Envelope
import app.sentra.mobile.data.gateway.HubKey
import app.sentra.mobile.data.model.ChatMessage
import app.sentra.mobile.data.model.DeliveryState
import app.sentra.mobile.data.model.DemoData
import app.sentra.mobile.data.model.Priority
import app.sentra.mobile.data.model.StaffMember
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import org.json.JSONObject
import java.time.Clock
import java.time.Instant

/** Ce s-a întâmplat cu o înregistrare de downlink. */
sealed interface DownlinkResult {
    data class NewAssignment(val incidentId: String, val description: String) : DownlinkResult
    data class IncidentChanged(val incidentId: String, val status: String) : DownlinkResult
    data object Message : DownlinkResult
    data class Ignored(val reason: String) : DownlinkResult
}

/**
 * Prelucrează downlink-ul hub → gateway → telefon (gateway.md v0.2), indiferent de drum (BLE prin gateway sau Wi-Fi).
 * Fiecare envelope e verificat cu cheia publică a hub-ului înainte de orice: un gateway sau un telefon străin nu poate
 * inventa o asignare. Duplicatele (același message_id pe mai multe gateway-uri) și versiunile vechi sunt ignorate.
 */
class DownlinkProcessor(
    private val me: StaffMember,
    private val hubKey: () -> HubKey?,
    private val incidents: IncidentRepository,
    private val chat: ChatRepository,
    private val cursor: Cursor,
    private val eventId: String = DemoData.EVENT_ID,
    private val clock: Clock = Clock.systemUTC(),
) {
    /** Ultimul seq prelucrat, păstrat pe telefon: la reconectare cerem doar ce urmează după el. */
    interface Cursor {
        fun get(): Long
        fun set(seq: Long)
    }

    private val lock = Mutex()

    /** record = {"seq", "envelope"}, exact ce trimite gateway-ul pe `downlink` sau hub-ul în `entries`. */
    suspend fun process(record: JSONObject): DownlinkResult = lock.withLock {
        val seq = record.optLong("seq", -1)
        val result = runCatching { handle(Envelope.fromJson(record.getJSONObject("envelope"))) }
            .getOrElse { DownlinkResult.Ignored("bad_record: ${it.message}") }
        if (seq > cursor.get()) cursor.set(seq)
        result
    }

    private suspend fun handle(e: Envelope): DownlinkResult {
        val key = hubKey() ?: return DownlinkResult.Ignored("no_hub_key")
        if (!key.verifies(e)) return DownlinkResult.Ignored("bad_hub_signature")
        if (!e.eventId.equals(eventId, ignoreCase = true)) return DownlinkResult.Ignored("other_event")
        if (clock.instant().isAfter(Instant.parse(e.expiresAt))) return DownlinkResult.Ignored("expired")
        val p = JSONObject(e.payload)
        return when (e.type) {
            "assignment" -> {
                if (!e.recipientId.equals(me.id, ignoreCase = true)) return DownlinkResult.Ignored("not_for_me")
                val id = p.getString("incident_id").lowercase()
                val changed = incidents.applyAssignment(
                    id = id, version = p.getInt("version"), status = p.getString("status"),
                    category = p.optStringOrNull("category"), description = p.optString("description"),
                    zoneId = p.optStringOrNull("zone_id")?.lowercase(),
                    latitude = p.optDoubleOrNull("latitude"), longitude = p.optDoubleOrNull("longitude"),
                    priority = e.priority,
                )
                if (changed) DownlinkResult.NewAssignment(id, p.optString("description")) else DownlinkResult.Ignored("old_version")
            }
            "incident_update" -> {
                if (!e.recipientId.equals(me.id, ignoreCase = true)) return DownlinkResult.Ignored("not_for_me")
                val id = p.getString("incident_id").lowercase()
                val changed = incidents.applyUpdate(id, p.getInt("version"), p.getString("status"), p.optBoolean("still_assigned", false))
                if (changed) DownlinkResult.IncidentChanged(id, p.getString("status")) else DownlinkResult.Ignored("old_version")
            }
            "message" -> {
                val forMe = e.recipientId.equals(me.id, ignoreCase = true) ||
                    (e.channelId != null && DemoData.channelById[e.channelId.lowercase()]?.isVisibleTo(me) == true)
                if (!forMe) return DownlinkResult.Ignored("not_for_me")
                val message = ChatMessage(
                    id = e.messageId.lowercase(), eventId = e.eventId.lowercase(), senderId = e.senderId.lowercase(),
                    channelId = e.channelId?.lowercase(), recipientId = e.recipientId?.lowercase(),
                    body = p.getString("body"), priority = Priority.fromWire(e.priority),
                    createdAt = Instant.parse(e.createdAt), expiresAt = Instant.parse(e.expiresAt),
                    deliveryState = DeliveryState.DELIVERED,
                )
                when (chat.receive(message)) {
                    ReceiveResult.NEW -> DownlinkResult.Message
                    ReceiveResult.DUPLICATE -> DownlinkResult.Ignored("duplicate")
                    ReceiveResult.CONFLICT -> DownlinkResult.Ignored("conflict")
                }
            }
            else -> DownlinkResult.Ignored("unknown_type:${e.type}")
        }
    }
}

private fun JSONObject.optStringOrNull(name: String): String? = if (isNull(name)) null else optString(name).ifEmpty { null }
private fun JSONObject.optDoubleOrNull(name: String): Double? = if (isNull(name) || !has(name)) null else optDouble(name)
