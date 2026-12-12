package app.sentra.mobile.ui.settings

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
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.sentra.mobile.data.model.DemoData
import app.sentra.mobile.ui.shortLocal
import java.time.Instant

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SettingsScreen(viewModel: SettingsViewModel, onBack: () -> Unit) {
    val s by viewModel.state.collectAsStateWithLifecycle()
    val last by viewModel.lastHubResult.collectAsStateWithLifecycle()

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Setări hub") },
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
            Text(
                "Test etapa 2: telefonul trimite mesajele direct la hub prin Wi-Fi, fără Raspberry Pi. " +
                    "Telefonul și laptopul cu hub-ul trebuie să fie în aceeași rețea.",
                style = MaterialTheme.typography.bodySmall,
            )
            OutlinedTextField(
                value = s.hubUrl, onValueChange = viewModel::onHubUrl, modifier = Modifier.fillMaxWidth(),
                label = { Text("Adresa hub") }, placeholder = { Text("http://192.168.1.20:5080") }, singleLine = true,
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
            Text("Ultimul răspuns de la hub", style = MaterialTheme.typography.titleSmall)
            Text(
                last?.let { "${it.at.shortLocal(Instant.now())} · ${it.text}" } ?: "Nimic trimis încă.",
                color = if (last?.ok == false) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurface,
            )
        }
    }
}
