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
    /** Poate reuși la o nouă încercare: cursorul nu trece de el, ca envelope-ul să fie cerut din nou. */
    val retry: Boolean get() = false

    data class NewAssignment(val incidentId: String, val description: String) : DownlinkResult
    data class IncidentChanged(val incidentId: String, val status: String) : DownlinkResult
    data object Message : DownlinkResult
    data class Ignored(val reason: String) : DownlinkResult {
        // fără cheie încă sau ajuns stricat/incomplet: nu e vina hub-ului, vine din nou.
        // O semnătură greșită, un mesaj expirat sau pentru altcineva sunt definitive.
        override val retry: Boolean get() = reason == NO_HUB_KEY || reason.startsWith(BAD_RECORD)
    }

    companion object {
        const val NO_HUB_KEY = "no_hub_key"
        const val BAD_RECORD = "bad_record"
    }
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

    /** Primul seq care trebuie primit din nou; cât e setat, cursorul nu trece de el. */
    private var pendingFrom: Long? = null
    private val failures = HashMap<Long, Int>()
    private var stalls = 0

    /** record = {"seq", "envelope"}, exact ce trimite gateway-ul pe `downlink` sau hub-ul în `entries`. */
    suspend fun process(record: JSONObject): DownlinkResult = lock.withLock {
        val seq = record.optLong("seq", -1)
        val result = runCatching { handle(Envelope.fromJson(record.getJSONObject("envelope"))) }
            .getOrElse { DownlinkResult.Ignored("${DownlinkResult.BAD_RECORD}: ${it.message}") }
        track(seq, result)
        result
    }

    /** Envelope ajuns incomplet (cadru BLE pierdut sau JSON stricat): trebuie cerut din nou. */
    suspend fun lost(seq: Long) = lock.withLock { track(seq, DownlinkResult.Ignored(DownlinkResult.BAD_RECORD)) }

    /**
     * Gateway-ul a terminat de trimis tot până la `seq`. Întoarce false dacă ceva n-a reușit și trebuie cerut din nou
     * de la cursor; atunci cursorul rămâne pe loc, ca nimic să nu fie sărit.
     */
    suspend fun caughtUp(seq: Long): Boolean = lock.withLock {
        if (pendingFrom != null) {
            // fără cheie așteptăm oricât; altfel, dacă envelope-ul nu mai vine (ieșit din memoria gateway-ului), îl sărim
            if (hubKey() == null || ++stalls < MAX_TRIES) return@withLock false
            pendingFrom = null
            failures.clear()
        }
        stalls = 0
        if (seq > cursor.get()) cursor.set(seq)
        true
    }

    /**
     * Cursorul avansează doar peste envelope-uri tratate definitiv (salvate, duplicate, respinse pentru semnătură etc.).
     * Unul stricat pe drum e reîncercat de câteva ori, apoi sărit, ca să nu blocheze tot ce vine după el.
     */
    private fun track(seq: Long, result: DownlinkResult) {
        if (seq < 0) return
        val waitingForKey = result is DownlinkResult.Ignored && result.reason == DownlinkResult.NO_HUB_KEY
        val retry = result.retry && (waitingForKey || (failures.merge(seq, 1, Int::plus) ?: 0) < MAX_TRIES)
        if (retry) {
            if (pendingFrom.let { it == null || seq < it }) pendingFrom = seq
            return
        }
        failures.remove(seq)
        if (pendingFrom == seq) pendingFrom = null
        if (pendingFrom == null && seq > cursor.get()) cursor.set(seq)
    }

    private companion object {
        const val MAX_TRIES = 3
    }

    private suspend fun handle(e: Envelope): DownlinkResult {
        val key = hubKey() ?: return DownlinkResult.Ignored(DownlinkResult.NO_HUB_KEY)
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
