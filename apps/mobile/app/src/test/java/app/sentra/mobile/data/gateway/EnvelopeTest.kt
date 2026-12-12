package app.sentra.mobile.data.gateway

import app.sentra.mobile.data.model.ChatMessage
import app.sentra.mobile.data.model.DeliveryState
import app.sentra.mobile.data.model.Priority
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Instant
import javax.crypto.spec.SecretKeySpec

class EnvelopeTest {
    private val message = ChatMessage(
        id = "11111111-2222-4333-8444-555555555555",
        eventId = "00000000-0000-0000-0000-000000000001",
        senderId = "00000000-0000-0000-0000-000000000301",
        channelId = "00000000-0000-0000-0000-000000000403",
        recipientId = null,
        body = "Pacient \"conștient\"\nzona A",
        priority = Priority.URGENT,
        createdAt = Instant.parse("2026-12-12T10:00:00Z"),
        expiresAt = Instant.parse("2026-12-12T10:15:00Z"),
        deliveryState = DeliveryState.QUEUED,
    )
    private val key = SecretKeySpec(ByteArray(32) { it.toByte() }, "HmacSHA256")

    @Test fun canonicalFollowsGatewayOrderWithoutHopLimit() {
        val e = Envelope.forChatMessage(message, "pi1")
        assertEquals(
            listOf(
                "1", message.id, message.eventId, message.senderId, "", message.channelId,
                "message", "urgent", "2026-12-12T10:00:00.000Z", "2026-12-12T10:15:00.000Z",
                "{\"body\":\"Pacient \\\"conștient\\\"\\nzona A\"}",
            ).joinToString("\n"),
            e.canonical(),
        )
    }

    /** Vector calculat independent în Python, cu aceeași formulă ca sim.py și hub-ul. */
    @Test fun signatureMatchesReferenceHmac() {
        val e = Envelope.forChatMessage(message, "pi1").signedWith(HmacSigner(key))
        assertEquals("d4oN2bqm3WanPSrKl9YpqCsjtkFTQQa_vRNrOIfysTU", e.authenticationTag)
    }

    @Test fun jsonHasSnakeCaseFieldsAndNullRecipient() {
        val json = Envelope.forChatMessage(message, "pi1").signedWith(HmacSigner(key)).toJson()
        listOf(
            "\"protocol_version\":1", "\"recipient_id\":null", "\"channel_id\":\"${message.channelId}\"",
            "\"hop_limit\":4", "\"key_id\":\"pi1\"", "\"type\":\"message\"",
            "\"payload\":\"{\\\"body\\\":\\\"Pacient \\\\\\\"conștient\\\\\\\"\\\\nzona A\\\"}\"",
        ).forEach { assertTrue("lipsește $it din $json", json.contains(it)) }
    }

    @Test fun timestampsAreUtcWithMillisAndZ() {
        assertEquals("2026-12-12T10:00:00.123Z", Envelope.timestamp(Instant.parse("2026-12-12T10:00:00.123456Z")))
    }

    @Test fun jsonEscapesControlCharacters() {
        assertEquals("\"a\\u0001b\\tc\"", Json.str("a\u0001b\tc"))
    }
}
