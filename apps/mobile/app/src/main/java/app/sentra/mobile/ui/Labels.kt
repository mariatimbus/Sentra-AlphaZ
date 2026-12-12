package app.sentra.mobile.ui

import app.sentra.mobile.data.model.ChatMessage
import app.sentra.mobile.data.model.DeliveryState
import app.sentra.mobile.data.model.IncidentAck
import app.sentra.mobile.data.model.Priority
import app.sentra.mobile.data.model.Report
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter

fun Priority.label(): String = when (this) {
    Priority.CRITICAL -> "Critic"
    Priority.URGENT -> "Urgent"
    Priority.NORMAL -> "Normal"
    Priority.LOW -> "Scăzut"
}

fun DeliveryState.label(): String = when (this) {
    DeliveryState.QUEUED -> "În coadă"
    DeliveryState.RELAYED -> "Retransmis"
    DeliveryState.DELIVERED -> "Livrat"
    DeliveryState.READ -> "Citit"
    DeliveryState.EXPIRED -> "Expirat"
    DeliveryState.FAILED -> "Eșuat"
}

/**
 * Starea afișată, cu cele patru fapte ținute separat (handoff M1-H2):
 * acceptare locală (În coadă), predare unui releu/gateway (Retransmis),
 * salvare pe hub (Primit de hub), livrare la destinatar (Livrat, doar la ACK de la destinație).
 */
fun ChatMessage.statusLabel(now: Instant): String {
    val state = effectiveState(now)
    return when {
        state == DeliveryState.RELAYED && hubPersisted -> "Primit de hub"
        state == DeliveryState.QUEUED && attempts > 0 -> "În coadă · reîncercare ${nextAttemptAt.shortLocal(now)}"
        state == DeliveryState.FAILED && lastError != null -> "Eșuat ($lastError)"
        else -> state.label()
    }
}

/**
 * Starea unui raport/SOS, spusă cinstit: un SOS salvat doar pe telefon nu apare niciodată ca primit de dispecerat.
 */
fun Report.statusLabel(now: Instant): String = when (effectiveState(now)) {
    DeliveryState.QUEUED ->
        if (attempts > 0) "Salvat pe telefon · netrimis încă (reîncercare ${nextAttemptAt.shortLocal(now)})"
        else "Salvat pe telefon · se trimite…"
    DeliveryState.RELAYED ->
        if (hubPersisted) "Primit de dispecerat (hub)" else "Predat gateway-ului · încă nu e la dispecerat"
    DeliveryState.FAILED -> "Respins de hub" + (lastError?.let { ": $it" } ?: "")
    DeliveryState.EXPIRED -> "Expirat înainte de trimitere"
    DeliveryState.DELIVERED, DeliveryState.READ -> "Primit de dispecerat (hub)"
}

/** Starea deciziei mele (incident_ack), separat de starea incidentului de pe hub. */
fun IncidentAck.statusLabel(now: Instant): String {
    val what = if (accepted) "Acceptarea" else "Refuzul"
    val state = if (this.state == DeliveryState.QUEUED && now.isAfter(expiresAt)) DeliveryState.EXPIRED else this.state
    return when (state) {
        DeliveryState.QUEUED -> "$what e salvat pe telefon · netrimis încă" + if (attempts > 0) " (reîncercare ${nextAttemptAt.shortLocal(now)})" else ""
        DeliveryState.RELAYED -> if (hubPersisted) "$what a ajuns la dispecerat" else "$what e la gateway · încă nu la dispecerat"
        DeliveryState.FAILED -> "$what a fost respins" + (lastError?.let { ": $it" } ?: "")
        DeliveryState.EXPIRED -> "$what a expirat netrimis"
        else -> "$what a ajuns la dispecerat"
    }
}

private val timeFormat = DateTimeFormatter.ofPattern("HH:mm")
private val dateTimeFormat = DateTimeFormatter.ofPattern("dd.MM HH:mm")

/** Timpii sunt stocați în UTC; afișarea folosește fusul local. */
fun Instant.shortLocal(now: Instant): String {
    val zone = ZoneId.systemDefault()
    val sameDay = atZone(zone).toLocalDate() == now.atZone(zone).toLocalDate()
    return (if (sameDay) timeFormat else dateTimeFormat).format(atZone(zone))
}
