package app.sentra.mobile.data.model

import java.time.Instant

/**
 * Date exclusiv sintetice pentru demo. ID-urile 0001, 0003, 0006 vin din shared/mocks/;
 * restul sunt locale aplicației mobile.
 */
object DemoData {
    const val EVENT_ID = "00000000-0000-0000-0000-000000000001"

    val me = StaffMember(
        id = "00000000-0000-0000-0000-000000000003",
        displayName = "Demo responder (synthetic)",
        roles = setOf(StaffRole.MEDICAL_RESPONDER),
    )

    val contacts = listOf(
        StaffMember(
            id = "00000000-0000-0000-0000-000000000201",
            displayName = "Demo security (synthetic)",
            roles = setOf(StaffRole.SECURITY_RESPONDER),
        ),
        StaffMember(
            id = "00000000-0000-0000-0000-000000000202",
            displayName = "Demo supervisor (synthetic)",
            roles = setOf(StaffRole.SUPERVISOR),
        ),
    )

    val staffById: Map<String, StaffMember> = (contacts + me).associateBy { it.id }

    val channels = listOf(
        Channel("00000000-0000-0000-0000-000000000101", "General", emptySet()),
        Channel("00000000-0000-0000-0000-000000000006", "Medical", setOf(StaffRole.MEDICAL_RESPONDER)),
        Channel("00000000-0000-0000-0000-000000000103", "Security", setOf(StaffRole.SECURITY_RESPONDER)),
        Channel("00000000-0000-0000-0000-000000000104", "Fire/Safety", setOf(StaffRole.FIRE_SAFETY)),
        Channel("00000000-0000-0000-0000-000000000105", "Logistics", setOf(StaffRole.LOGISTICS)),
        Channel("00000000-0000-0000-0000-000000000106", "Technical", setOf(StaffRole.STAFF, StaffRole.LOGISTICS)),
        Channel("00000000-0000-0000-0000-000000000107", "Supervisors", setOf(StaffRole.SUPERVISOR)),
    )

    val channelById: Map<String, Channel> = channels.associateBy { it.id }

    /** Mesajul din shared/mocks/messages.json plus un mesaj primit, ambele marcate SIMULARE. */
    fun seedMessages(now: Instant): List<ChatMessage> = listOf(
        ChatMessage(
            id = "00000000-0000-0000-0000-000000000005",
            eventId = EVENT_ID,
            senderId = me.id,
            channelId = "00000000-0000-0000-0000-000000000006",
            recipientId = null,
            body = "SIMULARE: persoană solicită ajutor în zona A.",
            priority = Priority.URGENT,
            createdAt = Instant.parse("2026-12-09T12:00:00Z"),
            expiresAt = Instant.parse("2026-12-09T12:15:00Z"),
            deliveryState = DeliveryState.QUEUED,
        ),
        ChatMessage(
            id = "00000000-0000-0000-0000-000000000301",
            eventId = EVENT_ID,
            senderId = contacts[1].id,
            channelId = "00000000-0000-0000-0000-000000000101",
            recipientId = null,
            body = "SIMULARE: briefing la poarta principală în 10 minute.",
            priority = Priority.NORMAL,
            createdAt = now.minusSeconds(600),
            expiresAt = now.plusSeconds(3000),
            deliveryState = DeliveryState.DELIVERED,
        ),
    )
}
