package app.sentra.mobile.data.gateway

import app.sentra.mobile.data.model.ChatMessage
import app.sentra.mobile.data.transport.HubResults
import app.sentra.mobile.data.transport.MessageTransport
import app.sentra.mobile.data.transport.SendOutcome
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.time.Instant

/**
 * Etapa 2: telefonul trimite envelope-uri semnate direct la hub prin Wi-Fi, fără gateway.
 * Același format merge prin BLE către gateway (BleGatewayTransport).
 */
class HttpGatewayTransport(
    private val settings: GatewaySettings,
    private val gatewayId: String,
    private val status: GatewayStatus,
) : MessageTransport {

    override suspend fun send(message: ChatMessage): SendOutcome =
        sendBatch(listOf(message))[message.id] ?: SendOutcome.Retry("no_result")

    /** Trimite în loturi de cel mult 200 (gateway.md) și leagă fiecare rezultat de message_id-ul lui. */
    override suspend fun sendBatch(messages: List<ChatMessage>): Map<String, SendOutcome> {
        if (messages.isEmpty()) return emptyMap()
        val config = settings.load()
        val signer = settings.signer()
        if (config.hubUrl.isBlank() || !config.hasKey || signer == null) {
            return messages.associate { it.id to SendOutcome.Retry("not_configured") }
        }
        val outcomes = mutableMapOf<String, SendOutcome>()
        for (chunk in messages.chunked(MAX_BATCH)) {
            val envelopes = chunk.map { Envelope.forChatMessage(it, config.keyId).signedWith(signer) }
            outcomes += postChunk(config.hubUrl, envelopes)
        }
        report(summary(outcomes.values), ok = outcomes.values.none { it !is SendOutcome.Relayed })
        return outcomes
    }

    private suspend fun postChunk(hubUrl: String, envelopes: List<Envelope>): Map<String, SendOutcome> {
        val ids = envelopes.map { it.messageId }
        val (code, body) = try {
            withContext(Dispatchers.IO) { post("$hubUrl/api/gateway/envelopes", Envelope.batchJson(gatewayId, envelopes)) }
        } catch (e: IOException) {
            return ids.associateWith { SendOutcome.Retry("hub_unreachable") }
        }
        return when {
            code in 200..299 -> runCatching { reconcile(body, ids) }
                .getOrElse { ids.associateWith { SendOutcome.Retry("bad_response") } }
            HubResults.isTransientHttp(code) -> ids.associateWith { SendOutcome.Retry("http_$code") }
            // Un 4xx pe un lot poate veni de la un singur envelope: retrimitem individual ca să nu-i pedepsim pe ceilalți.
            envelopes.size > 1 -> envelopes.flatMap { postChunk(hubUrl, listOf(it)).entries }.associate { it.key to it.value }
            else -> ids.associateWith { SendOutcome.Rejected("http_$code") }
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
        }.also { status.report(it.text, it.ok) }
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

    private fun report(text: String, ok: Boolean) = status.report(text, ok)

    companion object {
        const val MAX_BATCH = 200

        /**
         * Potrivește răspunsul hub-ului ({"results":[{"message_id","result","reason"}]}) cu mesajele trimise, după message_id.
         * Un mesaj fără rezultat rămâne de reîncercat (nu presupunem nimic despre el).
         */
        fun reconcile(body: String, sentIds: List<String>): Map<String, SendOutcome> {
            val results = JSONObject(body).getJSONArray("results")
            val byId = HashMap<String, SendOutcome>()
            for (i in 0 until results.length()) {
                val r = results.getJSONObject(i)
                val reason = if (r.isNull("reason")) null else r.getString("reason")
                byId[r.getString("message_id").lowercase()] = HubResults.outcome(r.getString("result"), reason)
            }
            return sentIds.associateWith { byId[it.lowercase()] ?: SendOutcome.Retry("missing_result") }
        }

        fun summary(outcomes: Collection<SendOutcome>): String {
            val relayed = outcomes.count { it is SendOutcome.Relayed }
            val rejected = outcomes.filterIsInstance<SendOutcome.Rejected>()
            val retry = outcomes.filterIsInstance<SendOutcome.Retry>()
            return buildList {
                if (relayed > 0) add("$relayed acceptat(e) de hub")
                if (rejected.isNotEmpty()) add("${rejected.size} respins(e): ${rejected.map { it.reason }.distinct().joinToString()}")
                if (retry.isNotEmpty()) add("${retry.size} de reîncercat: ${retry.map { it.reason }.distinct().joinToString()}")
            }.joinToString(" · ")
        }
    }
}
