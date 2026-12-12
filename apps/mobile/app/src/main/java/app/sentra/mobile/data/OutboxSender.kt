package app.sentra.mobile.data

import app.sentra.mobile.data.gateway.Envelope
import app.sentra.mobile.data.transport.MessageTransport
import app.sentra.mobile.data.transport.SendOutcome
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock

/**
 * Partea comună a cozilor (chat, rapoarte, SOS): un element e trimis o singură dată în paralel,
 * iar fiecare rezultat e legat de message_id-ul lui. Ce înseamnă rezultatul decide apelantul.
 */
class OutboxSender(private val transport: MessageTransport) {
    private val inFlight = mutableSetOf<String>()
    private val lock = Mutex()

    suspend fun <T> send(
        items: List<T>,
        id: (T) -> String,
        envelope: (T) -> Envelope,
        onOutcome: suspend (T, SendOutcome) -> Unit,
    ) {
        val claimed = lock.withLock { items.filter { inFlight.add(id(it)) } }
        if (claimed.isEmpty()) return
        try {
            val outcomes = runCatching { transport.sendBatch(claimed.map(envelope)) }.getOrElse { e ->
                claimed.associate { id(it) to SendOutcome.Retry("transport_error: ${e.message ?: e::class.simpleName}") }
            }
            for (item in claimed) onOutcome(item, outcomes[id(item)] ?: SendOutcome.Retry("no_result"))
        } finally {
            lock.withLock { claimed.forEach { inFlight.remove(id(it)) } }
        }
    }
}
