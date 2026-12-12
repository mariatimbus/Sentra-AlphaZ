package app.sentra.mobile.data.db

import android.content.Context
import androidx.room.AutoMigration
import androidx.room.Database
import androidx.room.Room
import androidx.room.RoomDatabase
import androidx.room.TypeConverters

@Database(
    entities = [MessageEntity::class, ReportEntity::class, IncidentEntity::class],
    version = 5,
    exportSchema = true,
    autoMigrations = [
        AutoMigration(from = 1, to = 2), // v2: coloanele cozii (attempts, next_attempt_at, hub_persisted, last_error)
        AutoMigration(from = 2, to = 3), // v3: tabela reports (incident și SOS)
        AutoMigration(from = 3, to = 4), // v4: tabela incidents (asignări de la hub și decizia mea)
        AutoMigration(from = 4, to = 5), // v5: prioritatea incidentului asignat
    ],
)
@TypeConverters(Converters::class)
abstract class SentraDatabase : RoomDatabase() {
    abstract fun messageDao(): MessageDao
    abstract fun reportDao(): ReportDao
    abstract fun incidentDao(): IncidentDao

    companion object {
        fun create(context: Context): SentraDatabase =
            Room.databaseBuilder(context, SentraDatabase::class.java, "sentra.db").build()
    }
}
