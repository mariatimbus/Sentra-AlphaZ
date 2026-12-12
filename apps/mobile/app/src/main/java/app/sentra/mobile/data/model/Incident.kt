package app.sentra.mobile.data.model

import java.time.Instant

/** Starea incidentului pe hub (backend IncidentStatus, snake_case pe fir). */
enum class IncidentStatus(val wire: String, val label: String) {
    REPORTED("reported", "Raportat"),
    REVIEWED("reviewed", "Verificat"),
    ASSIGNED("assigned", "Asignat ție"),
    ACKNOWLEDGED("acknowledged", "Acceptat"),
    IN_PROGRESS("in_progress", "În lucru"),
    ESCALATED("escalated", "Escaladat"),
    RESOLVED("resolved", "Rezolvat"),
    CANCELLED("cancelled", "Anulat");

    val isOpen get() = this != RESOLVED && this != CANCELLED

    companion object {
        fun fromWire(value: String?): IncidentStatus = entries.firstOrNull { it.wire == value } ?: REPORTED
    }
}

/** Decizia mea (incident_ack), cu starea ei de livrare spre hub, separat de starea incidentului. */
data class IncidentAck(
    val messageId: String,
    val accepted: Boolean,
    val reason: String?,
    val expectedVersion: Int,
    val createdAt: Instant,
    val expiresAt: Instant,
    val state: DeliveryState,
    val attempts: Int = 0,
    val nextAttemptAt: Instant = Instant.EPOCH,
    val hubPersisted: Boolean = false,
    val lastError: String? = null,
)

/** Un incident asignat mie, așa cum l-a anunțat hub-ul (assignment / incident_update, semnate de hub). */
data class Incident(
    val id: String,
    val eventId: String,
    val version: Int,
    val status: IncidentStatus,
    val category: IncidentCategory?,
    val description: String,
    val zoneId: String?,
    val latitude: Double?,
    val longitude: Double?,
    val stillAssigned: Boolean,
    val updatedAt: Instant,
    val priority: Priority = Priority.URGENT,
    val ack: IncidentAck?,
)
