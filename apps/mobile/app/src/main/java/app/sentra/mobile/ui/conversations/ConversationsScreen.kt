package app.sentra.mobile.ui.conversations

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Badge
import androidx.compose.material3.BadgedBox
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExtendedFloatingActionButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.SmallFloatingActionButton
import androidx.compose.material3.TextButton
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Assignment
import androidx.compose.material.icons.filled.Map
import androidx.compose.material.icons.filled.Report
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.Warning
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
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.sentra.mobile.data.model.ConversationRef
import app.sentra.mobile.data.model.Priority
import app.sentra.mobile.ui.shortLocal
import app.sentra.mobile.ui.statusLabel
import app.sentra.mobile.ui.theme.color
import java.time.Instant

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ConversationsScreen(
    viewModel: ConversationsViewModel,
    myName: String,
    onOpen: (ConversationRef) -> Unit,
    onSettings: () -> Unit,
    onReport: () -> Unit,
    onSos: (description: String) -> Unit,
    openIncidents: Int,
    onIncidents: () -> Unit,
    onMap: () -> Unit,
) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    val now = Instant.now()
    var sosDialog by remember { mutableStateOf(false) }

    if (sosDialog) {
        SosDialog(
            onConfirm = { description -> sosDialog = false; onSos(description) },
            onDismiss = { sosDialog = false },
        )
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = {
                    Text("SENTRA · Chat")
                },
                actions = {
                    Text(myName, style = MaterialTheme.typography.labelMedium)
                    IconButton(onClick = onMap) { Icon(Icons.Filled.Map, contentDescription = "Hartă") }
                    IconButton(onClick = onIncidents) {
                        BadgedBox(badge = { if (openIncidents > 0) Badge { Text("$openIncidents") } }) {
                            Icon(Icons.Filled.Assignment, contentDescription = "Incidentele mele")
                        }
                    }
                    IconButton(onClick = onSettings) {
                        Icon(Icons.Filled.Settings, contentDescription = "Setări hub")
                    }
                },
            )
        },
        floatingActionButton = {
            Column(horizontalAlignment = Alignment.End, verticalArrangement = Arrangement.spacedBy(12.dp)) {
                SmallFloatingActionButton(onClick = onReport) {
                    Icon(Icons.Filled.Report, contentDescription = "Raportează incident")
                }
                ExtendedFloatingActionButton(
                    onClick = { sosDialog = true },
                    containerColor = Priority.CRITICAL.color(),
                    contentColor = Color.White,
                    icon = { Icon(Icons.Filled.Warning, contentDescription = null) },
                    text = { Text("SOS", fontWeight = FontWeight.Bold) },
                )
            }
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
                    "${last.statusLabel(now)} · ${last.createdAt.shortLocal(now)}",
                    style = MaterialTheme.typography.labelSmall,
                )
            }
        },
    )
    HorizontalDivider()
}

/** Al doilea pas al SOS-ului: confirmare, ca să nu fie trimis din greșeală. Descrierea e opțională. */
@Composable
private fun SosDialog(onConfirm: (String) -> Unit, onDismiss: () -> Unit) {
    var text by remember { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = onDismiss,
        icon = { Icon(Icons.Filled.Warning, contentDescription = null, tint = Priority.CRITICAL.color()) },
        title = { Text("Trimiți SOS?") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Dispeceratul primește o alertă critică cu poziția ta cunoscută. Se salvează pe telefon și pleacă imediat ce există un drum.")
                OutlinedTextField(value = text, onValueChange = { text = it.take(300) }, label = { Text("Ce se întâmplă? (opțional)") })
            }
        },
        confirmButton = {
            Button(
                onClick = { onConfirm(text) },
                colors = ButtonDefaults.buttonColors(containerColor = Priority.CRITICAL.color(), contentColor = Color.White),
            ) { Text("Trimite SOS") }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Anulează") } },
    )
}
