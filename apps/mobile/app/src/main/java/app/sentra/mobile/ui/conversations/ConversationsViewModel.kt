package app.sentra.mobile.ui.conversations

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import app.sentra.mobile.data.ChatRepository
import app.sentra.mobile.data.model.ChatMessage
import app.sentra.mobile.data.model.ConversationRef
import app.sentra.mobile.data.model.DemoData
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.stateIn

data class ConversationRow(
    val ref: ConversationRef,
    val title: String,
    val lastMessage: ChatMessage?,
)

data class ConversationsState(
    val channels: List<ConversationRow> = emptyList(),
    val directs: List<ConversationRow> = emptyList(),
)

class ConversationsViewModel(repository: ChatRepository) : ViewModel() {
    private val me = repository.me

    val state: StateFlow<ConversationsState> = repository.observeAll()
        .map { messages ->
            val channels = DemoData.channels.filter { it.isVisibleTo(me) }.map { channel ->
                ConversationRow(
                    ref = ConversationRef.ChannelRef(channel.id),
                    title = "# ${channel.name}",
                    lastMessage = messages.lastOrNull { it.channelId == channel.id },
                )
            }
            val directs = DemoData.contactsFor(me).map { peer ->
                ConversationRow(
                    ref = ConversationRef.Direct(peer.id),
                    title = peer.displayName,
                    lastMessage = messages.lastOrNull {
                        it.channelId == null &&
                            ((it.senderId == me.id && it.recipientId == peer.id) ||
                                (it.senderId == peer.id && it.recipientId == me.id))
                    },
                )
            }
            ConversationsState(channels, directs)
        }
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), ConversationsState())
}
