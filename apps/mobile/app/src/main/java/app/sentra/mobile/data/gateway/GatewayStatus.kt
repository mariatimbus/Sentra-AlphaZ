package app.sentra.mobile.data.gateway

import android.util.Log
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import java.time.Instant

/** Ultimul răspuns (hub sau gateway BLE), afișat în Setări ca să se vadă de ce a eșuat un mesaj. */
data class HubResult(val at: Instant, val text: String, val ok: Boolean)

class GatewayStatus {
    private val _last = MutableStateFlow<HubResult?>(null)
    val last: StateFlow<HubResult?> = _last.asStateFlow()

    fun report(text: String, ok: Boolean) {
        Log.i("SentraGateway", text)
        _last.value = HubResult(Instant.now(), text, ok)
    }
}
