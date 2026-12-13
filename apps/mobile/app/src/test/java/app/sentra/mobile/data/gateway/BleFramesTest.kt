package app.sentra.mobile.data.gateway

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class BleFramesTest {
    private val data = ByteArray(1200) { (it % 251).toByte() }

    @Test fun framesFitMtuAndCarryHeader() {
        val frames = BleGateway.split(data, transferId = 0xABCD, mtu = 517)
        assertEquals(3, frames.size)
        frames.forEachIndexed { i, f ->
            assertTrue(f.size <= BleGateway.MAX_WRITE) // Pi-ul refuză scrieri peste 510 octeți
            assertEquals(0xAB.toByte(), f[0]); assertEquals(0xCD.toByte(), f[1])
            assertEquals(i.toByte(), f[2]); assertEquals(3.toByte(), f[3])
        }
    }

    @Test fun downlinkAndUplinkValuesStayWithin512AtMtu517() {
        assertEquals(512, BleGateway.maxValue(517))
        assertEquals(182, BleGateway.maxValue(185))
    }

    @Test fun messagesOf120And2000CharactersSplitIntoAcceptedWrites() {
        for (n in listOf(20, 120, 2000)) {
            val body = "ăîșțâ".repeat(n / 5 + 1).take(n)
            val envelope = Envelope.forChatMessage(
                app.sentra.mobile.data.model.ChatMessage(
                    id = java.util.UUID.randomUUID().toString(), eventId = app.sentra.mobile.data.model.DemoData.EVENT_ID,
                    senderId = "00000000-0000-0000-0000-000000000301", channelId = "00000000-0000-0000-0000-000000000401",
                    recipientId = null, body = body, priority = app.sentra.mobile.data.model.Priority.NORMAL,
                    createdAt = java.time.Instant.now(), expiresAt = java.time.Instant.now().plusSeconds(3600),
                    deliveryState = app.sentra.mobile.data.model.DeliveryState.QUEUED,
                ),
                keyId = "pi1",
            ).copy(authenticationTag = "x".repeat(43)).toJson().toByteArray(Charsets.UTF_8)
            val frames = BleGateway.split(envelope, 1, 517)
            assertTrue("$n caractere", frames.all { it.size <= 500 })
            assertArrayEquals(envelope, frames.flatMap { it.drop(BleGateway.HEADER) }.toByteArray())
        }
    }

    @Test fun reassembledEqualsOriginal() {
        val joined = BleGateway.split(data, 1, 185).flatMap { it.drop(BleGateway.HEADER) }.toByteArray()
        assertArrayEquals(data, joined)
    }

    @Test fun defaultMtuStillWorks() {
        val frames = BleGateway.split(ByteArray(100), 1, 23)
        assertEquals(7, frames.size) // 16 bytes payload per frame at MTU 23
    }

    @Test fun tooLargeIsRejected() {
        assertThrows(IllegalArgumentException::class.java) { BleGateway.split(ByteArray(16 * 256), 1, 23) }
    }
}
