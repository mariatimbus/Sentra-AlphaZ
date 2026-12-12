package app.sentra.mobile.data.model

import java.time.Instant

/**
 * Date exclusiv sintetice, aliniate cu DemoSeed din backend (Sentra.Api/Services/Setup.cs):
 * același eveniment, aceleași ID-uri de staff (…0301–…0316) și de canale (…0401–…0408).
 * Altfel hub-ul respinge mesajele cu unknown_sender / unknown_channel.
 */
object DemoData {
    const val EVENT_ID = "00000000-0000-0000-0000-000000000001"

    /** Identitățile care pot fi alese pe telefon (Setări). Primul este implicit. */
    val identities = listOf(
        StaffMember("00000000-0000-0000-0000-000000000301", "Ioana P. · M1", setOf(StaffRole.MEDICAL_RESPONDER)),
        StaffMember("00000000-0000-0000-0000-000000000302", "Radu C. · M2", setOf(StaffRole.MEDICAL_RESPONDER)),
        StaffMember("00000000-0000-0000-0000-000000000305", "Andrei S. · S1", setOf(StaffRole.SECURITY_RESPONDER)),
        StaffMember("00000000-0000-0000-0000-000000000306", "Vlad T. · S2", setOf(StaffRole.SECURITY_RESPONDER)),
        StaffMember("00000000-0000-0000-0000-000000000315", "Ana Z. · Sup", setOf(StaffRole.SUPERVISOR)),
    )

    val staffById: Map<String, StaffMember> = identities.associateBy { it.id }

    fun identity(id: String?): StaffMember = staffById[id] ?: identities.first()

    /** Celelalte identități demo, ca destinatari pentru mesaje directe. */
    fun contactsFor(me: StaffMember): List<StaffMember> = identities.filter { it.id != me.id }

    val channels = listOf(
        Channel("00000000-0000-0000-0000-000000000401", "General", emptySet()),
        Channel("00000000-0000-0000-0000-000000000402", "Announcements", emptySet()),
        Channel("00000000-0000-0000-0000-000000000403", "Medical", setOf(StaffRole.MEDICAL_RESPONDER)),
        Channel("00000000-0000-0000-0000-000000000404", "Security", setOf(StaffRole.SECURITY_RESPONDER)),
        Channel("00000000-0000-0000-0000-000000000405", "Fire/Safety", setOf(StaffRole.FIRE_SAFETY)),
        Channel("00000000-0000-0000-0000-000000000406", "Logistics", setOf(StaffRole.LOGISTICS)),
        Channel("00000000-0000-0000-0000-000000000407", "Technical", setOf(StaffRole.STAFF, StaffRole.LOGISTICS)),
        Channel("00000000-0000-0000-0000-000000000408", "Supervisors", setOf(StaffRole.SUPERVISOR)),
    )

    val channelById: Map<String, Channel> = channels.associateBy { it.id }

    /** Din backend/src/Sentra.Api/Data/demo-zones.json. */
    val zones = listOf(
        Zone("00000000-0000-0000-0000-000000000201", "MAIN", "Main Stage", 44.248399, 28.635947, 54.0, "stage"),
        Zone("00000000-0000-0000-0000-000000000202", "ESSENCE", "Essence Stage", 44.247943, 28.633403, 33.0, "stage"),
        Zone("00000000-0000-0000-0000-000000000203", "FOOD", "Restaurants", 44.246389, 28.634548, 41.0, "hospitality"),
        Zone("00000000-0000-0000-0000-000000000204", "CHECK-IN", "Check-in · beach", 44.250916, 28.630426, 37.0, "gate"),
        Zone("00000000-0000-0000-0000-000000000205", "VIP", "VIP platform", 44.248247, 28.637407, 33.0, "hospitality"),
        Zone("00000000-0000-0000-0000-000000000206", "MED", "Hospital", 44.247233, 28.63771, 14.0, "service"),
        Zone("00000000-0000-0000-0000-000000000207", "HQ", "Staff HQ (assumed)", 44.249671, 28.634708, 16.0, "service"),
        Zone("00000000-0000-0000-0000-000000000208", "CAMP", "Camping", 44.245532, 28.634534, 144.0, "camp"),
        Zone("00000000-0000-0000-0000-000000000209", "CAMP IN", "Camping check-in", 44.245766, 28.631031, 17.0, "gate"),
        Zone("00000000-0000-0000-0000-000000000210", "FUN", "Ferris wheel", 44.246186, 28.636361, 20.0, "hospitality"),
        Zone("00000000-0000-0000-0000-000000000211", "TRAM", "Tram Stage", 44.24683, 28.632088, 20.0, "stage"),
        Zone("00000000-0000-0000-0000-000000000212", "PARK", "Parking", 44.244656, 28.641909, 138.0, "parking"),
        Zone("00000000-0000-0000-0000-000000000213", "ENTRY", "Entrance from Costinești", 44.249736, 28.631752, 22.0, "gate"),
    )

    val zoneById: Map<String, Zone> = zones.associateBy { it.id }

    /** Un mesaj primit în General, marcat SIMULARE, ca lista să nu fie goală la prima pornire. */
    fun seedMessages(now: Instant): List<ChatMessage> = listOf(
        ChatMessage(
            id = "00000000-0000-0000-0000-000000000501",
            eventId = EVENT_ID,
            senderId = "00000000-0000-0000-0000-000000000315",
            channelId = "00000000-0000-0000-0000-000000000401",
            recipientId = null,
            body = "SIMULARE: briefing la poarta principală în 10 minute.",
            priority = Priority.NORMAL,
            createdAt = now.minusSeconds(600),
            expiresAt = now.plusSeconds(3000),
            deliveryState = DeliveryState.DELIVERED,
        ),
    )
}
