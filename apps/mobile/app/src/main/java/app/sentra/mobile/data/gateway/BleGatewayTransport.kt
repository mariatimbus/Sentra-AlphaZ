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
import app.sentra.mobile.data.transport.HubResults
import app.sentra.mobile.data.transport.MessageTransport
import app.sentra.mobile.data.transport.SendOutcome
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.delay
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withTimeout
import kotlinx.coroutines.withTimeoutOrNull
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.nio.ByteBuffer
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

    override suspend fun send(envelope: Envelope): SendOutcome = mutex.withLock {
        val config = settings.load()
        val signer = settings.signer()
        if (!config.hasKey || signer == null) return SendOutcome.Retry("not_configured")
        if (!hasPermissions(context)) return fail("lipsesc permisiunile Bluetooth (Setări → Permite Bluetooth)")
        val adapter = context.getSystemService(BluetoothManager::class.java)?.adapter
        if (adapter == null || !adapter.isEnabled) return fail("Bluetooth este oprit")

        val signed = envelope.copy(keyId = config.keyId).signedWith(signer)
        live?.let { session ->
            return try {
                deliver(session, liveMtu, signed, envelope.messageId)
            } catch (e: Exception) {
                fail("eroare BLE: ${e.message ?: e::class.simpleName}")
            }
        }
        val device = try {
            withTimeoutOrNull(SCAN_TIMEOUT_MS) { scan(adapter.bluetoothLeScanner) }
        } catch (e: IllegalStateException) {
            return fail(e.message ?: "scanare eșuată")
        } ?: return fail("niciun gateway SENTRA în apropiere")

        val session = try {
            connect(device)
        } catch (e: Exception) {
            return fail("eroare BLE: ${e.message ?: e::class.simpleName}")
        }
        try {
            val mtu = session.requestMtu(517)
            session.subscribe(BleGateway.RESULT)
            return deliver(session, mtu, signed, envelope.messageId)
        } catch (e: Exception) {
            return fail("eroare BLE: ${e.message ?: e::class.simpleName}")
        } finally {
            session.close()
        }
    }

    /** Scrie envelope-ul în cadre și așteaptă rezultatul hub-ului. Apelat cu mutex-ul ținut. */
    private suspend fun deliver(session: GattSession, mtu: Int, envelope: Envelope, messageId: String): SendOutcome {
        transferId = (transferId + 1) and 0xFFFF
        for (frame in BleGateway.split(envelope.toJson().toByteArray(Charsets.UTF_8), transferId, mtu)) {
            session.write(BleGateway.INBOX, frame)
        }
        val reply = withTimeoutOrNull(RESULT_TIMEOUT_MS) { session.awaitResult(messageId) }
            ?: return fail("gateway-ul nu a răspuns; se reîncearcă")
        val outcome = HubResults.outcome(reply.result, reply.reason, viaGateway = true)
        status.report("gateway: ${reply.result}${reply.reason?.let { " ($it)" } ?: ""}", ok = outcome is SendOutcome.Relayed)
        return outcome
    }

    /** Conexiunea ținută deschisă de listen(); send() o folosește și el, fiindcă Samsung nu mai vede în scanare un gateway deja conectat. */
    @Volatile private var live: GattSession? = null
    private var liveMtu = 23

    /**
     * Downlink: ține o conexiune deschisă cu gateway-ul. Cere întâi ce s-a adunat după `after`,
     * apoi primește pe loc mesajele noi, pe care gateway-ul le împinge. Revine când conexiunea cade.
     * Mutex-ul e ținut doar la pornire; apoi send() trimite prin aceeași conexiune.
     */
    suspend fun listen(
        after: Long,
        onEnvelope: suspend (String) -> Unit,
        onCursor: (Long) -> Unit,
        needHubKey: () -> Boolean = { false },
        onHubKey: (String) -> Unit = {},
        onConnected: (String) -> Unit = {},
    ) {
        if (!hasPermissions(context)) return
        val adapter = context.getSystemService(BluetoothManager::class.java)?.adapter
        if (adapter == null || !adapter.isEnabled) return
        val device = runCatching { withTimeoutOrNull(SCAN_TIMEOUT_MS) { scan(adapter.bluetoothLeScanner) } }.getOrNull()
            ?: return
        val session = mutex.withLock { runCatching { connect(device) }.getOrNull() } ?: return
        try {
            mutex.withLock {
                val mtu = session.requestMtu(517)
                session.subscribe(BleGateway.RESULT)
                session.subscribe(BleGateway.DOWNLINK)
                val request = ByteBuffer.allocate(6).putInt(after.toInt()).putShort((mtu - 3).toShort()).array()
                session.write(BleGateway.DOWNLINK, request)
                if (needHubKey()) runCatching { session.read(BleGateway.HUB_KEY) }.getOrNull()
                    ?.toString(Charsets.UTF_8)?.takeIf { it.contains("BEGIN PUBLIC KEY") }?.let(onHubKey)
                liveMtu = mtu
                live = session
            }
            onConnected(device.name ?: "gateway")
            val buffer = ByteArrayOutputStream()
            var expected = 0
            while (true) {
                val f = session.downFrames.receive() // aruncă excepție când conexiunea se închide
                if (f.size < 6) continue
                val seq = ByteBuffer.wrap(f, 0, 4).int.toLong() and 0xFFFFFFFFL
                val index = f[4].toInt() and 0xFF
                val count = f[5].toInt() and 0xFF
                if (count == 0) { onCursor(seq); continue } // „gata”: tot ce e până la seq a ajuns
                if (index != expected) { // cadru pierdut: renunțăm la envelope-ul ăsta, vine din nou la reconectare
                    buffer.reset()
                    expected = 0
                    if (index != 0) continue
                }
                buffer.write(f, 6, f.size - 6)
                expected++
                if (expected == count) {
                    onEnvelope(buffer.toString(Charsets.UTF_8.name()))
                    buffer.reset()
                    expected = 0
                }
            }
        } catch (e: Exception) {
            return
        } finally {
            live = null
            session.close()
        }
    }

    /** Pi 3 (Wi-Fi și BLE pe același radio) mai pierde cererea de conexiune: status 133. Reîncercăm de câteva ori. */
    private suspend fun connect(device: BluetoothDevice): GattSession {
        var last: Exception? = null
        repeat(CONNECT_ATTEMPTS) {
            val session = GattSession(device)
            try {
                withTimeout(CONNECT_TIMEOUT_MS) { session.open() }
                return session
            } catch (e: Exception) {
                session.close()
                last = e
                delay(1_000)
            }
        }
        throw last!!
    }

    private fun fail(text: String): SendOutcome {
        status.report(text, ok = false)
        return SendOutcome.Retry(text)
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
        private var readDone = CompletableDeferred<ByteArray>()
        private val notifications = Channel<String>(Channel.UNLIMITED)
        val downFrames = Channel<ByteArray>(Channel.UNLIMITED)

        private val callback = object : BluetoothGattCallback() {
            override fun onConnectionStateChange(g: BluetoothGatt, status: Int, newState: Int) {
                if (newState == BluetoothProfile.STATE_CONNECTED && status == BluetoothGatt.GATT_SUCCESS) {
                    connected.complete(Unit)
                } else {
                    val e = IllegalStateException("conexiune închisă ($status)")
                    listOf(connected, discovered, mtuChanged, written, descriptorWritten).forEach { it.completeExceptionally(e) }
                    notifications.close(e)
                    downFrames.close(e)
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

            override fun onCharacteristicRead(g: BluetoothGatt, c: BluetoothGattCharacteristic, value: ByteArray, status: Int) {
                if (status == BluetoothGatt.GATT_SUCCESS) readDone.complete(value.copyOf())
                else readDone.completeExceptionally(IllegalStateException("citire eșuată ($status)"))
            }

            @Deprecated("Android 12 și mai vechi")
            @Suppress("DEPRECATION")
            override fun onCharacteristicRead(g: BluetoothGatt, c: BluetoothGattCharacteristic, status: Int) {
                if (Build.VERSION.SDK_INT >= 33) return // pe 33+ vine varianta cu value
                if (status == BluetoothGatt.GATT_SUCCESS) readDone.complete((c.value ?: ByteArray(0)).copyOf())
                else readDone.completeExceptionally(IllegalStateException("citire eșuată ($status)"))
            }

            override fun onDescriptorWrite(g: BluetoothGatt, d: BluetoothGattDescriptor, status: Int) {
                descriptorWritten.complete(status)
            }

            override fun onCharacteristicChanged(g: BluetoothGatt, c: BluetoothGattCharacteristic, value: ByteArray) {
                if (c.uuid == BleGateway.RESULT) notifications.trySend(value.toString(Charsets.UTF_8))
                if (c.uuid == BleGateway.DOWNLINK) downFrames.trySend(value.copyOf())
            }

            @Deprecated("Android 12 și mai vechi")
            @Suppress("DEPRECATION")
            override fun onCharacteristicChanged(g: BluetoothGatt, c: BluetoothGattCharacteristic) {
                if (c.uuid == BleGateway.RESULT) notifications.trySend((c.value ?: ByteArray(0)).toString(Charsets.UTF_8))
                if (c.uuid == BleGateway.DOWNLINK) downFrames.trySend((c.value ?: ByteArray(0)).copyOf())
            }
        }

        suspend fun open() {
            gatt = device.connectGatt(context, false, callback, BluetoothDevice.TRANSPORT_LE)
            connected.await()
            check(gatt!!.discoverServices()) { "discoverServices a eșuat" }
            discovered.await()
            checkNotNull(service()) { "dispozitivul nu are serviciul SENTRA" }
        }

        suspend fun read(uuid: java.util.UUID): ByteArray {
            val c = service()!!.getCharacteristic(uuid) ?: error("lipsește caracteristica $uuid")
            readDone = CompletableDeferred()
            check(gatt!!.readCharacteristic(c)) { "citirea nu a pornit" }
            return withTimeout(OP_TIMEOUT_MS) { readDone.await() }
        }

        suspend fun requestMtu(mtu: Int): Int {
            mtuChanged = CompletableDeferred()
            if (!gatt!!.requestMtu(mtu)) return 23
            return withTimeoutOrNull(3_000) { mtuChanged.await() } ?: 23
        }

        @Suppress("DEPRECATION")
        suspend fun subscribe(uuid: java.util.UUID) {
            val g = gatt!!
            val c = service()!!.getCharacteristic(uuid) ?: error("lipsește caracteristica $uuid")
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
        suspend fun write(uuid: java.util.UUID, frame: ByteArray) {
            val g = gatt!!
            val c = service()!!.getCharacteristic(uuid) ?: error("lipsește caracteristica $uuid")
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
            downFrames.close()
        }

        private fun service() = gatt?.getService(BleGateway.SERVICE)
    }

    companion object {
        private const val SCAN_TIMEOUT_MS = 8_000L
        private const val CONNECT_TIMEOUT_MS = 15_000L
        private const val OP_TIMEOUT_MS = 5_000L
        private const val RESULT_TIMEOUT_MS = 10_000L
        private const val CONNECT_ATTEMPTS = 3

        /** Permisiunile cerute la rulare: Android 12+ are permisiuni BLE dedicate, înainte era nevoie de locație. */
        val requiredPermissions: Array<String> =
            if (Build.VERSION.SDK_INT >= 31) arrayOf(Manifest.permission.BLUETOOTH_SCAN, Manifest.permission.BLUETOOTH_CONNECT)
            else arrayOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION)

        /** Ce cerem la pornire: Bluetooth plus notificări (Android 13+), pentru alertele de incident asignat. */
        val requestedPermissions: Array<String> =
            if (Build.VERSION.SDK_INT >= 33) requiredPermissions + Manifest.permission.POST_NOTIFICATIONS else requiredPermissions

        fun hasPermissions(context: Context) = requiredPermissions.all {
            context.checkSelfPermission(it) == PackageManager.PERMISSION_GRANTED
        }
    }
}
