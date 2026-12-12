package app.sentra.mobile

import android.os.Bundle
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
    override fun onCreate(savedInstanceState: Bundle?) {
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
}
