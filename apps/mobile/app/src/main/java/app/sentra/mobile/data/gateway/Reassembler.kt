package app.sentra.mobile.data.gateway

/** Reasamblează cadrele [transfer_id:u16][index:u8][count:u8][bucată] (ble-gateway.md), primite pe downlink. */
class Reassembler(private val nowMs: () -> Long = System::currentTimeMillis) {
    private class Transfer(val started: Long, val count: Int, val parts: HashMap<Int, ByteArray> = HashMap())
    private val transfers = HashMap<Int, Transfer>()

    /** Întoarce mesajul întreg când au sosit toate bucățile, altfel null. Cadrele greșite sunt ignorate. */
    fun add(frame: ByteArray): ByteArray? {
        val now = nowMs()
        transfers.entries.removeAll { now - it.value.started > TIMEOUT_MS }
        if (frame.size < BleGateway.HEADER) return null
        val tid = ((frame[0].toInt() and 0xFF) shl 8) or (frame[1].toInt() and 0xFF)
        val index = frame[2].toInt() and 0xFF
        val count = frame[3].toInt() and 0xFF
        if (count == 0 || index >= count) return null
        var t = transfers[tid]
        if (t == null || t.count != count) t = Transfer(now, count).also { transfers[tid] = it }
        t.parts[index] = frame.copyOfRange(BleGateway.HEADER, frame.size)
        if (t.parts.size < count) return null
        transfers.remove(tid)
        return (0 until count).fold(ByteArray(0)) { acc, i -> acc + t.parts.getValue(i) }
    }

    private companion object {
        const val TIMEOUT_MS = 30_000L
    }
}
