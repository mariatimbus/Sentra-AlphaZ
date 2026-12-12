package app.sentra.mobile.ui

import app.sentra.mobile.data.model.ChatMessage
import app.sentra.mobile.data.model.DeliveryState
import app.sentra.mobile.data.model.Priority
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

private val timeFormat = DateTimeFormatter.ofPattern("HH:mm")
private val dateTimeFormat = DateTimeFormatter.ofPattern("dd.MM HH:mm")

/** Timpii sunt stocați în UTC; afișarea folosește fusul local. */
fun Instant.shortLocal(now: Instant): String {
    val zone = ZoneId.systemDefault()
    val sameDay = atZone(zone).toLocalDate() == now.atZone(zone).toLocalDate()
    return (if (sameDay) timeFormat else dateTimeFormat).format(atZone(zone))
}
