package app.sentra.mobile.ui.incidents

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import app.sentra.mobile.data.IncidentRepository
import app.sentra.mobile.data.model.Incident
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch

class IncidentsViewModel(
    private val repository: IncidentRepository,
    val downlinkStatus: StateFlow<String>,
) : ViewModel() {
    val incidents: StateFlow<List<Incident>> = repository.observe()
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), emptyList())

    private val _error = MutableStateFlow<String?>(null)
    val error: StateFlow<String?> = _error.asStateFlow()

    fun accept(id: String) = decide(id, true, null)
    fun decline(id: String, reason: String) = decide(id, false, reason)

    private fun decide(id: String, accepted: Boolean, reason: String?) {
        _error.value = null
        viewModelScope.launch {
            runCatching { repository.decide(id, accepted, reason) }.onFailure { _error.value = it.message }
        }
    }
}
