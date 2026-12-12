package app.sentra.mobile.ui.conversations

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.ListItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.sentra.mobile.data.model.ConversationRef
import app.sentra.mobile.data.model.Priority
import app.sentra.mobile.ui.label
import app.sentra.mobile.ui.shortLocal
import app.sentra.mobile.ui.theme.color
import java.time.Instant

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ConversationsScreen(
    viewModel: ConversationsViewModel,
    myName: String,
    onOpen: (ConversationRef) -> Unit,
    onSettings: () -> Unit,
) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    val now = Instant.now()

    Scaffold(
        topBar = {
            TopAppBar(
                title = {
                    Text("SENTRA · Chat")
                },
                actions = {
                    Text(myName, style = MaterialTheme.typography.labelMedium)
                    IconButton(onClick = onSettings) {
                        Icon(Icons.Filled.Settings, contentDescription = "Setări hub")
                    }
                },
            )
        },
    ) { padding ->
        LazyColumn(Modifier.padding(padding)) {
            item { SectionHeader("Canale") }
            items(state.channels, key = { it.ref.key }) { row -> ConversationItem(row, now) { onOpen(row.ref) } }
            item { SectionHeader("Mesaje directe") }
            items(state.directs, key = { it.ref.key }) { row -> ConversationItem(row, now) { onOpen(row.ref) } }
        }
    }
}

@Composable
private fun SectionHeader(text: String) {
    Text(
        text,
        style = MaterialTheme.typography.titleSmall,
        color = MaterialTheme.colorScheme.primary,
        modifier = Modifier.padding(start = 16.dp, top = 16.dp, bottom = 4.dp),
    )
}

@Composable
private fun ConversationItem(row: ConversationRow, now: Instant, onClick: () -> Unit) {
    val last = row.lastMessage
    val highlight = last != null && last.priority.rank <= Priority.URGENT.rank
    ListItem(
        modifier = Modifier.clickable(onClick = onClick),
        headlineContent = { Text(row.title, fontWeight = if (highlight) FontWeight.Bold else FontWeight.Normal) },
        supportingContent = {
            Text(
                last?.body ?: "Niciun mesaj",
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                color = if (last != null && highlight) last.priority.color() else MaterialTheme.colorScheme.onSurfaceVariant,
            )
        },
        trailingContent = if (last == null) null else {
            {
                Text(
                    "${last.effectiveState(now).label()} · ${last.createdAt.shortLocal(now)}",
                    style = MaterialTheme.typography.labelSmall,
                )
            }
        },
    )
    HorizontalDivider()
}
