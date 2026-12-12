package app.sentra.mobile

import android.annotation.SuppressLint
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.os.PowerManager
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import kotlinx.coroutines.launch
import app.sentra.mobile.data.model.ConversationRef
import app.sentra.mobile.ui.chat.ChatScreen
import app.sentra.mobile.ui.chat.ChatViewModel
import app.sentra.mobile.ui.conversations.ConversationsScreen
import app.sentra.mobile.ui.conversations.ConversationsViewModel
import app.sentra.mobile.ui.reports.ReportsScreen
import app.sentra.mobile.ui.reports.ReportsViewModel
import app.sentra.mobile.ui.settings.SettingsScreen
import app.sentra.mobile.ui.settings.SettingsViewModel
import app.sentra.mobile.ui.theme.SentraTheme

class MainActivity : ComponentActivity() {
    override fun onResume() {
        super.onResume()
        GatewayService.start(this) // repornit la fiecare revenire: după ce se acordă permisiunile Bluetooth, pornește
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        askBatteryExemptionOnce()
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val app = application as SentraApp
        val repository = app.chatRepository

        setContent {
            SentraTheme {
                val nav = rememberNavController()
                NavHost(navController = nav, startDestination = "conversations") {
                    composable("conversations") {
                        ConversationsScreen(
                            viewModel = viewModel { ConversationsViewModel(repository) },
                            myName = repository.me.displayName,
                            onSettings = { nav.navigate("settings") },
                            onReport = { nav.navigate("reports") },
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
                    composable("reports") {
                        ReportsScreen(
                            viewModel = viewModel { ReportsViewModel(app.reportRepository) },
                            onBack = { nav.popBackStack() },
                        )
                    }
                    composable("settings") {
                        SettingsScreen(
                            viewModel = viewModel { SettingsViewModel(app.gatewaySettings, app.hubTransport, app.gatewayStatus, repository.me.id) },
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
