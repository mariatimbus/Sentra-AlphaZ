package app.sentra.mobile.data.gateway

import android.Manifest
import android.bluetooth.BluetoothManager
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import app.sentra.mobile.data.transport.HubResults
import app.sentra.mobile.data.transport.MessageTransport
import app.sentra.mobile.data.transport.SendOutcome
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withTimeoutOrNull
import org.json.JSONObject
import kotlin.random.Random

/**
 * Telefon → gateway BLE (Raspberry Pi) → hub. Protocol: shared/protocols/ble-gateway.md.
 * O conexiune scurtă per envelope: simplu și rezistent la deconectări. Downlink-ul are legătura lui ([BleDownlinkClient]).
 */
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
        val device = try {
            withTimeoutOrNull(SCAN_TIMEOUT_MS) { scanForGateway(adapter.bluetoothLeScanner) }
        } catch (e: IllegalStateException) {
            return fail(e.message ?: "scanare eșuată")
        } ?: return fail("niciun gateway SENTRA în apropiere")

        val gatt = GattClient(context, device)
        try {
            gatt.open()
            val mtu = gatt.requestMtu(517)
            gatt.subscribe(BleGateway.RESULT)
            transferId = (transferId + 1) and 0xFFFF
            for (frame in BleGateway.split(signed.toJson().toByteArray(Charsets.UTF_8), transferId, mtu)) {
                gatt.write(BleGateway.INBOX, frame)
            }
            val reply = withTimeoutOrNull(RESULT_TIMEOUT_MS) { awaitResult(gatt, envelope.messageId) }
                ?: return fail("gateway-ul nu a răspuns; se reîncearcă")
            val outcome = HubResults.outcome(reply.result, reply.reason, viaGateway = true)
            status.report("${gatt.name}: ${reply.result}${reply.reason?.let { " ($it)" } ?: ""}", ok = outcome is SendOutcome.Relayed)
            return outcome
        } catch (e: Exception) {
            return fail("eroare BLE: ${e.message ?: e::class.simpleName}")
        } finally {
            gatt.close()
        }
    }

    private fun fail(text: String): SendOutcome {
        status.report(text, ok = false)
        return SendOutcome.Retry(text)
    }

    private data class Reply(val messageId: String?, val result: String, val reason: String?)

    /** Așteaptă rezultatul pentru acest mesaj pe `result`; ignoră notificările pentru alte telefoane. */
    private suspend fun awaitResult(gatt: GattClient, messageId: String): Reply {
        for ((uuid, value) in gatt.notifications) {
            if (uuid != BleGateway.RESULT) continue
            val json = JSONObject(value.toString(Charsets.UTF_8))
            val id = if (json.isNull("message_id")) null else json.getString("message_id")
            val reply = Reply(id, json.getString("result"), if (json.isNull("reason")) null else json.getString("reason"))
            if (id.equals(messageId, ignoreCase = true) || (id == null && reply.result == "rejected")) return reply
        }
        error("conexiune închisă înainte de rezultat")
    }

    companion object {
        private const val SCAN_TIMEOUT_MS = 8_000L
        private const val RESULT_TIMEOUT_MS = 10_000L

        /** Permisiunile cerute la rulare: Android 12+ are permisiuni BLE dedicate, înainte era nevoie de locație. */
        val requiredPermissions: Array<String> =
            if (Build.VERSION.SDK_INT >= 31) arrayOf(Manifest.permission.BLUETOOTH_SCAN, Manifest.permission.BLUETOOTH_CONNECT)
            else arrayOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION)

        /** Cerute împreună cu Bluetooth-ul: alerta de incident pe Android 13+. */
        val requestedPermissions: Array<String> =
            if (Build.VERSION.SDK_INT >= 33) requiredPermissions + Manifest.permission.POST_NOTIFICATIONS else requiredPermissions

        fun hasPermissions(context: Context) = requiredPermissions.all {
            context.checkSelfPermission(it) == PackageManager.PERMISSION_GRANTED
        }
    }
}
