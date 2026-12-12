package app.sentra.mobile.data.model

import java.time.Instant

/** Tipul envelope-ului din gateway.md. */
enum class ReportType(val wire: String) {
    INCIDENT("incident_report"),
    SOS("sos");

    companion object {
        fun fromWire(value: String): ReportType = entries.first { it.wire == value }
    }
}

/** Valorile corespund enum-ului Category din backend (snake_case pe fir). */
enum class IncidentCategory(val wire: String, val label: String, val defaultPriority: Priority) {
    MEDICAL("medical", "Medical", Priority.URGENT),
    SECURITY("security", "Securitate", Priority.URGENT),
    FIRE_SAFETY("fire_safety", "Incendiu", Priority.CRITICAL),
    CROWD("crowd", "Aglomerație", Priority.URGENT),
    INFRASTRUCTURE("infrastructure", "Infrastructură", Priority.NORMAL),
    LOGISTICS("logistics", "Logistică", Priority.LOW),
    OTHER("other", "Altceva", Priority.NORMAL);

    companion object {
        fun fromWire(value: String?): IncidentCategory? = entries.firstOrNull { it.wire == value }
    }
}

/** Zonele demo (backend Data/demo-zones.json): ID-uri fixe în modul Demo, centru WGS84 și rază, pentru harta offline. */
data class Zone(
    val id: String,
    val short: String,
    val name: String,
    val latitude: Double,
    val longitude: Double,
    val radiusM: Double,
    val kind: String,
)

/**
 * Un raport de incident sau un SOS creat pe acest telefon.
 * Persistat local înainte de orice trimitere; ID-ul (message_id) e stabil la reîncercări și pe orice drum,
 * iar hub-ul derivă din el ID-ul incidentului, deci un raport ajuns pe două căi rămâne un singur incident.
 */
data class Report(
    val id: String,
    val eventId: String,
    val senderId: String,
    val type: ReportType,
    val category: IncidentCategory?,
    val description: String,
    val zoneId: String?,
    val priority: Priority,
    val createdAt: Instant,
    val expiresAt: Instant,
    val state: DeliveryState,
    val attempts: Int = 0,
    val nextAttemptAt: Instant = Instant.EPOCH,
    val hubPersisted: Boolean = false,
    val lastError: String? = null,
) {
    fun effectiveState(now: Instant): DeliveryState =
        if (state == DeliveryState.QUEUED && now.isAfter(expiresAt)) DeliveryState.EXPIRED else state
}

const val MAX_REPORT_LENGTH = 2000
