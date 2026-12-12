package app.sentra.mobile.ui.incidents

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Map
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.sentra.mobile.data.model.DeliveryState
import app.sentra.mobile.data.model.DemoData
import app.sentra.mobile.data.model.Incident
import app.sentra.mobile.data.model.IncidentStatus
import app.sentra.mobile.data.model.Priority
import app.sentra.mobile.ui.shortLocal
import app.sentra.mobile.ui.statusLabel
import app.sentra.mobile.ui.theme.color
import java.time.Instant

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun IncidentsScreen(viewModel: IncidentsViewModel, onBack: () -> Unit, onMap: (incidentId: String?) -> Unit) {
    val incidents by viewModel.incidents.collectAsStateWithLifecycle()
    val downlink by viewModel.downlinkStatus.collectAsStateWithLifecycle()
    val error by viewModel.error.collectAsStateWithLifecycle()
    var declining by remember { mutableStateOf<Incident?>(null) }
    val now = Instant.now()

    declining?.let { inc ->
        DeclineDialog(
            onConfirm = { reason -> viewModel.decline(inc.id, reason); declining = null },
            onDismiss = { declining = null },
        )
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Incidentele mele") },
                navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Înapoi") } },
                actions = { IconButton(onClick = { onMap(null) }) { Icon(Icons.Filled.Map, contentDescription = "Hartă") } },
            )
        },
    ) { padding ->
        LazyColumn(
            Modifier.padding(padding).fillMaxSize(),
            contentPadding = PaddingValues(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            item {
                Text(downlink, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                error?.let { Text(it, color = MaterialTheme.colorScheme.error) }
                if (incidents.isEmpty()) {
                    Text(
                        "Niciun incident asignat. Când dispeceratul îți asignează unul, apare aici și primești o alertă.",
                        modifier = Modifier.padding(top = 12.dp),
                    )
                }
            }
            items(incidents, key = { it.id }) { inc ->
                IncidentCard(inc, now, onAccept = { viewModel.accept(inc.id) }, onDecline = { declining = inc }, onMap = { onMap(inc.id) })
            }
        }
    }
}

@Composable
private fun IncidentCard(inc: Incident, now: Instant, onAccept: () -> Unit, onDecline: () -> Unit, onMap: () -> Unit) {
    val open = inc.stillAssigned && inc.status.isOpen
    Card(
        Modifier.fillMaxWidth(),
        colors = if (open) CardDefaults.cardColors() else CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant),
    ) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            val zone = inc.zoneId?.let { DemoData.zoneById[it] }
            Text(
                "${inc.category?.label ?: "Incident"} · ${zone?.short ?: "zonă necunoscută"}",
                fontWeight = FontWeight.Bold,
                color = if (open) Priority.URGENT.color() else MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Text(inc.description)
            Text(
                (if (inc.stillAssigned) inc.status.label else "Nu mai e asignat ție · ${inc.status.label}") +
                    " · actualizat ${inc.updatedAt.shortLocal(now)}",
                style = MaterialTheme.typography.labelMedium,
            )
            inc.ack?.let {
                Text(
                    it.statusLabel(now), style = MaterialTheme.typography.labelMedium,
                    color = if (it.state == DeliveryState.FAILED) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.primary,
                )
            }
            val canDecide = inc.status == IncidentStatus.ASSIGNED && inc.stillAssigned &&
                (inc.ack == null || inc.ack.state == DeliveryState.FAILED || inc.ack.state == DeliveryState.QUEUED)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (canDecide) {
                    Button(onClick = onAccept) { Text("Accept") }
                    OutlinedButton(onClick = onDecline) { Text("Refuz") }
                }
                TextButton(onClick = onMap) { Text("Pe hartă") }
            }
        }
    }
}

@Composable
private fun DeclineDialog(onConfirm: (String) -> Unit, onDismiss: () -> Unit) {
    var reason by remember { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Refuzi incidentul?") },
        text = {
            OutlinedTextField(value = reason, onValueChange = { reason = it.take(300) }, label = { Text("De ce? (obligatoriu)") })
        },
        confirmButton = { Button(onClick = { onConfirm(reason) }, enabled = reason.isNotBlank()) { Text("Trimite refuzul") } },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Anulează") } },
    )
}
