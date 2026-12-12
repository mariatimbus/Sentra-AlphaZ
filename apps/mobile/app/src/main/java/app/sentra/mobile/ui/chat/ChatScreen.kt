package app.sentra.mobile.ui.chat

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.Send
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.IconButtonDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.sentra.mobile.data.model.ChatMessage
import app.sentra.mobile.data.model.Priority
import app.sentra.mobile.ui.components.MonoText
import app.sentra.mobile.ui.components.RoundIconButton
import app.sentra.mobile.ui.components.SentraChip
import app.sentra.mobile.ui.components.SentraTextField
import app.sentra.mobile.ui.components.SentraTopBar
import app.sentra.mobile.ui.components.SeverityPill
import app.sentra.mobile.ui.components.SimBadge
import app.sentra.mobile.ui.label
import app.sentra.mobile.ui.shortLocal
import app.sentra.mobile.ui.statusLabel
import app.sentra.mobile.ui.theme.Sentra
import app.sentra.mobile.ui.theme.SentraType
import app.sentra.mobile.ui.theme.color
import java.time.Instant

@Composable
fun ChatScreen(viewModel: ChatViewModel, onBack: () -> Unit) {
    val messages by viewModel.messages.collectAsStateWithLifecycle()
    val composer by viewModel.composer.collectAsStateWithLifecycle()
    val listState = rememberLazyListState()
    val now = Instant.now()

    LaunchedEffect(messages.size) {
        if (messages.isNotEmpty()) listState.animateScrollToItem(messages.lastIndex)
    }

    Column(Modifier.fillMaxSize().background(Sentra.Night).imePadding()) {
        SentraTopBar(
            title = viewModel.title,
            navigation = { RoundIconButton(Icons.AutoMirrored.Filled.ArrowBack, "Înapoi", onBack) },
        )
        LazyColumn(
            state = listState,
            modifier = Modifier.weight(1f).fillMaxWidth(),
            verticalArrangement = Arrangement.spacedBy(10.dp),
            contentPadding = PaddingValues(14.dp),
        ) {
            if (messages.isEmpty()) {
                item { Text("Niciun mesaj încă. Scrie primul.", style = SentraType.Body, color = Sentra.Label3) }
            }
            items(messages, key = { it.id }) { message ->
                MessageBubble(
                    message = message,
                    mine = message.senderId == viewModel.myId,
                    senderName = viewModel.senderName(message.senderId),
                    now = now,
                )
            }
        }
        Composer(
            state = composer,
            onTextChange = viewModel::onTextChange,
            onPriorityChange = viewModel::onPriorityChange,
            onSend = viewModel::send,
        )
    }
}

/** Bule plate (Flat Shell Rule): ale mele pe surface-3, ale altora pe surface-2; urgent/critic = contur în culoarea priorității. */
@Composable
private fun MessageBubble(message: ChatMessage, mine: Boolean, senderName: String, now: Instant) {
    val prominent = message.priority.rank <= Priority.URGENT.rank
    val shape = RoundedCornerShape(12.dp)
    Box(Modifier.fillMaxWidth(), contentAlignment = if (mine) Alignment.CenterEnd else Alignment.CenterStart) {
        Column(
            Modifier
                .widthIn(max = 310.dp)
                .background(if (mine) Sentra.Surface3 else Sentra.Surface2, shape)
                .border(1.dp, if (prominent) message.priority.color() else Sentra.Edge, shape)
                .padding(horizontal = 12.dp, vertical = 10.dp),
            verticalArrangement = Arrangement.spacedBy(5.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(senderName.uppercase(), style = SentraType.Title.copy(fontSize = SentraType.Label.fontSize), color = if (mine) Sentra.Green else Sentra.Label)
                if (message.priority != Priority.NORMAL) SeverityPill(message.priority)
                if (message.body.startsWith("SIMULARE")) SimBadge()
            }
            Text(message.body.removePrefix("SIMULARE: "), style = SentraType.Body, color = Sentra.Label)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                MonoText(message.createdAt.shortLocal(now))
                if (mine) {
                    Text(
                        message.statusLabel(now),
                        style = SentraType.Label.copy(fontSize = SentraType.Mono.fontSize),
                        color = message.effectiveState(now).color(message.hubPersisted),
                    )
                }
            }
        }
    }
}

@Composable
private fun Composer(
    state: ComposerState,
    onTextChange: (String) -> Unit,
    onPriorityChange: (Priority) -> Unit,
    onSend: () -> Unit,
) {
    Column(
        Modifier
            .fillMaxWidth()
            .background(Sentra.Surface)
            .windowInsetsPadding(WindowInsets.navigationBars)
            .padding(horizontal = 12.dp, vertical = 10.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.horizontalScroll(rememberScrollState())) {
            Priority.entries.forEach { p ->
                SentraChip(p.label(), selected = state.priority == p, onClick = { onPriorityChange(p) }, dot = p.color())
            }
        }
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            SentraTextField(
                value = state.text,
                onValueChange = onTextChange,
                modifier = Modifier.weight(1f),
                placeholder = "Scrie un mesaj…",
                isError = state.error != null,
                supporting = state.error,
                maxLines = 4,
            )
            IconButton(
                onClick = onSend,
                enabled = state.canSend,
                modifier = Modifier.size(48.dp),
                colors = IconButtonDefaults.iconButtonColors(
                    containerColor = Sentra.Green, contentColor = Sentra.Night,
                    disabledContainerColor = Sentra.Surface3, disabledContentColor = Sentra.Label3,
                ),
            ) { Icon(Icons.AutoMirrored.Filled.Send, contentDescription = "Trimite", modifier = Modifier.size(20.dp)) }
        }
    }
}
