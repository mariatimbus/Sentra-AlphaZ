package app.sentra.mobile.ui.chat

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import app.sentra.mobile.data.ChatRepository
import app.sentra.mobile.data.model.ChatMessage
import app.sentra.mobile.data.model.ConversationRef
import app.sentra.mobile.data.model.DemoData
import app.sentra.mobile.data.model.MAX_BODY_LENGTH
import app.sentra.mobile.data.model.Priority
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class ComposerState(
    val text: String = "",
    val priority: Priority = Priority.NORMAL,
    val error: String? = null,
) {
    val canSend get() = text.isNotBlank() && text.trim().length <= MAX_BODY_LENGTH
}

class ChatViewModel(
    private val repository: ChatRepository,
    val conversation: ConversationRef,
) : ViewModel() {
    val myId = repository.me.id

    val title: String = when (conversation) {
        is ConversationRef.ChannelRef -> "# " + (DemoData.channelById[conversation.channelId]?.name ?: "Canal")
        is ConversationRef.Direct -> DemoData.staffById[conversation.peerId]?.displayName ?: "Mesaj direct"
    }

    val messages: StateFlow<List<ChatMessage>> = repository.observe(conversation)
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), emptyList())

    private val _composer = MutableStateFlow(ComposerState())
    val composer: StateFlow<ComposerState> = _composer.asStateFlow()

    fun onTextChange(text: String) = _composer.update {
        it.copy(text = text.take(MAX_BODY_LENGTH), error = null)
    }

    fun onPriorityChange(priority: Priority) = _composer.update { it.copy(priority = priority) }

    fun send() {
        val current = _composer.value
        if (!current.canSend) return
        // Golim imediat câmpul; mesajul e deja persistat ca `queued` înainte de trimitere.
        _composer.value = ComposerState()
        viewModelScope.launch {
            runCatching { repository.send(conversation, current.text, current.priority) }
                .onFailure { e -> _composer.update { it.copy(text = current.text, priority = current.priority, error = e.message) } }
        }
    }

    fun senderName(senderId: String): String =
        if (senderId == myId) "Tu" else DemoData.staffById[senderId]?.displayName ?: "Necunoscut"
}
