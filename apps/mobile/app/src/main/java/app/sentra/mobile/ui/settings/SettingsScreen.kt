package app.sentra.mobile.ui.settings

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Bluetooth
import androidx.compose.material3.RadioButton
import androidx.compose.material3.RadioButtonDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.sentra.mobile.data.gateway.BleGatewayTransport
import app.sentra.mobile.data.gateway.TransportMode
import app.sentra.mobile.data.model.DemoData
import app.sentra.mobile.ui.components.Dot
import app.sentra.mobile.ui.components.MonoText
import app.sentra.mobile.ui.components.PrimaryButton
import app.sentra.mobile.ui.components.RoundIconButton
import app.sentra.mobile.ui.components.RowShape
import app.sentra.mobile.ui.components.SecondaryButton
import app.sentra.mobile.ui.components.SectionTitle
import app.sentra.mobile.ui.components.SentraCard
import app.sentra.mobile.ui.components.SentraTextField
import app.sentra.mobile.ui.components.SentraTopBar
import app.sentra.mobile.ui.shortLocal
import app.sentra.mobile.ui.theme.Sentra
import app.sentra.mobile.ui.theme.SentraType
import java.time.Instant

/** O opțiune selectabilă: rând plat cu colțuri 10dp; selectat = contur verde (confirmat), altfel contur fin. */
@Composable
private fun Choice(selected: Boolean, title: String, detail: String? = null, onClick: () -> Unit) {
    Row(
        Modifier
            .fillMaxWidth()
            .background(if (selected) Sentra.Surface2 else Sentra.Night, RowShape)
            .border(1.dp, if (selected) Sentra.Green else Sentra.Edge, RowShape)
            .clickable(onClick = onClick)
            .padding(horizontal = 6.dp, vertical = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        RadioButton(
            selected = selected, onClick = onClick,
            colors = RadioButtonDefaults.colors(selectedColor = Sentra.Green, unselectedColor = Sentra.Label3),
        )
        Column(Modifier.padding(vertical = 6.dp)) {
            Text(title, style = SentraType.BodySm, color = Sentra.Label)
            if (detail != null) Text(detail, style = SentraType.Body.copy(fontSize = SentraType.Mono.fontSize), color = Sentra.Label2)
        }
    }
}

@Composable
fun SettingsScreen(viewModel: SettingsViewModel, onBack: () -> Unit) {
    val s by viewModel.state.collectAsStateWithLifecycle()
    val last by viewModel.lastHubResult.collectAsStateWithLifecycle()
    val hubKey by viewModel.hubKey.collectAsStateWithLifecycle()
    val downlink by viewModel.downlinkStatus.collectAsStateWithLifecycle()

    Column(Modifier.fillMaxSize().background(Sentra.Night).imePadding()) {
        SentraTopBar(
            title = "Setări conexiune",
            navigation = { RoundIconButton(Icons.AutoMirrored.Filled.ArrowBack, "Înapoi", onBack) },
        )
        Column(
            Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            SectionTitle("Cum pleacă mesajele")
            Choice(
                s.mode == TransportMode.BLE, "Bluetooth prin gateway (Raspberry Pi)",
                "Fără internet. Gateway-ul trebuie să fie la câțiva metri.",
            ) { viewModel.onMode(TransportMode.BLE) }
            Choice(
                s.mode == TransportMode.WIFI, "Wi-Fi direct la hub (test)",
                "Telefonul și laptopul cu hub-ul în aceeași rețea.",
            ) { viewModel.onMode(TransportMode.WIFI) }
            if (s.mode == TransportMode.BLE) {
                val context = LocalContext.current
                var granted by remember { mutableStateOf(BleGatewayTransport.hasPermissions(context)) }
                val launcher = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) {
                    granted = BleGatewayTransport.hasPermissions(context)
                }
                if (granted) {
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Dot(Sentra.Green)
                        Text("Permisiuni Bluetooth acordate", style = SentraType.BodySm, color = Sentra.Green)
                    }
                } else {
                    PrimaryButton("Permite Bluetooth", { launcher.launch(BleGatewayTransport.requestedPermissions) }, icon = Icons.Filled.Bluetooth)
                }
            }

            SectionTitle("Hub și cheie", Modifier.padding(top = 18.dp))
            SentraTextField(
                value = s.hubUrl, onValueChange = viewModel::onHubUrl, modifier = Modifier.fillMaxWidth(),
                label = if (s.mode == TransportMode.WIFI) "Adresa hub" else "Adresa hub (pentru Wi-Fi și test)",
                placeholder = "http://192.168.1.20:5080", singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
            )
            SentraTextField(value = s.keyId, onValueChange = viewModel::onKeyId, modifier = Modifier.fillMaxWidth(), label = "ID cheie (key_id)", singleLine = true)
            SentraTextField(
                value = s.keyInput, onValueChange = viewModel::onKey, modifier = Modifier.fillMaxWidth(),
                label = if (s.hasKey) "Cheie salvată în Keystore · scrie alta ca s-o înlocuiești" else "Cheie base64 (gateway.key)",
                singleLine = true, visualTransformation = PasswordVisualTransformation(),
            )

            SectionTitle("Identitate pe telefon", Modifier.padding(top = 18.dp))
            DemoData.identities.forEach { m ->
                Choice(s.staffId == m.id, m.displayName + if (m.id == s.activeStaffId) "  · activă" else "") { viewModel.onStaff(m.id) }
            }

            Row(Modifier.padding(top = 8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                PrimaryButton("Salvează", viewModel::save, Modifier.weight(1f))
                SecondaryButton(if (s.testing) "Se testează…" else "Testează", viewModel::testConnection, Modifier.weight(1f), enabled = !s.testing && s.hubUrl.isNotBlank())
            }
            s.message?.let { Text(it, style = SentraType.BodySm, color = Sentra.Label2) }

            SectionTitle("Drumul înapoi · hub → telefon", Modifier.padding(top = 18.dp))
            SentraCard(Modifier.fillMaxWidth()) {
                Text(downlink.removePrefix("Downlink: "), style = SentraType.BodySm, color = Sentra.Label)
                if (hubKey != null) {
                    Text("Cheia hub-ului", style = SentraType.Label, color = Sentra.Label3)
                    MonoText(hubKey!!.fingerprint, color = Sentra.Green)
                    Text("din ${viewModel.hubKeySource ?: "?"}", style = SentraType.Body.copy(fontSize = SentraType.Mono.fontSize), color = Sentra.Label2)
                    SecondaryButton("Uită cheia hub-ului", viewModel::forgetHubKey, tone = Sentra.Gold)
                } else {
                    Text("Cheia hub-ului nu a fost primită încă. Fără ea telefonul nu acceptă asignări.", style = SentraType.Body, color = Sentra.Gold)
                }
            }

            SectionTitle("Ultimul răspuns", Modifier.padding(top = 18.dp), trailing = last?.at?.shortLocal(Instant.now()))
            Text(
                last?.text ?: "Nimic trimis încă.",
                style = SentraType.Mono, color = if (last?.ok == false) Sentra.Red else Sentra.Label2,
            )
        }
    }
}
