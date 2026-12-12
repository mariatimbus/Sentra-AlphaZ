package app.sentra.mobile.data.gateway

import android.annotation.SuppressLint
import android.bluetooth.BluetoothDevice
import android.bluetooth.BluetoothGatt
import android.bluetooth.BluetoothGattCallback
import android.bluetooth.BluetoothGattCharacteristic
import android.bluetooth.BluetoothGattDescriptor
import android.bluetooth.BluetoothProfile
import android.bluetooth.BluetoothStatusCodes
import android.bluetooth.le.BluetoothLeScanner
import android.bluetooth.le.ScanCallback
import android.bluetooth.le.ScanFilter
import android.bluetooth.le.ScanResult
import android.bluetooth.le.ScanSettings
import android.content.Context
import android.os.Build
import android.os.ParcelUuid
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withTimeout
import kotlinx.coroutines.withTimeoutOrNull
import java.util.UUID
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException

/** Caută primul gateway SENTRA (după UUID-ul serviciului). Permisiunile sunt verificate de apelant. */
@SuppressLint("MissingPermission")
suspend fun scanForGateway(scanner: BluetoothLeScanner): BluetoothDevice =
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
        val settings = ScanSettings.Builder().setScanMode(ScanSettings.SCAN_MODE_LOW_LATENCY).build()
        scanner.startScan(listOf(filter), settings, callback)
        cont.invokeOnCancellation { runCatching { scanner.stopScan(callback) } }
    }

/**
 * O conexiune GATT la gateway, cu callback-urile BluetoothGatt învelite în funcții suspend.
 * Operațiile GATT se fac strict una câte una (cerință Android), de aceea sunt serializate cu un mutex.
 * Notificările (result, downlink) sosesc pe [notifications]; [closed] se completează la deconectare.
 */
@SuppressLint("MissingPermission")
class GattClient(private val context: Context, private val device: BluetoothDevice) {
    private var gatt: BluetoothGatt? = null
    private val ops = Mutex()
    private val connected = CompletableDeferred<Unit>()
    private val discovered = CompletableDeferred<Unit>()
    private var mtuChanged = CompletableDeferred<Int>()
    private var written = CompletableDeferred<Int>()
    private var descriptorWritten = CompletableDeferred<Int>()
    private var readDone = CompletableDeferred<ByteArray>()
    val notifications = Channel<Pair<UUID, ByteArray>>(Channel.UNLIMITED)
    val closed = CompletableDeferred<Unit>()
    val name: String get() = device.name ?: "gateway"

    private val callback = object : BluetoothGattCallback() {
        override fun onConnectionStateChange(g: BluetoothGatt, status: Int, newState: Int) {
            if (newState == BluetoothProfile.STATE_CONNECTED && status == BluetoothGatt.GATT_SUCCESS) {
                connected.complete(Unit)
            } else {
                val e = IllegalStateException("conexiune închisă ($status)")
                listOf(connected, discovered, mtuChanged, written, descriptorWritten).forEach { it.completeExceptionally(e) }
                readDone.completeExceptionally(e)
                notifications.close()
                closed.complete(Unit)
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

        override fun onCharacteristicRead(g: BluetoothGatt, c: BluetoothGattCharacteristic, value: ByteArray, status: Int) {
            if (status == BluetoothGatt.GATT_SUCCESS) readDone.complete(value) else readDone.completeExceptionally(IllegalStateException("citire eșuată ($status)"))
        }

        @Deprecated("Android 12 și mai vechi")
        @Suppress("DEPRECATION")
        override fun onCharacteristicRead(g: BluetoothGatt, c: BluetoothGattCharacteristic, status: Int) {
            onCharacteristicRead(g, c, c.value ?: ByteArray(0), status)
        }

        override fun onCharacteristicChanged(g: BluetoothGatt, c: BluetoothGattCharacteristic, value: ByteArray) {
            notifications.trySend(c.uuid to value)
        }

        @Deprecated("Android 12 și mai vechi")
        @Suppress("DEPRECATION")
        override fun onCharacteristicChanged(g: BluetoothGatt, c: BluetoothGattCharacteristic) {
            notifications.trySend(c.uuid to (c.value ?: ByteArray(0)).copyOf())
        }
    }

    suspend fun open(timeoutMs: Long = 15_000) = withTimeout(timeoutMs) {
        gatt = device.connectGatt(context, false, callback, BluetoothDevice.TRANSPORT_LE)
        connected.await()
        check(gatt!!.discoverServices()) { "discoverServices a eșuat" }
        discovered.await()
        checkNotNull(gatt!!.getService(BleGateway.SERVICE)) { "dispozitivul nu are serviciul SENTRA" }
    }

    fun has(uuid: UUID): Boolean = gatt?.getService(BleGateway.SERVICE)?.getCharacteristic(uuid) != null

    suspend fun requestMtu(mtu: Int): Int = ops.withLock {
        mtuChanged = CompletableDeferred()
        if (!gatt!!.requestMtu(mtu)) return@withLock 23
        withTimeoutOrNull(3_000) { mtuChanged.await() } ?: 23
    }

    @Suppress("DEPRECATION")
    suspend fun subscribe(uuid: UUID) = ops.withLock {
        val g = gatt!!
        val c = characteristic(uuid)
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
        check(started) { "abonarea a eșuat" }
        check(withTimeout(OP_TIMEOUT_MS) { descriptorWritten.await() } == BluetoothGatt.GATT_SUCCESS) { "abonare refuzată" }
    }

    @Suppress("DEPRECATION")
    suspend fun write(uuid: UUID, value: ByteArray) = ops.withLock {
        val g = gatt!!
        val c = characteristic(uuid)
        written = CompletableDeferred()
        val type = BluetoothGattCharacteristic.WRITE_TYPE_DEFAULT
        val started = if (Build.VERSION.SDK_INT >= 33) {
            g.writeCharacteristic(c, value, type) == BluetoothStatusCodes.SUCCESS
        } else {
            c.value = value
            c.writeType = type
            g.writeCharacteristic(c)
        }
        check(started) { "scrierea nu a pornit" }
        check(withTimeout(OP_TIMEOUT_MS) { written.await() } == BluetoothGatt.GATT_SUCCESS) { "scriere refuzată" }
    }

    suspend fun read(uuid: UUID): ByteArray = ops.withLock {
        readDone = CompletableDeferred()
        check(gatt!!.readCharacteristic(characteristic(uuid))) { "citirea nu a pornit" }
        withTimeout(OP_TIMEOUT_MS) { readDone.await() }
    }

    fun close() {
        runCatching { gatt?.disconnect() }
        runCatching { gatt?.close() }
        notifications.close()
        closed.complete(Unit)
    }

    private fun characteristic(uuid: UUID): BluetoothGattCharacteristic =
        gatt?.getService(BleGateway.SERVICE)?.getCharacteristic(uuid) ?: error("lipsește caracteristica $uuid")

    private companion object {
        const val OP_TIMEOUT_MS = 5_000L
    }
}
