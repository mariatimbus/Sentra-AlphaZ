package app.sentra.mobile.data.db

import android.content.Context
import androidx.room.AutoMigration
import androidx.room.Database
import androidx.room.Room
import androidx.room.RoomDatabase
import androidx.room.TypeConverters

@Database(
    entities = [MessageEntity::class],
    version = 2,
    exportSchema = true,
    autoMigrations = [AutoMigration(from = 1, to = 2)], // v2: coloanele cozii (attempts, next_attempt_at, hub_persisted, last_error)
)
@TypeConverters(Converters::class)
abstract class SentraDatabase : RoomDatabase() {
    abstract fun messageDao(): MessageDao

    companion object {
        fun create(context: Context): SentraDatabase =
            Room.databaseBuilder(context, SentraDatabase::class.java, "sentra.db").build()
    }
}
