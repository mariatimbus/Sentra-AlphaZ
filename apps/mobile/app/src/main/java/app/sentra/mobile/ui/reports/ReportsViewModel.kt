package app.sentra.mobile.ui.reports

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import app.sentra.mobile.data.ReportRepository
import app.sentra.mobile.data.model.IncidentCategory
import app.sentra.mobile.data.model.MAX_REPORT_LENGTH
import app.sentra.mobile.data.model.Priority
import app.sentra.mobile.data.model.Report
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class ReportForm(
    val category: IncidentCategory = IncidentCategory.MEDICAL,
    val priority: Priority = IncidentCategory.MEDICAL.defaultPriority,
    val zoneId: String? = null,
    val description: String = "",
    val error: String? = null,
    val sentNotice: String? = null,
) {
    val canSend get() = description.isNotBlank()
}

class ReportsViewModel(private val repository: ReportRepository) : ViewModel() {
    val reports: StateFlow<List<Report>> = repository.observeMine()
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), emptyList())

    private val _form = MutableStateFlow(ReportForm())
    val form: StateFlow<ReportForm> = _form.asStateFlow()

    fun onCategory(c: IncidentCategory) = _form.update { it.copy(category = c, priority = c.defaultPriority, error = null) }
    fun onPriority(p: Priority) = _form.update { it.copy(priority = p) }
    fun onZone(id: String?) = _form.update { it.copy(zoneId = id) }
    fun onDescription(t: String) = _form.update { it.copy(description = t.take(MAX_REPORT_LENGTH), error = null, sentNotice = null) }

    fun send() {
        val f = _form.value
        if (!f.canSend) return
        viewModelScope.launch {
            runCatching { repository.reportIncident(f.category, f.description, f.zoneId, f.priority) }
                .onSuccess { _form.value = ReportForm(sentNotice = "Raport salvat pe telefon. Starea lui e în lista de mai jos.") }
                .onFailure { e -> _form.update { it.copy(error = e.message) } }
        }
    }
}
