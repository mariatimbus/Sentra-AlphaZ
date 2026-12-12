package app.sentra.mobile.ui.settings

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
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
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.sentra.mobile.data.gateway.BleGatewayTransport
import app.sentra.mobile.data.gateway.TransportMode
import app.sentra.mobile.data.model.DemoData
import app.sentra.mobile.ui.shortLocal
import java.time.Instant

@Composable
private fun ModeOption(selected: Boolean, title: String, detail: String, onClick: () -> Unit) {
    Row(Modifier.fillMaxWidth().clickable(onClick = onClick), verticalAlignment = Alignment.CenterVertically) {
        RadioButton(selected = selected, onClick = onClick)
        Column {
            Text(title)
            Text(detail, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SettingsScreen(viewModel: SettingsViewModel, onBack: () -> Unit) {
    val s by viewModel.state.collectAsStateWithLifecycle()
    val last by viewModel.lastHubResult.collectAsStateWithLifecycle()

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Setări conexiune") },
                navigationIcon = {
                    IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Înapoi") }
                },
            )
        },
    ) { padding ->
        Column(
            Modifier
                .padding(padding)
                .fillMaxSize()
                .imePadding()
                .verticalScroll(rememberScrollState())
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Text("Cum pleacă mesajele", style = MaterialTheme.typography.titleSmall)
            ModeOption(
                selected = s.mode == TransportMode.BLE,
                title = "Bluetooth prin gateway (Raspberry Pi)",
                detail = "Fără internet. Gateway-ul trebuie să fie la câțiva metri.",
                onClick = { viewModel.onMode(TransportMode.BLE) },
            )
            ModeOption(
                selected = s.mode == TransportMode.WIFI,
                title = "Wi-Fi direct la hub (test)",
                detail = "Telefonul și laptopul cu hub-ul în aceeași rețea.",
                onClick = { viewModel.onMode(TransportMode.WIFI) },
            )
            if (s.mode == TransportMode.BLE) {
                val context = LocalContext.current
                var granted by remember { mutableStateOf(BleGatewayTransport.hasPermissions(context)) }
                val launcher = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) {
                    granted = BleGatewayTransport.hasPermissions(context)
                }
                if (granted) {
                    Text("Permisiuni Bluetooth: acordate", color = MaterialTheme.colorScheme.primary)
                } else {
                    Button(onClick = { launcher.launch(BleGatewayTransport.requestedPermissions) }) { Text("Permite Bluetooth") }
                }
            }

            HorizontalDivider()
            OutlinedTextField(
                value = s.hubUrl, onValueChange = viewModel::onHubUrl, modifier = Modifier.fillMaxWidth(),
                label = { Text(if (s.mode == TransportMode.WIFI) "Adresa hub" else "Adresa hub (doar pentru Wi-Fi și test conexiune)") }, placeholder = { Text("http://192.168.1.20:5080") }, singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
            )
            OutlinedTextField(
                value = s.keyId, onValueChange = viewModel::onKeyId, modifier = Modifier.fillMaxWidth(),
                label = { Text("ID cheie (key_id)") }, singleLine = true,
            )
            OutlinedTextField(
                value = s.keyInput, onValueChange = viewModel::onKey, modifier = Modifier.fillMaxWidth(),
                label = { Text(if (s.hasKey) "Cheie (salvată în Keystore; scrie alta ca s-o înlocuiești)" else "Cheie base64 (gateway.key)") },
                singleLine = true, visualTransformation = PasswordVisualTransformation(),
            )

            HorizontalDivider()
            Text("Identitate pe telefon", style = MaterialTheme.typography.titleSmall)
            DemoData.identities.forEach { m ->
                Row(
                    Modifier.fillMaxWidth().clickable { viewModel.onStaff(m.id) },
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    RadioButton(selected = s.staffId == m.id, onClick = { viewModel.onStaff(m.id) })
                    Text(m.displayName + if (m.id == s.activeStaffId) "  (activă)" else "")
                }
            }

            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(onClick = viewModel::save) { Text("Salvează") }
                OutlinedButton(onClick = viewModel::testConnection, enabled = !s.testing && s.hubUrl.isNotBlank()) {
                    Text(if (s.testing) "Se testează…" else "Testează conexiunea")
                }
            }
            s.message?.let { Text(it, style = MaterialTheme.typography.bodyMedium) }

            HorizontalDivider()
            val hubKey by viewModel.hubKey.collectAsStateWithLifecycle()
            val downlink by viewModel.downlinkStatus.collectAsStateWithLifecycle()
            Text("Drumul înapoi (hub → telefon)", style = MaterialTheme.typography.titleSmall)
            Text(downlink)
            Text(
                hubKey?.let { "Cheia hub-ului: ${it.fingerprint} (din ${viewModel.hubKeySource ?: "?"})" }
                    ?: "Cheia hub-ului: încă neprimită. Fără ea telefonul nu acceptă asignări.",
                style = MaterialTheme.typography.bodySmall,
            )
            if (hubKey != null) TextButton(onClick = viewModel::forgetHubKey) { Text("Uită cheia hub-ului") }

            HorizontalDivider()
            Text("Ultimul răspuns (gateway sau hub)", style = MaterialTheme.typography.titleSmall)
            Text(
                last?.let { "${it.at.shortLocal(Instant.now())} · ${it.text}" } ?: "Nimic trimis încă.",
                color = if (last?.ok == false) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurface,
            )
        }
    }
}
