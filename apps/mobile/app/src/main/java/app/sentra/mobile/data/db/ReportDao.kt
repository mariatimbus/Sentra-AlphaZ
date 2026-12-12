package app.sentra.mobile.data.db

import androidx.room.Dao
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import app.sentra.mobile.data.model.DeliveryState
import kotlinx.coroutines.flow.Flow
import java.time.Instant

@Dao
interface ReportDao {
    @Insert(onConflict = OnConflictStrategy.IGNORE)
    suspend fun insert(report: ReportEntity): Long

    @Query("SELECT * FROM reports WHERE event_id = :eventId AND id = :id")
    suspend fun get(eventId: String, id: String): ReportEntity?

    @Query("SELECT * FROM reports WHERE event_id = :eventId AND sender_id = :me ORDER BY created_at DESC")
    fun observeMine(eventId: String, me: String): Flow<List<ReportEntity>>

    /** SOS primul, apoi după prioritate și vechime. */
    @Query(
        "SELECT * FROM reports WHERE event_id = :eventId AND sender_id = :me AND state = 'queued' " +
            "AND next_attempt_at <= :now " +
            "ORDER BY CASE type WHEN 'sos' THEN 0 ELSE 1 END, " +
            "CASE priority WHEN 'critical' THEN 0 WHEN 'urgent' THEN 1 WHEN 'normal' THEN 2 ELSE 3 END, created_at ASC " +
            "LIMIT :limit",
    )
    suspend fun dueOutbox(eventId: String, me: String, now: Instant, limit: Int): List<ReportEntity>

    @Query(
        "UPDATE reports SET state = :state, hub_persisted = hub_persisted OR :hubPersisted, last_error = :lastError " +
            "WHERE event_id = :eventId AND id = :id",
    )
    suspend fun setState(eventId: String, id: String, state: DeliveryState, hubPersisted: Boolean, lastError: String?)

    @Query(
        "UPDATE reports SET attempts = :attempts, next_attempt_at = :nextAttemptAt, last_error = :lastError " +
            "WHERE event_id = :eventId AND id = :id AND state = 'queued'",
    )
    suspend fun scheduleRetry(eventId: String, id: String, attempts: Int, nextAttemptAt: Instant, lastError: String?)
}
