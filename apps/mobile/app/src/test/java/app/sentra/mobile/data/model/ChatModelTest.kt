package app.sentra.mobile.data.model

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Instant

class ChatModelTest {
    private val created = Instant.parse("2026-12-09T12:00:00Z")
    private val expires = Instant.parse("2026-12-09T12:15:00Z")

    private fun message(state: DeliveryState) = ChatMessage(
        id = "m", eventId = DemoData.EVENT_ID, senderId = DemoData.identities.first().id,
        channelId = "c", recipientId = null, body = "x", priority = Priority.URGENT,
        createdAt = created, expiresAt = expires, deliveryState = state,
    )

    @Test fun pendingMessageShowsExpiredAfterDeadline() {
        val after = expires.plusSeconds(1)
        assertEquals(DeliveryState.EXPIRED, message(DeliveryState.QUEUED).effectiveState(after))
        assertEquals(DeliveryState.EXPIRED, message(DeliveryState.RELAYED).effectiveState(after))
    }

    @Test fun messageConfirmedByHubNeverBecomesExpired() {
        val confirmed = message(DeliveryState.RELAYED).copy(hubPersisted = true)
        assertEquals(DeliveryState.RELAYED, confirmed.effectiveState(expires.plusSeconds(3600)))
    }

    @Test fun deliveredMessageNeverBecomesExpired() {
        assertEquals(DeliveryState.DELIVERED, message(DeliveryState.DELIVERED).effectiveState(expires.plusSeconds(60)))
    }

    @Test fun pendingMessageBeforeDeadlineKeepsState() {
        assertEquals(DeliveryState.QUEUED, message(DeliveryState.QUEUED).effectiveState(created))
    }

    @Test fun channelVisibilityFollowsRoles() {
        val medical = DemoData.channels.first { it.name == "Medical" }
        val security = DemoData.channels.first { it.name == "Security" }
        val general = DemoData.channels.first { it.name == "General" }
        val medic = DemoData.identities.first()
        val supervisor = DemoData.identities.first { StaffRole.SUPERVISOR in it.roles }

        assertTrue(general.isVisibleTo(medic))
        assertTrue(medical.isVisibleTo(medic))
        assertFalse(security.isVisibleTo(medic))
        assertTrue(security.isVisibleTo(supervisor))
    }

    @Test fun wireValuesMatchContract() {
        assertEquals(listOf("critical", "urgent", "normal", "low"), Priority.entries.map { it.wire })
        assertEquals(
            listOf("queued", "relayed", "delivered", "read", "expired", "failed"),
            DeliveryState.entries.map { it.wire },
        )
    }
}
