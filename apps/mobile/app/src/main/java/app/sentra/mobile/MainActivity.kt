package app.sentra.mobile

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import app.sentra.mobile.data.model.ConversationRef
import app.sentra.mobile.ui.chat.ChatScreen
import app.sentra.mobile.ui.chat.ChatViewModel
import app.sentra.mobile.ui.conversations.ConversationsScreen
import app.sentra.mobile.ui.conversations.ConversationsViewModel
import app.sentra.mobile.ui.theme.SentraTheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val repository = (application as SentraApp).chatRepository

        setContent {
            SentraTheme {
                val nav = rememberNavController()
                NavHost(navController = nav, startDestination = "conversations") {
                    composable("conversations") {
                        ConversationsScreen(
                            viewModel = viewModel { ConversationsViewModel(repository) },
                            myName = repository.me.displayName,
                            onOpen = { ref ->
                                when (ref) {
                                    is ConversationRef.ChannelRef -> nav.navigate("chat/channel/${ref.channelId}")
                                    is ConversationRef.Direct -> nav.navigate("chat/dm/${ref.peerId}")
                                }
                            },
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
