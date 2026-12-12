package app.sentra.mobile.data.db

import androidx.room.ColumnInfo
import androidx.room.Entity
import androidx.room.Index
import app.sentra.mobile.data.model.ChatMessage
import app.sentra.mobile.data.model.DeliveryState
import app.sentra.mobile.data.model.Priority
import java.time.Instant

/**
 * Cheia compusă (event_id, id) asigură deduplicarea cerută de mesh-protocol.md:
 * același mesaj primit pe mai multe căi este stocat o singură dată.
 */
@Entity(
    tableName = "messages",
    primaryKeys = ["event_id", "id"],
    indices = [Index("channel_id"), Index("recipient_id"), Index("delivery_state")],
)
data class MessageEntity(
    val id: String,
    @ColumnInfo(name = "event_id") val eventId: String,
    @ColumnInfo(name = "sender_id") val senderId: String,
    @ColumnInfo(name = "channel_id") val channelId: String?,
    @ColumnInfo(name = "recipient_id") val recipientId: String?,
    val body: String,
    val priority: Priority,
    @ColumnInfo(name = "created_at") val createdAt: Instant,
    @ColumnInfo(name = "expires_at") val expiresAt: Instant,
    @ColumnInfo(name = "delivery_state") val deliveryState: DeliveryState,
    // v2: starea locală a cozii (H2). Valorile implicite fac migrarea automată din v1.
    @ColumnInfo(name = "attempts", defaultValue = "0") val attempts: Int = 0,
    @ColumnInfo(name = "next_attempt_at", defaultValue = "0") val nextAttemptAt: Instant = Instant.EPOCH,
    @ColumnInfo(name = "hub_persisted", defaultValue = "0") val hubPersisted: Boolean = false,
    @ColumnInfo(name = "last_error") val lastError: String? = null,
) {
    fun toModel() = ChatMessage(
        id, eventId, senderId, channelId, recipientId, body, priority, createdAt, expiresAt, deliveryState,
        attempts, nextAttemptAt, hubPersisted, lastError,
    )

    companion object {
        fun from(m: ChatMessage) = MessageEntity(
            m.id, m.eventId, m.senderId, m.channelId, m.recipientId, m.body, m.priority, m.createdAt, m.expiresAt, m.deliveryState,
            m.attempts, m.nextAttemptAt, m.hubPersisted, m.lastError,
        )
    }
}
