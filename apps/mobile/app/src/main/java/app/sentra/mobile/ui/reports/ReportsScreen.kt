package app.sentra.mobile.ui.reports

import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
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
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.sentra.mobile.data.model.DemoData
import app.sentra.mobile.data.model.IncidentCategory
import app.sentra.mobile.data.model.Priority
import app.sentra.mobile.data.model.Report
import app.sentra.mobile.data.model.ReportType
import app.sentra.mobile.ui.components.MonoText
import app.sentra.mobile.ui.components.PrimaryButton
import app.sentra.mobile.ui.components.RoundIconButton
import app.sentra.mobile.ui.components.SectionTitle
import app.sentra.mobile.ui.components.SentraCard
import app.sentra.mobile.ui.components.SentraChip
import app.sentra.mobile.ui.components.SentraTextField
import app.sentra.mobile.ui.components.SentraTopBar
import app.sentra.mobile.ui.components.SeverityPill
import app.sentra.mobile.ui.label
import app.sentra.mobile.ui.shortLocal
import app.sentra.mobile.ui.statusLabel
import app.sentra.mobile.ui.theme.Sentra
import app.sentra.mobile.ui.theme.SentraType
import app.sentra.mobile.ui.theme.color
import java.time.Instant

@Composable
fun ReportsScreen(viewModel: ReportsViewModel, onBack: () -> Unit) {
    val form by viewModel.form.collectAsStateWithLifecycle()
    val reports by viewModel.reports.collectAsStateWithLifecycle()
    val now = Instant.now()

    Column(Modifier.fillMaxSize().background(Sentra.Night).imePadding()) {
        SentraTopBar(
            title = "Raportează incident",
            navigation = { RoundIconButton(Icons.AutoMirrored.Filled.ArrowBack, "Înapoi", onBack) },
        )
        LazyColumn(
            Modifier.weight(1f).fillMaxWidth(),
            contentPadding = PaddingValues(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            item {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    SectionTitle("Ce s-a întâmplat")
                    ChipRow(IncidentCategory.entries, form.category, { it.label }, viewModel::onCategory)
                    SectionTitle("Prioritate", Modifier.padding(top = 8.dp))
                    ChipRow(Priority.entries, form.priority, { it.label() }, viewModel::onPriority, dotOf = { it.color() })
                    SectionTitle("Zona", Modifier.padding(top = 8.dp), trailing = "opțional")
                    ChipRow(
                        listOf<String?>(null) + DemoData.zones.map { it.id }, form.zoneId,
                        { id -> id?.let { DemoData.zoneById[it]?.short } ?: "Nu știu" }, viewModel::onZone,
                    )
                    SentraTextField(
                        value = form.description, onValueChange = viewModel::onDescription,
                        modifier = Modifier.fillMaxWidth().padding(top = 8.dp),
                        label = "Descriere", placeholder = "Ex.: persoană leșinată lângă bariera din față",
                        minLines = 3, isError = form.error != null, supporting = form.error,
                    )
                    PrimaryButton("Trimite raportul", viewModel::send, Modifier.fillMaxWidth(), enabled = form.canSend)
                    form.sentNotice?.let { Text(it, style = SentraType.BodySm, color = Sentra.Green) }
                    Text(
                        "Raportul se salvează întâi pe telefon și pleacă imediat ce există un drum (gateway Bluetooth sau Wi-Fi). Nu depinde de AI.",
                        style = SentraType.Body.copy(fontSize = SentraType.Mono.fontSize), color = Sentra.Label3,
                    )
                    SectionTitle("Rapoartele mele", Modifier.padding(top = 18.dp), trailing = if (reports.isEmpty()) null else "${reports.size}")
                    if (reports.isEmpty()) Text("Niciun raport încă.", style = SentraType.Body, color = Sentra.Label3)
                }
            }
            items(reports, key = { it.id }) { ReportCard(it, now) }
        }
    }
}

@Composable
private fun <T> ChipRow(values: List<T>, selected: T, label: (T) -> String, onSelect: (T) -> Unit, dotOf: ((T) -> Color)? = null) {
    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        values.forEach { v -> SentraChip(label(v), selected = v == selected, onClick = { onSelect(v) }, dot = dotOf?.invoke(v)) }
    }
}

@Composable
private fun ReportCard(r: Report, now: Instant) {
    val state = r.effectiveState(now)
    val sos = r.type == ReportType.SOS
    SentraCard(Modifier.fillMaxWidth(), accent = if (sos) Sentra.Red else null) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(
                (if (sos) "SOS" else r.category?.label ?: "Incident").uppercase(),
                style = SentraType.Title, color = if (sos) Sentra.Red else Sentra.Label, modifier = Modifier.weight(1f),
            )
            SeverityPill(r.priority)
        }
        r.zoneId?.let { DemoData.zoneById[it] }?.let { Text(it.name, style = SentraType.BodySm, color = Sentra.Label2) }
        if (r.description.isNotBlank()) Text(r.description, style = SentraType.Body, color = Sentra.Label)
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            MonoText(r.createdAt.shortLocal(now))
            Text(r.statusLabel(now), style = SentraType.BodySm.copy(fontSize = SentraType.Mono.fontSize), color = state.color(r.hubPersisted))
        }
    }
}
