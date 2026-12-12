package app.sentra.mobile

import android.annotation.SuppressLint
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.os.PowerManager
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.SystemBarStyle
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.ui.Modifier
import app.sentra.mobile.ui.components.filmGrain
import app.sentra.mobile.ui.theme.Sentra
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.NavType
import androidx.navigation.compose.rememberNavController
import androidx.navigation.navArgument
import kotlinx.coroutines.launch
import app.sentra.mobile.data.model.ConversationRef
import app.sentra.mobile.ui.chat.ChatScreen
import app.sentra.mobile.ui.chat.ChatViewModel
import app.sentra.mobile.ui.conversations.ConversationsScreen
import app.sentra.mobile.ui.conversations.ConversationsViewModel
import app.sentra.mobile.ui.AlertNotifier
import app.sentra.mobile.ui.incidents.IncidentsScreen
import app.sentra.mobile.ui.incidents.IncidentsViewModel
import app.sentra.mobile.ui.map.MapScreen
import app.sentra.mobile.ui.reports.ReportsScreen
import app.sentra.mobile.ui.reports.ReportsViewModel
import app.sentra.mobile.ui.settings.SettingsScreen
import app.sentra.mobile.ui.settings.SettingsViewModel
import app.sentra.mobile.ui.theme.SentraTheme
import app.sentra.mobile.ui.web.WebScreen

class MainActivity : ComponentActivity() {
    /** Deschis din notificarea de incident: lista de incidente. */
    private val openRequest = mutableStateOf<String?>(null)

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        openRequest.value = intent.getStringExtra(AlertNotifier.EXTRA_OPEN)
    }

    override fun onResume() {
        super.onResume()
        GatewayService.start(this) // repornit la fiecare revenire: după ce se acordă permisiunile Bluetooth, pornește
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        openRequest.value = intent?.getStringExtra(AlertNotifier.EXTRA_OPEN)
        askBatteryExemptionOnce()
        super.onCreate(savedInstanceState)
        // Lumea e doar de noapte: bare de sistem transparente cu iconițe albe.
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.dark(android.graphics.Color.TRANSPARENT),
            navigationBarStyle = SystemBarStyle.dark(android.graphics.Color.TRANSPARENT),
        )
        val app = application as SentraApp
        val repository = app.chatRepository

        setContent {
            SentraTheme {
              Box(Modifier.fillMaxSize().background(Sentra.Night).filmGrain()) {
                val nav = rememberNavController()
                val linkHealth by app.downlink.health.collectAsStateWithLifecycle()
                val linkText by app.downlink.status.collectAsStateWithLifecycle()
                val incidents by app.incidentRepository.observe().collectAsStateWithLifecycle(emptyList())
                val openCount = incidents.count { it.stillAssigned && it.status.isOpen }
                val request by openRequest
                LaunchedEffect(request) {
                    if (request == "incidents") { nav.popBackStack("web", inclusive = false); openRequest.value = null }
                }
                NavHost(navController = nav, startDestination = "web") {
                    // Interfața principală: aceeași ca site-ul (harta 3D, chat ca Discord, incidente), peste logica nativă.
                    composable("web") {
                        WebScreen(app, app.webUi, onSettings = { nav.navigate("settings") })
                    }
                    composable("conversations") {
                        ConversationsScreen(
                            viewModel = viewModel { ConversationsViewModel(repository) },
                            myName = repository.me.displayName,
                            onSettings = { nav.navigate("settings") },
                            onReport = { nav.navigate("reports") },
                            openIncidents = openCount,
                            onIncidents = { nav.navigate("incidents") },
                            onMap = { nav.navigate("map") },
                            linkHealth = linkHealth,
                            linkText = linkText,
                            onSos = { description ->
                                // În scope-ul aplicației: SOS-ul se salvează și se trimite chiar dacă ecranul se schimbă.
                                app.appScope.launch { app.reportRepository.sos(description) }
                                nav.navigate("reports")
                            },
                            onOpen = { ref ->
                                when (ref) {
                                    is ConversationRef.ChannelRef -> nav.navigate("chat/channel/${ref.channelId}")
                                    is ConversationRef.Direct -> nav.navigate("chat/dm/${ref.peerId}")
                                }
                            },
                        )
                    }
                    composable("incidents") {
                        IncidentsScreen(
                            viewModel = viewModel { IncidentsViewModel(app.incidentRepository, app.downlink.status) },
                            onBack = { nav.popBackStack() },
                            onMap = { id -> nav.navigate(if (id == null) "map" else "map?focus=$id") },
                            linkHealth = linkHealth,
                        )
                    }
                    composable(
                        "map?focus={focus}",
                        arguments = listOf(navArgument("focus") { type = NavType.StringType; nullable = true; defaultValue = null }),
                    ) { entry ->
                        MapScreen(
                            viewModel = viewModel { IncidentsViewModel(app.incidentRepository, app.downlink.status) },
                            focusIncidentId = entry.arguments?.getString("focus"),
                            onBack = { nav.popBackStack() },
                            onOpenIncidents = { nav.navigate("incidents") },
                        )
                    }
                    composable("reports") {
                        ReportsScreen(
                            viewModel = viewModel { ReportsViewModel(app.reportRepository) },
                            onBack = { nav.popBackStack() },
                        )
                    }
                    composable("settings") {
                        SettingsScreen(
                            viewModel = viewModel { SettingsViewModel(app.gatewaySettings, app.hubTransport, app.gatewayStatus, repository.me.id, app.hubKeys, app.downlink.status) },
                            onBack = { nav.popBackStack() },
                        )
                    }
                    composable("chat/{kind}/{id}") { entry ->
                        val kind = entry.arguments?.getString("kind").orEmpty()
                        val id = entry.arguments?.getString("id").orEmpty()
                        val ref = if (kind == "dm") ConversationRef.Direct(id) else ConversationRef.ChannelRef(id)
                        ChatScreen(
                            viewModel = viewModel(key = ref.key) { ChatViewModel(repository, ref) },
                            onBack = { nav.popBackStack() },
                        )
                    }
                }
              }
            }
        }
    }

    /** Fără excepția de la optimizarea bateriei, Samsung oprește conexiunea BLE când telefonul nu se încarcă. */
    @SuppressLint("BatteryLife")
    private fun askBatteryExemptionOnce() {
        val prefs = getSharedPreferences("battery", MODE_PRIVATE)
        if (prefs.getBoolean("asked", false)) return
        if (getSystemService(PowerManager::class.java).isIgnoringBatteryOptimizations(packageName)) return
        prefs.edit().putBoolean("asked", true).apply()
        runCatching {
            startActivity(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:$packageName")))
        }
    }
}
