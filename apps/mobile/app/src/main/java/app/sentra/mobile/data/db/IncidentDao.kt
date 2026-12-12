package app.sentra.mobile.data.db

import androidx.room.Dao
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import androidx.room.Update
import app.sentra.mobile.data.model.DeliveryState
import kotlinx.coroutines.flow.Flow
import java.time.Instant

@Dao
interface IncidentDao {
    @Query("SELECT * FROM incidents WHERE event_id = :eventId AND id = :id")
    suspend fun get(eventId: String, id: String): IncidentEntity?

    @Insert(onConflict = OnConflictStrategy.IGNORE)
    suspend fun insert(incident: IncidentEntity): Long

    @Update
    suspend fun update(incident: IncidentEntity)

    @Query("SELECT * FROM incidents WHERE event_id = :eventId ORDER BY still_assigned DESC, updated_at DESC")
    fun observe(eventId: String): Flow<List<IncidentEntity>>

    @Query(
        "SELECT * FROM incidents WHERE event_id = :eventId AND ack_state = 'queued' AND ack_next_attempt_at <= :now " +
            "ORDER BY ack_created_at ASC LIMIT :limit",
    )
    suspend fun dueAcks(eventId: String, now: Instant, limit: Int): List<IncidentEntity>

    @Query(
        "UPDATE incidents SET ack_state = :state, ack_hub_persisted = ack_hub_persisted OR :hubPersisted, " +
            "ack_last_error = :lastError WHERE event_id = :eventId AND id = :id AND ack_message_id = :ackMessageId",
    )
    suspend fun setAckState(eventId: String, id: String, ackMessageId: String, state: DeliveryState, hubPersisted: Boolean, lastError: String?)

    @Query(
        "UPDATE incidents SET ack_attempts = :attempts, ack_next_attempt_at = :next, ack_last_error = :lastError " +
            "WHERE event_id = :eventId AND id = :id AND ack_message_id = :ackMessageId AND ack_state = 'queued'",
    )
    suspend fun scheduleAckRetry(eventId: String, id: String, ackMessageId: String, attempts: Int, next: Instant, lastError: String?)
}
