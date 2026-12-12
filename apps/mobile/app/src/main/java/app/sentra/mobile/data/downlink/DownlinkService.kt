package app.sentra.mobile.data.downlink

import android.bluetooth.BluetoothManager
import android.content.Context
import app.sentra.mobile.data.gateway.BleGateway
import app.sentra.mobile.data.gateway.BleGatewayTransport
import app.sentra.mobile.data.gateway.GattClient
import app.sentra.mobile.data.gateway.GatewaySettings
import app.sentra.mobile.data.gateway.HubKey
import app.sentra.mobile.data.gateway.Reassembler
import app.sentra.mobile.data.gateway.TransportMode
import app.sentra.mobile.data.gateway.scanForGateway
import app.sentra.mobile.data.model.DemoData
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URI
import java.time.Instant

/** Cheia publică a hub-ului, păstrată pe telefon. Sursa contează: din LAN e de încredere, din gateway e „trust on first use”. */
class HubKeyStore(context: Context) {
    private val prefs = context.getSharedPreferences("hub_key", Context.MODE_PRIVATE)
    private val _key = MutableStateFlow(load())
    val key: StateFlow<HubKey?> = _key.asStateFlow()
    val source: String? get() = prefs.getString("source", null)

    fun save(pem: String, source: String) {
        val parsed = HubKey.parse(pem) // aruncă dacă nu e o cheie validă
        prefs.edit().putString("pem", parsed.pem).putString("source", source).apply()
        _key.value = parsed
    }

    fun clear() {
        prefs.edit().clear().apply()
        _key.value = null
    }

    private fun load(): HubKey? = prefs.getString("pem", null)?.let { runCatching { HubKey.parse(it) }.getOrNull() }
}

/** Ultimul seq din outbox-ul hub-ului prelucrat pe acest telefon (același spațiu de seq pe BLE și pe Wi-Fi). */
class PrefsCursor(context: Context) : DownlinkProcessor.Cursor {
    private val prefs = context.getSharedPreferences("downlink", Context.MODE_PRIVATE)
    override fun get() = prefs.getLong("after", 0)
    override fun set(seq: Long) = prefs.edit().putLong("after", seq).apply()
}

/** Sănătatea legăturii cu hub-ul, pentru banda de stare (ca ticker-ul de pe web: verde / auriu / roșu / necunoscut). */
enum class LinkHealth { LIVE, SEARCHING, LOST, UNCONFIGURED }

/**
 * Ține deschis drumul hub → telefon cât rulează aplicația: prin gateway BLE (implicit) sau direct la hub prin Wi-Fi (test).
 * Orice întrerupere duce la o reconectare, care cere de la gateway/hub tot ce a venit după ultimul seq.
 */
class DownlinkRunner(
    private val context: Context,
    private val settings: GatewaySettings,
    private val hubKeys: HubKeyStore,
    private val processor: DownlinkProcessor,
    private val cursor: DownlinkProcessor.Cursor,
    private val onResult: (DownlinkResult) -> Unit,
) {
    private val _status = MutableStateFlow("Downlink: oprit")
    val status: StateFlow<String> = _status.asStateFlow()
    private val _health = MutableStateFlow(LinkHealth.UNCONFIGURED)
    val health: StateFlow<LinkHealth> = _health.asStateFlow()

    private fun report(text: String, health: LinkHealth) {
        _status.value = text
        _health.value = health
    }

    fun start(scope: CoroutineScope) = scope.launch(Dispatchers.IO) {
        while (isActive) {
            val config = settings.load()
            if (!config.isComplete) {
                report("Downlink: aplicația nu e configurată", LinkHealth.UNCONFIGURED)
                delay(RETRY_MS)
                continue
            }
            val outcome = runCatching {
                if (config.mode == TransportMode.BLE) bleSession() else wifiRound(config.hubUrl)
            }.getOrElse { "Downlink: ${it.message ?: it::class.simpleName}" }
            if (outcome != null) {
                report(outcome, LinkHealth.LOST)
                delay(RETRY_MS)
            }
        }
    }

    /** O sesiune BLE: rulează până se pierde legătura. Întoarce motivul opririi. */
    private suspend fun bleSession(): String {
        if (!BleGatewayTransport.hasPermissions(context)) return "Downlink: lipsesc permisiunile Bluetooth"
        val adapter = context.getSystemService(BluetoothManager::class.java)?.adapter
        if (adapter == null || !adapter.isEnabled) return "Downlink: Bluetooth este oprit"
        report("Downlink: caut gateway-ul…", LinkHealth.SEARCHING)
        val device = withTimeoutOrNull(SCAN_MS) { scanForGateway(adapter.bluetoothLeScanner) }
            ?: return "Downlink: niciun gateway în apropiere"
        val gatt = GattClient(context, device)
        try {
            gatt.open()
            if (!gatt.has(BleGateway.DOWNLINK)) return "Downlink: gateway-ul ${gatt.name} nu are downlink (versiune veche)"
            gatt.requestMtu(517)
            if (hubKeys.key.value == null) {
                // trust on first use: cheia vine de la gateway; amprenta e afișată în Setări pentru verificare
                hubKeys.save(gatt.read(BleGateway.HUB_KEY).toString(Charsets.UTF_8), source = "gateway ${gatt.name}")
            }
            gatt.subscribe(BleGateway.DOWNLINK)
            gatt.write(BleGateway.SYNC, JSONObject().put("after", cursor.get()).toString().toByteArray())
            report("Downlink: conectat la ${gatt.name} · seq ${cursor.get()}", LinkHealth.LIVE)
            val reassembler = Reassembler()
            for ((uuid, value) in gatt.notifications) {
                if (uuid != BleGateway.DOWNLINK) continue
                val whole = reassembler.add(value) ?: continue
                onResult(processor.process(JSONObject(whole.toString(Charsets.UTF_8))))
                report("Downlink: conectat la ${gatt.name} · seq ${cursor.get()}", LinkHealth.LIVE)
            }
            return "Downlink: legătura cu ${gatt.name} s-a închis, reconectez"
        } finally {
            gatt.close()
        }
    }

    /** Un long-poll direct la hub (modul Wi-Fi), cu aceeași semnătură de cerere ca un gateway. Null = continuă imediat. */
    private suspend fun wifiRound(hubUrl: String): String? = withContext(Dispatchers.IO) {
        val config = settings.load()
        val signer = settings.signer() ?: return@withContext "Downlink: lipsește cheia"
        if (hubKeys.key.value == null) {
            val pem = JSONObject(get("$hubUrl/api/gateway/hub-key", emptyMap(), 10_000)).getString("public_key_pem")
            hubKeys.save(pem, source = "hub $hubUrl")
        }
        val after = cursor.get()
        val ts = Instant.now().epochSecond
        val sig = signer.sign("GET\n/api/gateway/outbox\n${DemoData.EVENT_ID}\n$after\n$ts")
        val body = JSONObject(
            get(
                "$hubUrl/api/gateway/outbox?event_id=${DemoData.EVENT_ID}&after=$after&wait=25",
                mapOf("X-Gateway-Key-Id" to config.keyId, "X-Gateway-Timestamp" to ts.toString(), "X-Gateway-Signature" to sig),
                40_000,
            ),
        )
        if (body.optLong("latest_seq", after) < after) {
            cursor.set(0) // baza hub-ului a fost resetată
            return@withContext null
        }
        val entries = body.getJSONArray("entries")
        for (i in 0 until entries.length()) onResult(processor.process(entries.getJSONObject(i)))
        report("Downlink: Wi-Fi la hub · seq ${cursor.get()}", LinkHealth.LIVE)
        null
    }

    private fun get(url: String, headers: Map<String, String>, timeoutMs: Int): String {
        val c = URI(url).toURL().openConnection() as HttpURLConnection
        c.connectTimeout = 5_000
        c.readTimeout = timeoutMs
        headers.forEach { (k, v) -> c.setRequestProperty(k, v) }
        try {
            val code = c.responseCode
            val text = (if (code < 400) c.inputStream else c.errorStream)?.bufferedReader()?.use { it.readText() }.orEmpty()
            check(code in 200..299) { "hub HTTP $code ${text.take(120)}" }
            return text
        } finally {
            c.disconnect()
        }
    }

    private companion object {
        const val RETRY_MS = 5_000L
        const val SCAN_MS = 10_000L
    }
}
