package app.sentra.mobile.ui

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

private val timeFormat = DateTimeFormatter.ofPattern("HH:mm")
private val dateTimeFormat = DateTimeFormatter.ofPattern("dd.MM HH:mm")

/** Timpii sunt stocați în UTC; afișarea folosește fusul local. */
fun Instant.shortLocal(now: Instant): String {
    val zone = ZoneId.systemDefault()
    val sameDay = atZone(zone).toLocalDate() == now.atZone(zone).toLocalDate()
    return (if (sameDay) timeFormat else dateTimeFormat).format(atZone(zone))
}
