package app.sentra.mobile.data.gateway

import android.util.Log
import app.sentra.mobile.data.model.ChatMessage
import app.sentra.mobile.data.transport.MessageTransport
import app.sentra.mobile.data.transport.SendOutcome
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.time.Instant

/** Ultimul răspuns de la hub, afișat în Setări ca să se vadă de ce a eșuat un mesaj. */
data class HubResult(val at: Instant, val text: String, val ok: Boolean)

/**
 * Etapa 2 de test: telefonul trimite envelope-uri semnate direct la hub prin Wi-Fi,
 * fără Raspberry Pi. Același format va merge prin BLE către Pi în etapa 3.
 */
class HttpGatewayTransport(private val settings: GatewaySettings, private val gatewayId: String) : MessageTransport {
    private val _last = MutableStateFlow<HubResult?>(null)
    val last: StateFlow<HubResult?> = _last.asStateFlow()

    override suspend fun send(message: ChatMessage): SendOutcome {
        val config = settings.load()
        val signer = settings.signer()
        if (!config.isComplete || signer == null) return SendOutcome.NO_PATH

        val envelope = Envelope.forChatMessage(message, config.keyId).signedWith(signer)
        return withContext(Dispatchers.IO) {
            try {
                val (code, body) = post("${config.hubUrl}/api/gateway/envelopes", Envelope.batchJson(gatewayId, listOf(envelope)))
                if (code !in 200..299) {
                    report("HTTP $code: ${body.take(200)}", ok = false)
                    return@withContext SendOutcome.NO_PATH
                }
                val r = JSONObject(body).getJSONArray("results").getJSONObject(0)
                val result = r.getString("result")
                val reason = if (r.isNull("reason")) null else r.getString("reason")
                report("$result${reason?.let { " ($it)" } ?: ""}", ok = result != "rejected")
                when (result) {
                    "accepted", "duplicate" -> SendOutcome.RELAYED
                    else -> SendOutcome.FAILED
                }
            } catch (e: IOException) {
                report("hub inaccesibil: ${e.message}", ok = false)
                SendOutcome.NO_PATH
            } catch (e: Exception) {
                report("răspuns neașteptat: ${e.message}", ok = false)
                SendOutcome.NO_PATH
            }
        }
    }

    /** GET /health, pentru butonul „Testează conexiunea”. */
    suspend fun checkHealth(hubUrl: String): HubResult = withContext(Dispatchers.IO) {
        try {
            val conn = (URL("${hubUrl.trim().trimEnd('/')}/health").openConnection() as HttpURLConnection).apply {
                connectTimeout = 5_000; readTimeout = 5_000
            }
            val code = conn.responseCode
            val body = (if (code < 400) conn.inputStream else conn.errorStream)?.bufferedReader()?.use { it.readText() }.orEmpty()
            conn.disconnect()
            HubResult(Instant.now(), "HTTP $code $body".take(200), code in 200..299)
        } catch (e: Exception) {
            HubResult(Instant.now(), "hub inaccesibil: ${e.message}", false)
        }.also { _last.value = it }
    }

    private fun post(url: String, json: String): Pair<Int, String> {
        val conn = (URL(url).openConnection() as HttpURLConnection).apply {
            requestMethod = "POST"
            connectTimeout = 5_000
            readTimeout = 10_000
            doOutput = true
            setRequestProperty("Content-Type", "application/json; charset=utf-8")
        }
        try {
            conn.outputStream.use { it.write(json.toByteArray(Charsets.UTF_8)) }
            val code = conn.responseCode
            val body = (if (code < 400) conn.inputStream else conn.errorStream)?.bufferedReader()?.use { it.readText() }.orEmpty()
            return code to body
        } finally {
            conn.disconnect()
        }
    }

    private fun report(text: String, ok: Boolean) {
        Log.i(TAG, text)
        _last.value = HubResult(Instant.now(), text, ok)
    }

    private companion object {
        const val TAG = "SentraGateway"
    }
}
