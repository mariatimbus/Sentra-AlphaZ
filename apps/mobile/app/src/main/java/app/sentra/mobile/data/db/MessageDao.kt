package app.sentra.mobile.data.db

import androidx.room.Dao
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import app.sentra.mobile.data.model.DeliveryState
import kotlinx.coroutines.flow.Flow
import java.time.Instant

@Dao
interface MessageDao {
    /** Întoarce -1 dacă mesajul (event_id, id) există deja: duplicat ignorat. */
    @Insert(onConflict = OnConflictStrategy.IGNORE)
    suspend fun insert(message: MessageEntity): Long

    @Insert(onConflict = OnConflictStrategy.IGNORE)
    suspend fun insertAll(messages: List<MessageEntity>)

    @Query("SELECT COUNT(*) FROM messages")
    suspend fun count(): Int

    @Query("SELECT * FROM messages WHERE event_id = :eventId AND id = :id")
    suspend fun get(eventId: String, id: String): MessageEntity?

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

    /**
     * Coada de trimitere pentru acest eveniment și acest expeditor: mesajele queued a căror reîncercare e scadentă,
     * cu prioritatea cea mai mare prima (M1-09).
     */
    @Query(
        "SELECT * FROM messages WHERE event_id = :eventId AND sender_id = :me AND delivery_state = 'queued' " +
            "AND next_attempt_at <= :now " +
            "ORDER BY CASE priority WHEN 'critical' THEN 0 WHEN 'urgent' THEN 1 " +
            "WHEN 'normal' THEN 2 ELSE 3 END, created_at ASC LIMIT :limit",
    )
    suspend fun dueOutbox(eventId: String, me: String, now: Instant, limit: Int): List<MessageEntity>

    @Query(
        "UPDATE messages SET delivery_state = :state, hub_persisted = hub_persisted OR :hubPersisted, " +
            "last_error = :lastError WHERE event_id = :eventId AND id = :id",
    )
    suspend fun setState(eventId: String, id: String, state: DeliveryState, hubPersisted: Boolean, lastError: String?)

    @Query(
        "UPDATE messages SET attempts = :attempts, next_attempt_at = :nextAttemptAt, last_error = :lastError " +
            "WHERE event_id = :eventId AND id = :id AND delivery_state = 'queued'",
    )
    suspend fun scheduleRetry(eventId: String, id: String, attempts: Int, nextAttemptAt: Instant, lastError: String?)

    /** Păstrare (H2): șterge doar mesaje în stare finală mai vechi decât cutoff; mesajele în așteptare nu se șterg niciodată. */
    @Query(
        "DELETE FROM messages WHERE event_id = :eventId AND created_at < :cutoff " +
            "AND delivery_state IN ('delivered', 'read', 'expired', 'failed')",
    )
    suspend fun deleteFinishedBefore(eventId: String, cutoff: Instant): Int
}
