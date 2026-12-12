package app.sentra.mobile

import android.app.Application
import android.provider.Settings
import app.sentra.mobile.data.ChatRepository
import app.sentra.mobile.data.ReportRepository
import app.sentra.mobile.data.db.SentraDatabase
import app.sentra.mobile.data.gateway.BleGatewayTransport
import app.sentra.mobile.data.gateway.GatewaySettings
import app.sentra.mobile.data.gateway.GatewayStatus
import app.sentra.mobile.data.gateway.HttpGatewayTransport
import app.sentra.mobile.data.gateway.SwitchingTransport
import app.sentra.mobile.data.gateway.TransportMode
import app.sentra.mobile.data.model.DemoData
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

class SentraApp : Application() {
    val appScope = CoroutineScope(SupervisorJob() + Dispatchers.Default)

    lateinit var chatRepository: ChatRepository
        private set
    lateinit var reportRepository: ReportRepository
        private set
    lateinit var gatewaySettings: GatewaySettings
        private set
    lateinit var hubTransport: HttpGatewayTransport
        private set
    val gatewayStatus = GatewayStatus()

    override fun onCreate() {
        super.onCreate()
        gatewaySettings = GatewaySettings(this)
        val androidId = Settings.Secure.getString(contentResolver, Settings.Secure.ANDROID_ID).orEmpty().take(8)
        hubTransport = HttpGatewayTransport(gatewaySettings, gatewayId = "android-$androidId", status = gatewayStatus)
        val ble = BleGatewayTransport(this, gatewaySettings, gatewayStatus)
        val transport = SwitchingTransport(
            gatewaySettings,
            ble = ble,
            wifi = hubTransport,
        )
        // Identitatea se alege în Setări și se aplică la repornirea aplicației.
        val me = DemoData.identity(gatewaySettings.load().staffId)
        val db = SentraDatabase.create(this)
        chatRepository = ChatRepository(db.messageDao(), transport, me)
        reportRepository = ReportRepository(db.reportDao(), transport, me)

        appScope.launch {
            chatRepository.seedIfEmpty()
            runCatching { chatRepository.applyRetention() }
        }
        // Store-and-forward: verifică des coada, dar fiecare mesaj e reîncercat doar când îi vine rândul (backoff).
        // Prima verificare e imediată, ca mesajele rămase după un restart să plece fără să aștepte.
        appScope.launch {
            while (true) {
                if (gatewaySettings.load().isComplete) {
                    runCatching { reportRepository.flushOutbox() } // SOS și rapoarte înaintea chatului
                    runCatching { chatRepository.flushOutbox() }
                }
                delay(OUTBOX_TICK_MS)
            }
        }
        // Downlink: conexiune ținută deschisă cu gateway-ul; mesajele hub-ului (consolă, alte telefoane) sosesc pe loc.
        appScope.launch {
            val prefs = getSharedPreferences("downlink", MODE_PRIVATE)
            while (true) {
                if (gatewaySettings.load().mode == TransportMode.BLE) {
                    ble.listen(
                        after = prefs.getLong("after", 0),
                        onEnvelope = { runCatching { chatRepository.receiveEnvelope(it) } },
                        onCursor = { prefs.edit().putLong("after", it).apply() },
                    )
                }
                delay(RECONNECT_MS)
            }
        }
    }

    private companion object {
        const val OUTBOX_TICK_MS = 5_000L
        const val RECONNECT_MS = 2_000L
    }
}
