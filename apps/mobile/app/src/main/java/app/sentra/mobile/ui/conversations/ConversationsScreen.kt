package app.sentra.mobile.ui.conversations

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.Assignment
import androidx.compose.material.icons.filled.Map
import androidx.compose.material.icons.filled.Report
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.Warning
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.sentra.mobile.data.downlink.LinkHealth
import app.sentra.mobile.data.model.ConversationRef
import app.sentra.mobile.data.model.Priority
import app.sentra.mobile.ui.components.CriticalButton
import app.sentra.mobile.ui.components.Dot
import app.sentra.mobile.ui.components.LinkBand
import app.sentra.mobile.ui.components.MonoText
import app.sentra.mobile.ui.components.RoundIconButton
import app.sentra.mobile.ui.components.RowShape
import app.sentra.mobile.ui.components.SecondaryButton
import app.sentra.mobile.ui.components.SectionTitle
import app.sentra.mobile.ui.components.SentraCard
import app.sentra.mobile.ui.components.SentraTextField
import app.sentra.mobile.ui.components.SentraTopBar
import app.sentra.mobile.ui.components.SimBadge
import app.sentra.mobile.ui.shortLocal
import app.sentra.mobile.ui.statusLabel
import app.sentra.mobile.ui.theme.Sentra
import app.sentra.mobile.ui.theme.SentraType
import app.sentra.mobile.ui.theme.color
import java.time.Instant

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
    linkHealth: LinkHealth,
    linkText: String,
) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    val now = Instant.now()
    var sosDialog by remember { mutableStateOf(false) }

    if (sosDialog) {
        SosDialog(onConfirm = { description -> sosDialog = false; onSos(description) }, onDismiss = { sosDialog = false })
    }

    Column(Modifier.fillMaxSize().background(Sentra.Night)) {
        SentraTopBar(
            title = "Sentra",
            brand = true,
            subtitle = myName,
            actions = {
                RoundIconButton(Icons.Filled.Map, "Hartă", onMap)
                RoundIconButton(Icons.AutoMirrored.Filled.Assignment, "Incidentele mele", onIncidents, badge = openIncidents)
                RoundIconButton(Icons.Filled.Settings, "Setări conexiune", onSettings)
            },
        )
        LinkBand(linkHealth, linkText)

        LazyColumn(
            Modifier.weight(1f).fillMaxWidth(),
            contentPadding = PaddingValues(horizontal = 14.dp, vertical = 14.dp),
            verticalArrangement = Arrangement.spacedBy(4.dp),
        ) {
            if (openIncidents > 0) {
                item {
                    SentraCard(accent = Sentra.Green, onClick = onIncidents, modifier = Modifier.padding(bottom = 14.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text("$openIncidents", style = SentraType.Display, color = Sentra.Green)
                            Spacer(Modifier.padding(start = 12.dp))
                            Column(Modifier.weight(1f)) {
                                Text(if (openIncidents == 1) "INCIDENT ASIGNAT ȚIE" else "INCIDENTE ASIGNATE ȚIE", style = SentraType.Title, color = Sentra.Label)
                                Text("Deschide ca să accepți sau să refuzi", style = SentraType.BodySm, color = Sentra.Label2)
                            }
                        }
                    }
                }
            }
            item { SectionTitle("Canale", Modifier.padding(top = 4.dp, bottom = 6.dp)) }
            items(state.channels, key = { it.ref.key }) { row -> ConversationRowItem(row, now) { onOpen(row.ref) } }
            item { SectionTitle("Mesaje directe", Modifier.padding(top = 22.dp, bottom = 6.dp)) }
            items(state.directs, key = { it.ref.key }) { row -> ConversationRowItem(row, now) { onOpen(row.ref) } }
        }

        // Acțiunile de urgență stau mereu jos, la îndemâna degetului mare.
        Row(
            Modifier
                .fillMaxWidth()
                .background(Sentra.Surface)
                .windowInsetsPadding(WindowInsets.navigationBars)
                .padding(horizontal = 14.dp, vertical = 12.dp),
            horizontalArrangement = Arrangement.spacedBy(10.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            SecondaryButton("Raportează", onReport, Modifier.weight(1f).height(52.dp), icon = Icons.Filled.Report)
            CriticalButton("SOS", { sosDialog = true }, Modifier.weight(1f), icon = Icons.Filled.Warning)
        }
    }
}

/** Rând de conversație, ca rândurile din coada de incidente de pe web: plat, colțuri 10dp, sub-linie cu punct și oră mono. */
@Composable
private fun ConversationRowItem(row: ConversationRow, now: Instant, onClick: () -> Unit) {
    val last = row.lastMessage
    val alert = last != null && last.priority.rank <= Priority.URGENT.rank
    Row(
        Modifier
            .fillMaxWidth()
            .background(if (alert) Sentra.Surface2 else Sentra.Night, RowShape)
            .clickable(onClick = onClick)
            .padding(horizontal = 12.dp, vertical = 11.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(row.title, style = SentraType.BodySm.copy(fontSize = 14.sp), color = Sentra.Label, maxLines = 1, overflow = TextOverflow.Ellipsis)
                if (last?.body?.startsWith("SIMULARE") == true) SimBadge()
            }
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(7.dp)) {
                if (last != null) Dot(last.priority.color(), 7)
                Text(
                    last?.body?.removePrefix("SIMULARE: ") ?: "Niciun mesaj",
                    style = SentraType.Body.copy(fontSize = 13.sp),
                    color = if (alert && last != null) last.priority.color() else Sentra.Label2,
                    maxLines = 1, overflow = TextOverflow.Ellipsis,
                )
            }
        }
        if (last != null) {
            Column(horizontalAlignment = Alignment.End, modifier = Modifier.padding(start = 10.dp)) {
                MonoText(last.createdAt.shortLocal(now))
                Text(
                    last.statusLabel(now).substringBefore(" ·"),
                    style = SentraType.Label.copy(fontSize = 10.sp),
                    color = last.effectiveState(now).color(last.hubPersisted),
                )
            }
        }
    }
}

/** Al doilea pas al SOS-ului: confirmare, ca să nu fie trimis din greșeală. Descrierea e opțională. */
@Composable
private fun SosDialog(onConfirm: (String) -> Unit, onDismiss: () -> Unit) {
    var text by remember { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = Sentra.Surface2,
        icon = { Icon(Icons.Filled.Warning, contentDescription = null, tint = Sentra.Red) },
        title = { Text("TRIMIȚI SOS?", style = SentraType.Headline, color = Sentra.Label) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text(
                    "Dispeceratul primește o alertă critică cu poziția ta cunoscută. Se salvează pe telefon și pleacă imediat ce există un drum.",
                    style = SentraType.Body, color = Sentra.Label2,
                )
                SentraTextField(text, { text = it.take(300) }, Modifier.fillMaxWidth(), label = "Ce se întâmplă? (opțional)")
            }
        },
        confirmButton = { CriticalButton("Trimite SOS", { onConfirm(text) }) },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Anulează", style = SentraType.BodySm, color = Sentra.Label2) } },
    )
}
