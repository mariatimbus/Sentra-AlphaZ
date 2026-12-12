package app.sentra.mobile.ui.web

import android.os.Handler
import android.os.Looper
import android.webkit.JavascriptInterface
import app.sentra.mobile.data.ChatRepository
import app.sentra.mobile.data.IncidentRepository
import app.sentra.mobile.data.ReportRepository
import app.sentra.mobile.data.downlink.DownlinkRunner
import app.sentra.mobile.data.downlink.LinkHealth
import app.sentra.mobile.data.gateway.Envelope
import app.sentra.mobile.data.model.ChatMessage
import app.sentra.mobile.data.model.ConversationRef
import app.sentra.mobile.data.model.DeliveryState
import app.sentra.mobile.data.model.DemoData
import app.sentra.mobile.data.model.Incident
import app.sentra.mobile.data.model.IncidentAck
import app.sentra.mobile.data.model.IncidentCategory
import app.sentra.mobile.data.model.IncidentStatus
import app.sentra.mobile.data.model.Priority
import app.sentra.mobile.data.model.Report
import app.sentra.mobile.data.model.StaffMember
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import java.time.Instant

/**
 * Ultima stare a datelor de pe telefon, în forma tipurilor din apps/web/src/types.ts, pentru interfața web din WebView.
 * Datele și radioul rămân native (BLE / Wi-Fi, semnături, coadă); interfața doar le citește și cere acțiuni.
 */
class WebUiState(
    scope: CoroutineScope,
    chat: ChatRepository,
    incidents: IncidentRepository,
    reports: ReportRepository,
    downlink: DownlinkRunner,
    private val me: StaffMember,
) {
    @Volatile var json: String = build(emptyList(), emptyList(), emptyList(), LinkHealth.UNCONFIGURED, "")
        private set
    @Volatile var onChange: (() -> Unit)? = null

    init {
        scope.launch {
            combine(chat.observeAll(), incidents.observe(), reports.observeMine(), downlink.health, downlink.status) { m, i, r, h, t ->
                build(m, i, r, h, t)
            }.collect { json = it; onChange?.invoke() }
        }
    }

    private fun build(messages: List<ChatMessage>, incidents: List<Incident>, reports: List<Report>, link: LinkHealth, linkText: String): String {
        val now = Instant.now()
        return JSONObject()
            .put("me", JSONObject().put("id", me.id).put("name", me.displayName))
            .put("link", when (link) {
                LinkHealth.LIVE -> "hub_online"
                LinkHealth.SEARCHING -> "stale"
                LinkHealth.LOST -> "hub_lost"
                LinkHealth.UNCONFIGURED -> "unconfigured"
            })
            .put("linkText", linkText.removePrefix("Downlink: "))
            .put("staff", JSONArray(DemoData.identities.map { staffJson(it, now) }))
            .put("channels", JSONArray(DemoData.channels.filter { it.isVisibleTo(me) }.map { c ->
                val (name, dept) = CHANNEL_WIRE[c.id] ?: (c.name.lowercase() to null)
                JSONObject().put("id", c.id).put("name", name).put("department", dept ?: JSONObject.NULL).put("admin_only", name == "supervisors")
            }))
            .put("incidents", JSONArray(incidents.map { incidentJson(it, now) }))
            .put("messages", JSONArray(messages.map { messageJson(it, now) }))
            .put("reports", JSONArray(reports.map { r ->
                JSONObject().put("id", r.id).put("type", r.type.wire).put("category", r.category?.wire ?: JSONObject.NULL)
                    .put("priority", r.priority.wire).put("description", r.description).put("zone_id", r.zoneId ?: JSONObject.NULL)
                    .put("created_at", Envelope.timestamp(r.createdAt)).put("state", r.effectiveState(now).wire).put("hub", r.hubPersisted)
                    .put("label", stateLabel(r.effectiveState(now), r.hubPersisted, r.lastError))
            }))
            .toString()
    }

    private fun staffJson(s: StaffMember, now: Instant) = JSONObject()
        .put("id", s.id).put("event_id", DemoData.EVENT_ID).put("display_name", s.displayName)
        .put("roles", JSONArray(s.roles.map { it.wire })).put("qualifications", JSONArray())
        .put("status", "available").put("version", 1)
        .put("location", JSONObject().put("zone_id", JSONObject.NULL).put("coordinates", JSONObject.NULL)
            .put("observed_at", Envelope.timestamp(now)).put("accuracy_m", JSONObject.NULL).put("source", "unknown"))

    private fun messageJson(m: ChatMessage, now: Instant) = JSONObject()
        .put("id", m.id).put("event_id", m.eventId).put("sender_id", m.senderId)
        .put("channel_id", m.channelId ?: JSONObject.NULL).put("recipient_id", m.recipientId ?: JSONObject.NULL)
        .put("body", m.body).put("priority", m.priority.wire)
        .put("created_at", Envelope.timestamp(m.createdAt)).put("expires_at", Envelope.timestamp(m.expiresAt))
        // pe web „relayed” = ajuns la hub; un mesaj doar predat gateway-ului e încă „queued” acolo
        .put("delivery_state", m.effectiveState(now).let { if (it == DeliveryState.RELAYED && !m.hubPersisted) DeliveryState.QUEUED else it }.wire)

    private fun incidentJson(i: Incident, now: Instant): JSONObject {
        val ack = i.ack
        val canDecide = i.status == IncidentStatus.ASSIGNED && i.stillAssigned &&
            (ack == null || ack.state == DeliveryState.FAILED || ack.state == DeliveryState.QUEUED)
        val at = Envelope.timestamp(i.updatedAt)
        return JSONObject()
            .put("id", i.id).put("event_id", i.eventId).put("category", (i.category ?: IncidentCategory.OTHER).wire)
            .put("priority", i.priority.wire).put("description", i.description).put("status", i.status.wire)
            .put("reporter_id", "").put("assignee_id", if (i.stillAssigned) me.id else JSONObject.NULL)
            .put("source_message_id", JSONObject.NULL).put("created_at", at).put("updated_at", at).put("version", i.version)
            .put("location", JSONObject()
                .put("zone_id", i.zoneId ?: JSONObject.NULL)
                .put("coordinates", if (i.latitude != null && i.longitude != null) JSONObject().put("latitude", i.latitude).put("longitude", i.longitude) else JSONObject.NULL)
                .put("observed_at", at).put("accuracy_m", JSONObject.NULL).put("source", "manual"))
            .put("still_assigned", i.stillAssigned)
            .put("can_decide", canDecide)
            .put("decision", ack?.let { decisionJson(it, now) } ?: JSONObject.NULL)
    }

    private fun decisionJson(a: IncidentAck, now: Instant): JSONObject {
        val state = if (a.state == DeliveryState.QUEUED && now.isAfter(a.expiresAt)) DeliveryState.EXPIRED else a.state
        val what = if (a.accepted) "Acceptance" else "Decline"
        val label = when (state) {
            DeliveryState.QUEUED -> "$what saved on the phone, not sent yet"
            DeliveryState.RELAYED -> if (a.hubPersisted) "$what reached the command center" else "$what is at the gateway, not at the command center yet"
            DeliveryState.FAILED -> "$what refused" + (a.lastError?.let { ": $it" } ?: "")
            DeliveryState.EXPIRED -> "$what expired before it could be sent"
            else -> "$what reached the command center"
        }
        return JSONObject().put("accepted", a.accepted).put("reason", a.reason ?: JSONObject.NULL).put("state", state.wire)
            .put("hub", a.hubPersisted).put("error", a.lastError ?: JSONObject.NULL).put("label", label)
    }

    private fun stateLabel(s: DeliveryState, hub: Boolean, error: String?) = when (s) {
        DeliveryState.QUEUED -> "Saved on the phone, not sent yet"
        DeliveryState.RELAYED -> if (hub) "Received by the command center" else "At the gateway"
        DeliveryState.FAILED -> "Refused" + (error?.let { ": $it" } ?: "")
        DeliveryState.EXPIRED -> "Expired before it could be sent"
        else -> "Received by the command center"
    }

    private companion object {
        /** Numele și departamentul canalelor, ca pe hub (Services/Setup.cs), ca chatul web să le grupeze în aceleași servere. */
        val CHANNEL_WIRE = mapOf(
            "00000000-0000-0000-0000-000000000401" to ("general" to null),
            "00000000-0000-0000-0000-000000000402" to ("announcements" to null),
            "00000000-0000-0000-0000-000000000403" to ("medical" to "medical"),
            "00000000-0000-0000-0000-000000000404" to ("security" to "security"),
            "00000000-0000-0000-0000-000000000405" to ("fire-safety" to "fire_safety"),
            "00000000-0000-0000-0000-000000000406" to ("logistics" to "logistics"),
            "00000000-0000-0000-0000-000000000407" to ("technical" to "technical"),
            "00000000-0000-0000-0000-000000000408" to ("supervisors" to null),
        )
    }
}

/** window.SentraNative în interfața web. Metodele rulează pe un fir al WebView-ului; acțiunile pleacă în scope-ul aplicației. */
class WebBridge(
    private val state: WebUiState,
    private val scope: CoroutineScope,
    private val chat: ChatRepository,
    private val incidents: IncidentRepository,
    private val reports: ReportRepository,
    private val openSettings: () -> Unit,
) {
    private val main = Handler(Looper.getMainLooper())

    @JavascriptInterface fun state(): String = state.json

    @JavascriptInterface fun sendMessage(json: String) {
        val o = JSONObject(json)
        val to = o.getJSONObject("to")
        val ref = if (to.has("channel")) ConversationRef.ChannelRef(to.getString("channel")) else ConversationRef.Direct(to.getString("recipient"))
        val priority = Priority.entries.firstOrNull { it.wire == o.optString("priority") } ?: Priority.NORMAL
        scope.launch { runCatching { chat.send(ref, o.getString("body"), priority) } }
    }

    @JavascriptInterface fun decide(id: String, accepted: Boolean, reason: String) {
        scope.launch { runCatching { incidents.decide(id, accepted, reason.ifBlank { null }) } }
    }

    @JavascriptInterface fun report(json: String) {
        val o = JSONObject(json)
        val category = IncidentCategory.fromWire(o.optString("category")) ?: IncidentCategory.OTHER
        val priority = Priority.entries.firstOrNull { it.wire == o.optString("priority") } ?: category.defaultPriority
        val zone = if (o.isNull("zoneId")) null else o.optString("zoneId").ifBlank { null }
        scope.launch { runCatching { reports.reportIncident(category, o.getString("description"), zone, priority) } }
    }

    @JavascriptInterface fun sos(description: String) {
        scope.launch { runCatching { reports.sos(description) } }
    }

    @JavascriptInterface fun openSettings() {
        main.post(openSettings)
    }
}
