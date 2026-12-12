package app.sentra.mobile.data.model

/** Valorile corespund enum-ului `priority` din shared/contracts/message.schema.json. */
enum class Priority(val wire: String, val rank: Int) {
    CRITICAL("critical", 0),
    URGENT("urgent", 1),
    NORMAL("normal", 2),
    LOW("low", 3);

    companion object {
        fun fromWire(value: String): Priority = entries.first { it.wire == value }
    }
}

/** Valorile corespund enum-ului `delivery_state` din message.schema.json. */
enum class DeliveryState(val wire: String) {
    QUEUED("queued"),
    RELAYED("relayed"),
    DELIVERED("delivered"),
    READ("read"),
    EXPIRED("expired"),
    FAILED("failed");

    companion object {
        fun fromWire(value: String): DeliveryState = entries.first { it.wire == value }
    }
}

/** Valorile corespund enum-ului `roles` din staff.schema.json. */
enum class StaffRole(val wire: String) {
    STAFF("staff"),
    MEDICAL_RESPONDER("medical_responder"),
    SECURITY_RESPONDER("security_responder"),
    FIRE_SAFETY("fire_safety"),
    LOGISTICS("logistics"),
    SUPERVISOR("supervisor"),
    COMMANDER("commander"),
    ADMINISTRATOR("administrator"),
}
