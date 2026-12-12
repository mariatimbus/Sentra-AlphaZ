package app.sentra.mobile.data.db

import androidx.room.ColumnInfo
import androidx.room.Entity
import androidx.room.Index
import app.sentra.mobile.data.model.DeliveryState
import app.sentra.mobile.data.model.Incident
import app.sentra.mobile.data.model.IncidentAck
import app.sentra.mobile.data.model.IncidentCategory
import app.sentra.mobile.data.model.IncidentStatus
import java.time.Instant

/** Incidentele asignate mie (v4) plus decizia mea în așteptare (incident_ack). */
@Entity(tableName = "incidents", primaryKeys = ["event_id", "id"], indices = [Index("ack_state")])
data class IncidentEntity(
    val id: String,
    @ColumnInfo(name = "event_id") val eventId: String,
    val version: Int,
    val status: String,
    val category: String?,
    val description: String,
    @ColumnInfo(name = "zone_id") val zoneId: String?,
    val latitude: Double?,
    val longitude: Double?,
    @ColumnInfo(name = "still_assigned") val stillAssigned: Boolean,
    @ColumnInfo(name = "updated_at") val updatedAt: Instant,
    // v5: prioritatea din envelope-ul de asignare (harta și foaia de incidente o afișează)
    @ColumnInfo(defaultValue = "urgent") val priority: String = "urgent",
    @ColumnInfo(name = "ack_message_id") val ackMessageId: String? = null,
    @ColumnInfo(name = "ack_accepted") val ackAccepted: Boolean? = null,
    @ColumnInfo(name = "ack_reason") val ackReason: String? = null,
    @ColumnInfo(name = "ack_expected_version") val ackExpectedVersion: Int? = null,
    @ColumnInfo(name = "ack_created_at") val ackCreatedAt: Instant? = null,
    @ColumnInfo(name = "ack_expires_at") val ackExpiresAt: Instant? = null,
    @ColumnInfo(name = "ack_state") val ackState: DeliveryState? = null,
    @ColumnInfo(name = "ack_attempts", defaultValue = "0") val ackAttempts: Int = 0,
    @ColumnInfo(name = "ack_next_attempt_at", defaultValue = "0") val ackNextAttemptAt: Instant = Instant.EPOCH,
    @ColumnInfo(name = "ack_hub_persisted", defaultValue = "0") val ackHubPersisted: Boolean = false,
    @ColumnInfo(name = "ack_last_error") val ackLastError: String? = null,
) {
    fun toModel() = Incident(
        id, eventId, version, IncidentStatus.fromWire(status), IncidentCategory.fromWire(category), description,
        zoneId, latitude, longitude, stillAssigned, updatedAt,
        priority = app.sentra.mobile.data.model.Priority.entries.firstOrNull { it.wire == priority } ?: app.sentra.mobile.data.model.Priority.URGENT,
        ack = if (ackMessageId != null && ackAccepted != null && ackState != null && ackCreatedAt != null && ackExpiresAt != null) {
            IncidentAck(
                ackMessageId, ackAccepted, ackReason, ackExpectedVersion ?: version, ackCreatedAt, ackExpiresAt, ackState,
                ackAttempts, ackNextAttemptAt, ackHubPersisted, ackLastError,
            )
        } else null,
    )
}
