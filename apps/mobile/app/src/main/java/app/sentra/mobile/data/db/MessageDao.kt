package app.sentra.mobile.data.db

import androidx.room.Dao
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import app.sentra.mobile.data.model.DeliveryState
import kotlinx.coroutines.flow.Flow

@Dao
interface MessageDao {
    /** Întoarce -1 dacă mesajul (event_id, id) există deja: duplicat ignorat. */
    @Insert(onConflict = OnConflictStrategy.IGNORE)
    suspend fun insert(message: MessageEntity): Long

    @Insert(onConflict = OnConflictStrategy.IGNORE)
    suspend fun insertAll(messages: List<MessageEntity>)

    @Query("SELECT COUNT(*) FROM messages")
    suspend fun count(): Int

    @Query("SELECT * FROM messages WHERE event_id = :eventId ORDER BY created_at ASC")
    fun observeEvent(eventId: String): Flow<List<MessageEntity>>

    @Query(
        "SELECT * FROM messages WHERE event_id = :eventId AND channel_id = :channelId " +
            "ORDER BY created_at ASC",
    )
    fun observeChannel(eventId: String, channelId: String): Flow<List<MessageEntity>>

    @Query(
        "SELECT * FROM messages WHERE event_id = :eventId AND channel_id IS NULL AND " +
            "((sender_id = :me AND recipient_id = :peer) OR (sender_id = :peer AND recipient_id = :me)) " +
            "ORDER BY created_at ASC",
    )
    fun observeDirect(eventId: String, me: String, peer: String): Flow<List<MessageEntity>>

    /** Coada de trimitere, cu prioritatea cea mai mare prima (bază pentru M1-09). */
    @Query(
        "SELECT * FROM messages WHERE sender_id = :me AND delivery_state = 'queued' " +
            "ORDER BY CASE priority WHEN 'critical' THEN 0 WHEN 'urgent' THEN 1 " +
            "WHEN 'normal' THEN 2 ELSE 3 END, created_at ASC",
    )
    suspend fun outbox(me: String): List<MessageEntity>

    @Query("UPDATE messages SET delivery_state = :state WHERE event_id = :eventId AND id = :id")
    suspend fun updateState(eventId: String, id: String, state: DeliveryState)
}
