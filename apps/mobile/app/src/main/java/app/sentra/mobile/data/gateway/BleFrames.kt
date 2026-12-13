package app.sentra.mobile.data.gateway

import java.util.UUID

/** shared/protocols/ble-gateway.md */
object BleGateway {
    val SERVICE: UUID = UUID.fromString("39530001-996d-4089-838b-bbf647d690c1")
    val INBOX: UUID = UUID.fromString("39530002-996d-4089-838b-bbf647d690c1")
    val RESULT: UUID = UUID.fromString("39530003-996d-4089-838b-bbf647d690c1")
    /** Downlink: telefonul scrie [after:u32][chunk:u16], gateway-ul notifică [seq:u32][index:u8][count:u8][bucată]; count 0 = gata. */
    val DOWNLINK: UUID = UUID.fromString("39530004-996d-4089-838b-bbf647d690c1")
    /** Citire: cheia publică a hub-ului (PEM), ca telefonul să verifice downlink-ul și fără internet. */
    val HUB_KEY: UUID = UUID.fromString("39530006-996d-4089-838b-bbf647d690c1")
    val CCCD: UUID = UUID.fromString("00002902-0000-1000-8000-00805f9b34fb")
    const val HEADER = 4

    /** GATT limitează o valoare la 512 octeți; Android taie ce e mai lung, oricât de mare e MTU-ul (517 ar permite 514). */
    const val MAX_VALUE = 512

    /**
     * Scrierile spre gateway: BlueZ de pe Pi refuză peste 510 octeți (Invalid Attribute Value Length, măsurat la
     * MTU 517), deși GATT permite 512. 500 lasă o marjă. Un plic de mesaj are ~490 de octeți fără text, deci fără
     * asta orice text de peste ~17 caractere era refuzat.
     */
    const val MAX_WRITE = 500

    /** Cea mai mare notificare pe care o primim la MTU-ul dat (downlink). */
    fun maxValue(mtu: Int): Int = minOf(mtu - 3, MAX_VALUE)

    /** Cadre [transfer_id:u16][index:u8][count:u8][bucată]; fiecare încape într-o scriere acceptată de gateway. */
    fun split(data: ByteArray, transferId: Int, mtu: Int): List<ByteArray> {
        val size = minOf(maxValue(mtu), MAX_WRITE) - HEADER
        require(size > 0) { "MTU prea mic: $mtu" }
        val count = (data.size + size - 1) / size
        require(count in 1..255) { "Mesaj prea mare pentru BLE: ${data.size} bytes" }
        return (0 until count).map { i ->
            val slice = data.copyOfRange(i * size, minOf(data.size, (i + 1) * size))
            byteArrayOf((transferId shr 8).toByte(), transferId.toByte(), i.toByte(), count.toByte()) + slice
        }
    }
}
