package app.sentra.mobile.ui.settings

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import app.sentra.mobile.data.gateway.GatewaySettings
import app.sentra.mobile.data.gateway.GatewayStatus
import app.sentra.mobile.data.gateway.HttpGatewayTransport
import app.sentra.mobile.data.gateway.HubResult
import app.sentra.mobile.data.gateway.TransportMode
import app.sentra.mobile.data.model.DemoData
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class SettingsState(
    val mode: TransportMode = TransportMode.BLE,
    val hubUrl: String = "",
    val keyId: String = "",
    val keyInput: String = "",
    val hasKey: Boolean = false,
    val staffId: String = DemoData.identities.first().id,
    val activeStaffId: String = DemoData.identities.first().id,
    val message: String? = null,
    val testing: Boolean = false,
) {
    val restartNeeded get() = staffId != activeStaffId
}

class SettingsViewModel(
    private val settings: GatewaySettings,
    private val transport: HttpGatewayTransport,
    status: GatewayStatus,
    activeStaffId: String,
    private val hubKeys: app.sentra.mobile.data.downlink.HubKeyStore,
    val downlinkStatus: StateFlow<String>,
) : ViewModel() {
    val hubKey = hubKeys.key
    val hubKeySource: String? get() = hubKeys.source

    /** Uitat cheia: la următoarea conectare e luată din nou (din LAN sau de la gateway). */
    fun forgetHubKey() = hubKeys.clear()

    private val _state = MutableStateFlow(SettingsState())
    val state: StateFlow<SettingsState> = _state.asStateFlow()
    val lastHubResult: StateFlow<HubResult?> = status.last

    init {
        val c = settings.load()
        _state.value = SettingsState(
            mode = c.mode,
            hubUrl = c.hubUrl,
            keyId = c.keyId,
            hasKey = c.hasKey,
            staffId = DemoData.identity(c.staffId).id,
            activeStaffId = activeStaffId,
        )
    }

    fun onMode(m: TransportMode) = _state.update { it.copy(mode = m, message = null) }
    fun onHubUrl(v: String) = _state.update { it.copy(hubUrl = v, message = null) }
    fun onKeyId(v: String) = _state.update { it.copy(keyId = v, message = null) }
    fun onKey(v: String) = _state.update { it.copy(keyInput = v, message = null) }
    fun onStaff(id: String) = _state.update { it.copy(staffId = id, message = null) }

    fun save() {
        val s = _state.value
        val url = s.hubUrl.trim()
        if (s.mode == TransportMode.WIFI && !url.startsWith("http://") && !url.startsWith("https://")) {
            _state.update { it.copy(message = "Adresa trebuie să înceapă cu http://, de ex. http://192.168.1.20:5080") }
            return
        }
        runCatching { settings.save(s.mode, url, s.keyId, s.staffId, s.keyInput) }
            .onSuccess {
                _state.update {
                    it.copy(
                        keyInput = "", hasKey = settings.load().hasKey,
                        message = if (it.restartNeeded) "Salvat. Închide și redeschide aplicația pentru noua identitate." else "Salvat.",
                    )
                }
            }
            .onFailure { e -> _state.update { it.copy(message = e.message ?: "Nu s-a putut salva.") } }
    }

    fun testConnection() {
        _state.update { it.copy(testing = true, message = null) }
        viewModelScope.launch {
            val r = transport.checkHealth(_state.value.hubUrl)
            _state.update { it.copy(testing = false, message = if (r.ok) "Hub accesibil: ${r.text}" else r.text) }
        }
    }
}
