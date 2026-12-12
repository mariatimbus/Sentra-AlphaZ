package app.sentra.mobile.data.db

import androidx.room.ColumnInfo
import androidx.room.Entity
import androidx.room.Index
import app.sentra.mobile.data.model.DeliveryState
import app.sentra.mobile.data.model.IncidentCategory
import app.sentra.mobile.data.model.Priority
import app.sentra.mobile.data.model.Report
import app.sentra.mobile.data.model.ReportType
import java.time.Instant

/** Rapoarte de incident și SOS create pe telefon (v3). Cheia (event_id, id) le face idempotente. */
@Entity(
    tableName = "reports",
    primaryKeys = ["event_id", "id"],
    indices = [Index("state"), Index("sender_id")],
)
data class ReportEntity(
    val id: String,
    @ColumnInfo(name = "event_id") val eventId: String,
    @ColumnInfo(name = "sender_id") val senderId: String,
    val type: String,
    val category: String?,
    val description: String,
    @ColumnInfo(name = "zone_id") val zoneId: String?,
    val priority: Priority,
    @ColumnInfo(name = "created_at") val createdAt: Instant,
    @ColumnInfo(name = "expires_at") val expiresAt: Instant,
    val state: DeliveryState,
    @ColumnInfo(defaultValue = "0") val attempts: Int = 0,
    @ColumnInfo(name = "next_attempt_at", defaultValue = "0") val nextAttemptAt: Instant = Instant.EPOCH,
    @ColumnInfo(name = "hub_persisted", defaultValue = "0") val hubPersisted: Boolean = false,
    @ColumnInfo(name = "last_error") val lastError: String? = null,
) {
    fun toModel() = Report(
        id, eventId, senderId, ReportType.fromWire(type), IncidentCategory.fromWire(category), description, zoneId,
        priority, createdAt, expiresAt, state, attempts, nextAttemptAt, hubPersisted, lastError,
    )

    companion object {
        fun from(r: Report) = ReportEntity(
            r.id, r.eventId, r.senderId, r.type.wire, r.category?.wire, r.description, r.zoneId,
            r.priority, r.createdAt, r.expiresAt, r.state, r.attempts, r.nextAttemptAt, r.hubPersisted, r.lastError,
        )
    }
}
