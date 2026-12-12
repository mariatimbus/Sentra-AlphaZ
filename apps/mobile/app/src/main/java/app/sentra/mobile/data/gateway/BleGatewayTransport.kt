package app.sentra.mobile.data.gateway

import android.Manifest
import android.annotation.SuppressLint
import android.bluetooth.BluetoothDevice
import android.bluetooth.BluetoothGatt
import android.bluetooth.BluetoothGattCallback
import android.bluetooth.BluetoothGattCharacteristic
import android.bluetooth.BluetoothGattDescriptor
import android.bluetooth.BluetoothManager
import android.bluetooth.BluetoothProfile
import android.bluetooth.BluetoothStatusCodes
import android.bluetooth.le.ScanCallback
import android.bluetooth.le.ScanFilter
import android.bluetooth.le.ScanResult
import android.bluetooth.le.ScanSettings
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.os.ParcelUuid
import app.sentra.mobile.data.model.ChatMessage
import app.sentra.mobile.data.transport.MessageTransport
import app.sentra.mobile.data.transport.SendOutcome
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withTimeout
import kotlinx.coroutines.withTimeoutOrNull
import org.json.JSONObject
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException
import kotlin.random.Random

/**
 * Etapa 3: telefonul predă envelope-ul semnat unui gateway BLE (Raspberry Pi), care îl duce la hub.
 * Protocol: shared/protocols/ble-gateway.md. O conexiune scurtă per mesaj: simplu și rezistent la deconectări.
 */
@SuppressLint("MissingPermission") // verificat în hasPermissions() înainte de orice apel BLE
class BleGatewayTransport(
    private val context: Context,
    private val settings: GatewaySettings,
    private val status: GatewayStatus,
) : MessageTransport {
    private val mutex = Mutex()
    private var transferId = Random.nextInt(0, 0x10000)

    override suspend fun send(message: ChatMessage): SendOutcome = mutex.withLock {
        val config = settings.load()
        val signer = settings.signer()
        if (!config.hasKey || signer == null) return SendOutcome.NO_PATH
        if (!hasPermissions(context)) return fail("lipsesc permisiunile Bluetooth (Setări → Permite Bluetooth)")
        val adapter = context.getSystemService(BluetoothManager::class.java)?.adapter
        if (adapter == null || !adapter.isEnabled) return fail("Bluetooth este oprit")

        val envelope = Envelope.forChatMessage(message, config.keyId).signedWith(signer)
        val device = try {
            withTimeoutOrNull(SCAN_TIMEOUT_MS) { scan(adapter.bluetoothLeScanner) }
        } catch (e: IllegalStateException) {
            return fail(e.message ?: "scanare eșuată")
        } ?: return fail("niciun gateway SENTRA în apropiere")

        val session = GattSession(device)
        try {
            withTimeout(CONNECT_TIMEOUT_MS) { session.open() }
            val mtu = session.requestMtu(517)
            session.subscribe()
            transferId = (transferId + 1) and 0xFFFF
            for (frame in BleGateway.split(envelope.toJson().toByteArray(Charsets.UTF_8), transferId, mtu)) {
                session.write(frame)
            }
            val reply = withTimeoutOrNull(RESULT_TIMEOUT_MS) { session.awaitResult(message.id) }
                ?: return fail("gateway-ul nu a răspuns; se reîncearcă")
            val text = "${device.name ?: "gateway"}: ${reply.result}${reply.reason?.let { " ($it)" } ?: ""}"
            return when (reply.result) {
                "accepted", "duplicate", "queued" -> SendOutcome.RELAYED.also { status.report(text, ok = true) }
                else -> SendOutcome.FAILED.also { status.report(text, ok = false) }
            }
        } catch (e: Exception) {
            return fail("eroare BLE: ${e.message ?: e::class.simpleName}")
        } finally {
            session.close()
        }
    }

    private fun fail(text: String): SendOutcome {
        status.report(text, ok = false)
        return SendOutcome.NO_PATH
    }

    private suspend fun scan(scanner: android.bluetooth.le.BluetoothLeScanner): BluetoothDevice =
        suspendCancellableCoroutine { cont ->
            val callback = object : ScanCallback() {
                override fun onScanResult(callbackType: Int, result: ScanResult) {
                    scanner.stopScan(this)
                    if (cont.isActive) cont.resume(result.device)
                }

                override fun onScanFailed(errorCode: Int) {
                    if (cont.isActive) cont.resumeWithException(IllegalStateException("scanare BLE eșuată ($errorCode)"))
                }
            }
            val filter = ScanFilter.Builder().setServiceUuid(ParcelUuid(BleGateway.SERVICE)).build()
            val scanSettings = ScanSettings.Builder().setScanMode(ScanSettings.SCAN_MODE_LOW_LATENCY).build()
            scanner.startScan(listOf(filter), scanSettings, callback)
            cont.invokeOnCancellation { runCatching { scanner.stopScan(callback) } }
        }

    private data class Reply(val messageId: String?, val result: String, val reason: String?)

    /** Învelește callback-urile BluetoothGatt în funcții suspend, câte o operație pe rând. */
    private inner class GattSession(private val device: BluetoothDevice) {
        private var gatt: BluetoothGatt? = null
        private var connected = CompletableDeferred<Unit>()
        private var discovered = CompletableDeferred<Unit>()
        private var mtuChanged = CompletableDeferred<Int>()
        private var written = CompletableDeferred<Int>()
        private var descriptorWritten = CompletableDeferred<Int>()
        private val notifications = Channel<String>(Channel.UNLIMITED)

        private val callback = object : BluetoothGattCallback() {
            override fun onConnectionStateChange(g: BluetoothGatt, status: Int, newState: Int) {
                if (newState == BluetoothProfile.STATE_CONNECTED && status == BluetoothGatt.GATT_SUCCESS) {
                    connected.complete(Unit)
                } else {
                    val e = IllegalStateException("conexiune închisă ($status)")
                    listOf(connected, discovered, mtuChanged, written, descriptorWritten).forEach { it.completeExceptionally(e) }
                    notifications.close(e)
                }
            }

            override fun onServicesDiscovered(g: BluetoothGatt, status: Int) {
                if (status == BluetoothGatt.GATT_SUCCESS) discovered.complete(Unit)
                else discovered.completeExceptionally(IllegalStateException("servicii negăsite ($status)"))
            }

            override fun onMtuChanged(g: BluetoothGatt, mtu: Int, status: Int) {
                mtuChanged.complete(if (status == BluetoothGatt.GATT_SUCCESS) mtu else 23)
            }

            override fun onCharacteristicWrite(g: BluetoothGatt, c: BluetoothGattCharacteristic, status: Int) {
                written.complete(status)
            }

            override fun onDescriptorWrite(g: BluetoothGatt, d: BluetoothGattDescriptor, status: Int) {
                descriptorWritten.complete(status)
            }

            override fun onCharacteristicChanged(g: BluetoothGatt, c: BluetoothGattCharacteristic, value: ByteArray) {
                if (c.uuid == BleGateway.RESULT) notifications.trySend(value.toString(Charsets.UTF_8))
            }

            @Deprecated("Android 12 și mai vechi")
            @Suppress("DEPRECATION")
            override fun onCharacteristicChanged(g: BluetoothGatt, c: BluetoothGattCharacteristic) {
                if (c.uuid == BleGateway.RESULT) notifications.trySend((c.value ?: ByteArray(0)).toString(Charsets.UTF_8))
            }
        }

        suspend fun open() {
            gatt = device.connectGatt(context, false, callback, BluetoothDevice.TRANSPORT_LE)
            connected.await()
            check(gatt!!.discoverServices()) { "discoverServices a eșuat" }
            discovered.await()
            checkNotNull(service()) { "dispozitivul nu are serviciul SENTRA" }
        }

        suspend fun requestMtu(mtu: Int): Int {
            mtuChanged = CompletableDeferred()
            if (!gatt!!.requestMtu(mtu)) return 23
            return withTimeoutOrNull(3_000) { mtuChanged.await() } ?: 23
        }

        @Suppress("DEPRECATION")
        suspend fun subscribe() {
            val g = gatt!!
            val c = service()!!.getCharacteristic(BleGateway.RESULT) ?: error("lipsește caracteristica result")
            check(g.setCharacteristicNotification(c, true)) { "notificările nu pot fi activate" }
            val d = c.getDescriptor(BleGateway.CCCD) ?: error("lipsește descriptorul CCCD")
            descriptorWritten = CompletableDeferred()
            val enable = BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE
            val started = if (Build.VERSION.SDK_INT >= 33) {
                g.writeDescriptor(d, enable) == BluetoothStatusCodes.SUCCESS
            } else {
                d.value = enable
                g.writeDescriptor(d)
            }
            check(started) { "abonarea la rezultate a eșuat" }
            check(withTimeout(OP_TIMEOUT_MS) { descriptorWritten.await() } == BluetoothGatt.GATT_SUCCESS) { "abonare refuzată" }
        }

        @Suppress("DEPRECATION")
        suspend fun write(frame: ByteArray) {
            val g = gatt!!
            val c = service()!!.getCharacteristic(BleGateway.INBOX) ?: error("lipsește caracteristica inbox")
            written = CompletableDeferred()
            val type = BluetoothGattCharacteristic.WRITE_TYPE_DEFAULT
            val started = if (Build.VERSION.SDK_INT >= 33) {
                g.writeCharacteristic(c, frame, type) == BluetoothStatusCodes.SUCCESS
            } else {
                c.value = frame
                c.writeType = type
                g.writeCharacteristic(c)
            }
            check(started) { "scrierea nu a pornit" }
            check(withTimeout(OP_TIMEOUT_MS) { written.await() } == BluetoothGatt.GATT_SUCCESS) { "scriere refuzată" }
        }

        /** Așteaptă rezultatul pentru acest mesaj; ignoră notificările pentru alte telefoane. */
        suspend fun awaitResult(messageId: String): Reply {
            while (true) {
                val json = JSONObject(notifications.receive())
                val id = if (json.isNull("message_id")) null else json.getString("message_id")
                val reply = Reply(id, json.getString("result"), if (json.isNull("reason")) null else json.getString("reason"))
                if (id.equals(messageId, ignoreCase = true) || (id == null && reply.result == "rejected")) return reply
            }
        }

        fun close() {
            runCatching { gatt?.disconnect() }
            runCatching { gatt?.close() }
            notifications.close()
        }

        private fun service() = gatt?.getService(BleGateway.SERVICE)
    }

    companion object {
        private const val SCAN_TIMEOUT_MS = 8_000L
        private const val CONNECT_TIMEOUT_MS = 15_000L
        private const val OP_TIMEOUT_MS = 5_000L
        private const val RESULT_TIMEOUT_MS = 10_000L

        /** Permisiunile cerute la rulare: Android 12+ are permisiuni BLE dedicate, înainte era nevoie de locație. */
        val requiredPermissions: Array<String> =
            if (Build.VERSION.SDK_INT >= 31) arrayOf(Manifest.permission.BLUETOOTH_SCAN, Manifest.permission.BLUETOOTH_CONNECT)
            else arrayOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION)

        fun hasPermissions(context: Context) = requiredPermissions.all {
            context.checkSelfPermission(it) == PackageManager.PERMISSION_GRANTED
        }
    }
}
