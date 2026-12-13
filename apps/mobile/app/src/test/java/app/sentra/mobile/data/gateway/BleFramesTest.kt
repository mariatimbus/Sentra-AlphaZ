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
            assertTrue(f.size <= BleGateway.MAX_VALUE) // GATT: Android taie valorile mai lungi de 512
            assertEquals(0xAB.toByte(), f[0]); assertEquals(0xCD.toByte(), f[1])
            assertEquals(i.toByte(), f[2]); assertEquals(3.toByte(), f[3])
        }
    }

    @Test fun downlinkAndUplinkValuesStayWithin512AtMtu517() {
        assertEquals(512, BleGateway.maxValue(517))
        assertEquals(182, BleGateway.maxValue(185))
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
