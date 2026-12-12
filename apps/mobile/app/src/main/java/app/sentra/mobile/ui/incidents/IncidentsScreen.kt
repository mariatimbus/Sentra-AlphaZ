package app.sentra.mobile.ui.incidents

import androidx.compose.foundation.background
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
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.sentra.mobile.data.downlink.LinkHealth
import app.sentra.mobile.data.model.DeliveryState
import app.sentra.mobile.data.model.DemoData
import app.sentra.mobile.data.model.Incident
import app.sentra.mobile.data.model.IncidentStatus
import app.sentra.mobile.ui.components.AckButton
import app.sentra.mobile.ui.components.LinkBand
import app.sentra.mobile.ui.components.MonoText
import app.sentra.mobile.ui.components.PrimaryButton
import app.sentra.mobile.ui.components.RoundIconButton
import app.sentra.mobile.ui.components.SecondaryButton
import app.sentra.mobile.ui.components.SectionTitle
import app.sentra.mobile.ui.components.SentraCard
import app.sentra.mobile.ui.components.SentraTextField
import app.sentra.mobile.ui.components.SentraTopBar
import app.sentra.mobile.ui.components.StatusPill
import app.sentra.mobile.ui.shortLocal
import app.sentra.mobile.ui.statusLabel
import app.sentra.mobile.ui.theme.Sentra
import app.sentra.mobile.ui.theme.SentraType
import app.sentra.mobile.ui.theme.color
import java.time.Instant

@Composable
fun IncidentsScreen(
    viewModel: IncidentsViewModel,
    onBack: () -> Unit,
    onMap: (incidentId: String?) -> Unit,
    linkHealth: LinkHealth,
) {
    val incidents by viewModel.incidents.collectAsStateWithLifecycle()
    val downlink by viewModel.downlinkStatus.collectAsStateWithLifecycle()
    val error by viewModel.error.collectAsStateWithLifecycle()
    var declining by remember { mutableStateOf<Incident?>(null) }
    val now = Instant.now()
    val (open, closed) = incidents.partition { it.stillAssigned && it.status.isOpen }

    declining?.let { inc ->
        DeclineDialog(onConfirm = { reason -> viewModel.decline(inc.id, reason); declining = null }, onDismiss = { declining = null })
    }

    Column(Modifier.fillMaxSize().background(Sentra.Night)) {
        SentraTopBar(
            title = "Incidentele mele",
            navigation = { RoundIconButton(Icons.AutoMirrored.Filled.ArrowBack, "Înapoi", onBack) },
            actions = { RoundIconButton(Icons.Filled.Map, "Hartă", { onMap(null) }) },
        )
        LinkBand(linkHealth, downlink)
        LazyColumn(
            Modifier.weight(1f).fillMaxWidth(),
            contentPadding = PaddingValues(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            item {
                error?.let { Text(it, style = SentraType.BodySm, color = Sentra.Red, modifier = Modifier.padding(bottom = 4.dp)) }
                SectionTitle("Deschise", trailing = "${open.size}")
                if (open.isEmpty()) {
                    Text(
                        "Niciun incident asignat. Când dispeceratul îți asignează unul, apare aici și primești o alertă.",
                        style = SentraType.Body, color = Sentra.Label3, modifier = Modifier.padding(top = 10.dp),
                    )
                }
            }
            items(open, key = { it.id }) { inc ->
                IncidentCard(inc, now, onAccept = { viewModel.accept(inc.id) }, onDecline = { declining = inc }, onMap = { onMap(inc.id) })
            }
            if (closed.isNotEmpty()) {
                item { SectionTitle("Încheiate sau reasignate", Modifier.padding(top = 14.dp), trailing = "${closed.size}") }
                items(closed, key = { it.id }) { inc -> IncidentCard(inc, now, {}, {}, { onMap(inc.id) }) }
            }
        }
    }
}

/** Cardul de incident: plat, conturat în culoarea stării când e deschis și al meu; încheiat = estompat. */
@Composable
private fun IncidentCard(inc: Incident, now: Instant, onAccept: () -> Unit, onDecline: () -> Unit, onMap: () -> Unit) {
    val open = inc.stillAssigned && inc.status.isOpen
    val zone = inc.zoneId?.let { DemoData.zoneById[it] }
    SentraCard(Modifier.fillMaxWidth(), accent = if (open) inc.status.color() else null) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(
                (inc.category?.label ?: "Incident").uppercase(),
                style = SentraType.Headline.copy(fontSize = 22.sp),
                color = if (open) Sentra.Label else Sentra.Label3,
                modifier = Modifier.weight(1f),
            )
            StatusPill(
                if (inc.stillAssigned) inc.status.label else "Nu mai e al tău",
                if (inc.stillAssigned) inc.status.color() else Sentra.Label3,
                solid = inc.status == IncidentStatus.ESCALATED,
            )
        }
        Text(zone?.name ?: "Zonă necunoscută", style = SentraType.BodySm, color = if (zone == null) Sentra.Unknown else Sentra.Label2)
        Text(inc.description, style = SentraType.Body, color = if (open) Sentra.Label else Sentra.Label3)
        MonoText("v${inc.version} · ${inc.updatedAt.shortLocal(now)}")
        inc.ack?.let {
            Text(
                it.statusLabel(now), style = SentraType.BodySm,
                color = if (it.state == DeliveryState.FAILED) Sentra.Red else it.state.color(it.hubPersisted),
            )
        }
        val canDecide = inc.status == IncidentStatus.ASSIGNED && inc.stillAssigned &&
            (inc.ack == null || inc.ack.state == DeliveryState.FAILED || inc.ack.state == DeliveryState.QUEUED)
        Row(Modifier.padding(top = 6.dp), horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
            if (canDecide) {
                PrimaryButton("Accept", onAccept, Modifier.weight(1f))
                SecondaryButton("Refuz", onDecline, Modifier.weight(1f), tone = Sentra.Gold)
            }
            SecondaryButton("Hartă", onMap, icon = Icons.Filled.Map)
        }
    }
}

@Composable
private fun DeclineDialog(onConfirm: (String) -> Unit, onDismiss: () -> Unit) {
    var reason by remember { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = Sentra.Surface2,
        title = { Text("REFUZI INCIDENTUL?", style = SentraType.Headline, color = Sentra.Label) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("Dispeceratul vede motivul și reasignează incidentul.", style = SentraType.Body, color = Sentra.Label2)
                SentraTextField(reason, { reason = it.take(300) }, Modifier.fillMaxWidth(), label = "De ce? (obligatoriu)")
            }
        },
        confirmButton = { AckButton("Trimite refuzul", { onConfirm(reason) }, enabled = reason.isNotBlank()) },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Anulează", style = SentraType.BodySm, color = Sentra.Label2) } },
    )
}
