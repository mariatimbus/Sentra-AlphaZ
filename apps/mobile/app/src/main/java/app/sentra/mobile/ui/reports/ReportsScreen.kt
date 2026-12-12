package app.sentra.mobile.ui.reports

import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.sentra.mobile.data.model.DeliveryState
import app.sentra.mobile.data.model.DemoData
import app.sentra.mobile.data.model.IncidentCategory
import app.sentra.mobile.data.model.Priority
import app.sentra.mobile.data.model.Report
import app.sentra.mobile.data.model.ReportType
import app.sentra.mobile.ui.label
import app.sentra.mobile.ui.shortLocal
import app.sentra.mobile.ui.statusLabel
import app.sentra.mobile.ui.theme.color
import java.time.Instant

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ReportsScreen(viewModel: ReportsViewModel, onBack: () -> Unit) {
    val form by viewModel.form.collectAsStateWithLifecycle()
    val reports by viewModel.reports.collectAsStateWithLifecycle()
    val now = Instant.now()

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Raportează incident") },
                navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Înapoi") } },
            )
        },
    ) { padding ->
        LazyColumn(
            Modifier.padding(padding).fillMaxSize().imePadding(),
            contentPadding = androidx.compose.foundation.layout.PaddingValues(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            item {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("Ce s-a întâmplat", style = MaterialTheme.typography.titleSmall)
                    ChipRow(IncidentCategory.entries, form.category, { it.label }, viewModel::onCategory)
                    Text("Prioritate", style = MaterialTheme.typography.titleSmall)
                    ChipRow(Priority.entries, form.priority, { it.label() }, viewModel::onPriority, colorOf = { it.color() })
                    Text("Zona (opțional)", style = MaterialTheme.typography.titleSmall)
                    ChipRow(listOf<String?>(null) + DemoData.zones.map { it.id }, form.zoneId,
                        { id -> id?.let { DemoData.zoneById[it]?.short } ?: "Nu știu" }, viewModel::onZone)
                    OutlinedTextField(
                        value = form.description, onValueChange = viewModel::onDescription, modifier = Modifier.fillMaxWidth(),
                        label = { Text("Descriere") }, placeholder = { Text("Ex.: persoană leșinată lângă bariera din față") },
                        minLines = 3, isError = form.error != null,
                        supportingText = if (form.error == null) null else { { Text(form.error!!) } },
                    )
                    Button(onClick = viewModel::send, enabled = form.canSend) { Text("Trimite raportul") }
                    form.sentNotice?.let { Text(it, color = MaterialTheme.colorScheme.primary) }
                    Text(
                        "Raportul se salvează întâi pe telefon și pleacă imediat ce există un drum (gateway Bluetooth sau Wi-Fi). Nu depinde de AI.",
                        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    HorizontalDivider(Modifier.padding(top = 8.dp))
                    Text("Rapoartele mele", style = MaterialTheme.typography.titleMedium)
                    if (reports.isEmpty()) Text("Niciun raport încă.", color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            items(reports, key = { it.id }) { ReportCard(it, now) }
        }
    }
}

@Composable
private fun <T> ChipRow(
    values: List<T>,
    selected: T,
    label: (T) -> String,
    onSelect: (T) -> Unit,
    colorOf: ((T) -> Color)? = null,
) {
    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        values.forEach { v ->
            FilterChip(
                selected = v == selected,
                onClick = { onSelect(v) },
                label = { Text(label(v)) },
                colors = if (colorOf == null) FilterChipDefaults.filterChipColors()
                else FilterChipDefaults.filterChipColors(selectedContainerColor = colorOf(v), selectedLabelColor = Color.White),
            )
        }
    }
}

@Composable
private fun ReportCard(r: Report, now: Instant) {
    val stateColor = when (r.effectiveState(now)) {
        DeliveryState.FAILED, DeliveryState.EXPIRED -> MaterialTheme.colorScheme.error
        DeliveryState.QUEUED -> Priority.URGENT.color()
        else -> if (r.hubPersisted) MaterialTheme.colorScheme.primary else Priority.URGENT.color()
    }
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            val title = if (r.type == ReportType.SOS) "SOS" else (r.category?.label ?: "Incident")
            Text(
                "$title · ${r.priority.label()}" + (r.zoneId?.let { " · ${DemoData.zoneById[it]?.short ?: "?"}" } ?: ""),
                fontWeight = FontWeight.Bold, color = if (r.type == ReportType.SOS) Priority.CRITICAL.color() else Color.Unspecified,
            )
            if (r.description.isNotBlank()) Text(r.description)
            Text("${r.createdAt.shortLocal(now)} · ${r.statusLabel(now)}", style = MaterialTheme.typography.labelMedium, color = stateColor)
        }
    }
}
