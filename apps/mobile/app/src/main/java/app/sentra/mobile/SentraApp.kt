package app.sentra.mobile

import android.app.Application
import android.provider.Settings
import app.sentra.mobile.data.ChatRepository
import app.sentra.mobile.data.IncidentRepository
import app.sentra.mobile.data.ReportRepository
import app.sentra.mobile.data.downlink.DownlinkProcessor
import app.sentra.mobile.data.downlink.DownlinkResult
import app.sentra.mobile.data.downlink.DownlinkRunner
import app.sentra.mobile.data.downlink.HubKeyStore
import app.sentra.mobile.data.downlink.PrefsCursor
import app.sentra.mobile.ui.AlertNotifier
import app.sentra.mobile.ui.web.WebUiState
import app.sentra.mobile.data.db.SentraDatabase
import app.sentra.mobile.data.gateway.BleGatewayTransport
import app.sentra.mobile.data.gateway.GatewaySettings
import app.sentra.mobile.data.gateway.GatewayStatus
import app.sentra.mobile.data.gateway.HttpGatewayTransport
import app.sentra.mobile.data.gateway.SwitchingTransport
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
    lateinit var incidentRepository: IncidentRepository
        private set
    lateinit var hubKeys: HubKeyStore
        private set
    lateinit var downlink: DownlinkRunner
        private set
    lateinit var gatewaySettings: GatewaySettings
        private set
    lateinit var hubTransport: HttpGatewayTransport
        private set
    val gatewayStatus = GatewayStatus()
    /** Starea pentru interfața web (WebView), ținută la nivel de aplicație ca să supraviețuiască rotirii ecranului. */
    val webUi by lazy {
        WebUiState(appScope, chatRepository, incidentRepository, reportRepository, downlink, chatRepository.me)
    }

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
        incidentRepository = IncidentRepository(db.incidentDao(), transport, me)

        // Downlink hub → (gateway) → telefon: asignări, schimbări de incident, mesaje. Verificate cu cheia hub-ului.
        hubKeys = HubKeyStore(this)
        val cursor = PrefsCursor(this)
        val notifier = AlertNotifier(this)
        val processor = DownlinkProcessor(me, { hubKeys.key.value }, incidentRepository, chatRepository, cursor)
        downlink = DownlinkRunner(this, gatewaySettings, hubKeys, processor, cursor, ble) { result ->
            if (result is DownlinkResult.NewAssignment) notifier.incidentAssigned(result.incidentId, result.description)
        }
        downlink.start(appScope)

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
                    runCatching { incidentRepository.flushOutbox() } // decizii pe incidente asignate
                    runCatching { chatRepository.flushOutbox() }
                }
                delay(OUTBOX_TICK_MS)
            }
        }
    }

    private companion object {
        const val OUTBOX_TICK_MS = 5_000L
    }
}
