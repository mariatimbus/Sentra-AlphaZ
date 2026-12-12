package app.sentra.mobile.ui.chat

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.Send
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.sentra.mobile.data.model.ChatMessage
import app.sentra.mobile.data.model.DeliveryState
import app.sentra.mobile.data.model.Priority
import app.sentra.mobile.ui.label
import app.sentra.mobile.ui.shortLocal
import app.sentra.mobile.ui.statusLabel
import app.sentra.mobile.ui.theme.color
import java.time.Instant

@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun ChatScreen(viewModel: ChatViewModel, onBack: () -> Unit) {
    val messages by viewModel.messages.collectAsStateWithLifecycle()
    val composer by viewModel.composer.collectAsStateWithLifecycle()
    val listState = rememberLazyListState()
    val now = Instant.now()

    LaunchedEffect(messages.size) {
        if (messages.isNotEmpty()) listState.animateScrollToItem(messages.lastIndex)
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text(viewModel.title) },
                navigationIcon = {
                    IconButton(onClick = onBack) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Înapoi")
                    }
                },
            )
        },
    ) { padding ->
        Column(
            Modifier
                .padding(padding)
                .consumeWindowInsets(padding)
                .fillMaxSize()
                .imePadding(),
        ) {
            LazyColumn(
                state = listState,
                modifier = Modifier.weight(1f).fillMaxWidth(),
                verticalArrangement = Arrangement.spacedBy(8.dp),
                contentPadding = PaddingValues(12.dp),
            ) {
                if (messages.isEmpty()) {
                    item { Text("Niciun mesaj încă.", color = MaterialTheme.colorScheme.onSurfaceVariant) }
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
}

@Composable
private fun MessageBubble(message: ChatMessage, mine: Boolean, senderName: String, now: Instant) {
    val prominent = message.priority.rank <= Priority.URGENT.rank
    val bubbleColor = if (mine) MaterialTheme.colorScheme.primaryContainer else MaterialTheme.colorScheme.surfaceVariant
    val shape = RoundedCornerShape(12.dp)
    Box(Modifier.fillMaxWidth(), contentAlignment = if (mine) Alignment.CenterEnd else Alignment.CenterStart) {
        Column(
            Modifier
                .widthIn(max = 300.dp)
                .background(bubbleColor, shape)
                .then(if (prominent) Modifier.border(2.dp, message.priority.color(), shape) else Modifier)
                .padding(10.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(senderName, style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.Bold)
                if (message.priority != Priority.NORMAL) PriorityTag(message.priority)
            }
            Text(message.body, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.padding(vertical = 4.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(message.createdAt.shortLocal(now), style = MaterialTheme.typography.labelSmall)
                if (mine) DeliveryLabel(message.effectiveState(now), message.statusLabel(now))
            }
        }
    }
}

@Composable
private fun PriorityTag(priority: Priority) {
    Surface(color = priority.color(), shape = RoundedCornerShape(4.dp)) {
        Text(
            priority.label().uppercase(),
            color = Color.White,
            style = MaterialTheme.typography.labelSmall,
            modifier = Modifier.padding(horizontal = 4.dp, vertical = 1.dp),
        )
    }
}

@Composable
private fun DeliveryLabel(state: DeliveryState, text: String) {
    val color = when (state) {
        DeliveryState.EXPIRED, DeliveryState.FAILED -> MaterialTheme.colorScheme.error
        DeliveryState.DELIVERED, DeliveryState.READ -> MaterialTheme.colorScheme.primary
        else -> MaterialTheme.colorScheme.onSurfaceVariant
    }
    Text("· $text", style = MaterialTheme.typography.labelSmall, color = color)
}

@Composable
private fun Composer(
    state: ComposerState,
    onTextChange: (String) -> Unit,
    onPriorityChange: (Priority) -> Unit,
    onSend: () -> Unit,
) {
    Surface(tonalElevation = 3.dp) {
        Column(Modifier.padding(8.dp)) {
            Row(
                horizontalArrangement = Arrangement.spacedBy(6.dp),
                modifier = Modifier.horizontalScroll(rememberScrollState()),
            ) {
                Priority.entries.forEach { p ->
                    FilterChip(
                        selected = state.priority == p,
                        onClick = { onPriorityChange(p) },
                        label = { Text(p.label()) },
                        colors = FilterChipDefaults.filterChipColors(
                            selectedContainerColor = p.color(),
                            selectedLabelColor = Color.White,
                        ),
                    )
                }
            }
            Row(verticalAlignment = Alignment.CenterVertically) {
                OutlinedTextField(
                    value = state.text,
                    onValueChange = onTextChange,
                    modifier = Modifier.weight(1f),
                    placeholder = { Text("Scrie un mesaj…") },
                    isError = state.error != null,
                    supportingText = if (state.error == null) null else { { Text(state.error) } },
                    maxLines = 4,
                )
                IconButton(onClick = onSend, enabled = state.canSend) {
                    Icon(Icons.AutoMirrored.Filled.Send, contentDescription = "Trimite")
                }
            }
        }
    }
}
