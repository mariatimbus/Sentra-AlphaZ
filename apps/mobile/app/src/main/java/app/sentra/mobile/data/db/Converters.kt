package app.sentra.mobile.data.db

import androidx.room.TypeConverter
import app.sentra.mobile.data.model.DeliveryState
import app.sentra.mobile.data.model.Priority
import java.time.Instant

/** Enum-urile sunt stocate cu valorile din contract (snake_case), timpii ca epoch millis UTC. */
class Converters {
    @TypeConverter fun instantToLong(value: Instant): Long = value.toEpochMilli()
    @TypeConverter fun longToInstant(value: Long): Instant = Instant.ofEpochMilli(value)

    @TypeConverter fun priorityToString(value: Priority): String = value.wire
    @TypeConverter fun stringToPriority(value: String): Priority = Priority.fromWire(value)

    @TypeConverter fun stateToString(value: DeliveryState): String = value.wire
    @TypeConverter fun stringToState(value: String): DeliveryState = DeliveryState.fromWire(value)
}
