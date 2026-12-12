package app.sentra.mobile.data

import app.sentra.mobile.data.db.MessageDao
import app.sentra.mobile.data.db.MessageEntity
import app.sentra.mobile.data.gateway.Envelope
import app.sentra.mobile.data.model.ChatMessage
import app.sentra.mobile.data.model.ConversationRef
import app.sentra.mobile.data.model.DeliveryState
import app.sentra.mobile.data.model.DemoData
import app.sentra.mobile.data.model.MAX_BODY_LENGTH
import app.sentra.mobile.data.model.Priority
import app.sentra.mobile.data.model.StaffMember
import app.sentra.mobile.data.model.canMoveTo
import app.sentra.mobile.data.model.defaultTtl
import app.sentra.mobile.data.model.retryDelay
import app.sentra.mobile.data.transport.MessageTransport
import app.sentra.mobile.data.transport.SendOutcome
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map
import java.time.Clock
import java.time.Duration
import java.util.UUID

/** Rezultatul primirii unui mesaj din mesh. */
enum class ReceiveResult {
    NEW,
    /** Același mesaj deja salvat: ignorat. */
    DUPLICATE,
    /** Același (event_id, id), dar alt conținut: păstrăm originalul și nu acceptăm copia. */
    CONFLICT,
}

class ChatRepository(
    private val dao: MessageDao,
    private val transport: MessageTransport,
    val me: StaffMember,
    private val eventId: String = DemoData.EVENT_ID,
    private val clock: Clock = Clock.systemUTC(),
) {
    /** Împiedică două trimiteri simultane ale aceluiași mesaj. */
    private val outbox = OutboxSender(transport)

    fun observeAll(): Flow<List<ChatMessage>> =
        dao.observeEvent(eventId).map { list -> list.map { it.toModel() } }

    fun observe(conversation: ConversationRef): Flow<List<ChatMessage>> {
        val source = when (conversation) {
            is ConversationRef.ChannelRef -> dao.observeChannel(eventId, conversation.channelId)
            is ConversationRef.Direct -> dao.observeDirect(eventId, me.id, conversation.peerId)
        }
        return source.map { list -> list.map { it.toModel() } }
    }

    /** Persistă mesajul ca `queued` (acceptare locală) înainte de orice trimitere, apoi încearcă transportul. */
    suspend fun send(conversation: ConversationRef, body: String, priority: Priority): ChatMessage {
        val text = body.trim()
        require(text.isNotEmpty() && text.length <= MAX_BODY_LENGTH) { "Mesajul trebuie să aibă 1–$MAX_BODY_LENGTH caractere." }
        val now = clock.instant()
        val message = ChatMessage(
            id = UUID.randomUUID().toString(),
            eventId = eventId,
            senderId = me.id,
            channelId = (conversation as? ConversationRef.ChannelRef)?.channelId,
            recipientId = (conversation as? ConversationRef.Direct)?.peerId,
            body = text,
            priority = priority,
            createdAt = now,
            expiresAt = now.plus(defaultTtl(priority)),
            deliveryState = DeliveryState.QUEUED,
        )
        dao.insert(MessageEntity.from(message))
        attempt(listOf(message))
        return message
    }

    /**
     * Trimite mesajele din coadă a căror reîncercare e scadentă, în ordinea priorității.
     * Rulează la pornirea aplicației (recuperare după restart) și periodic. Întoarce câte mesaje a încercat.
     */
    suspend fun flushOutbox(): Int {
        val now = clock.instant()
        val due = dao.dueOutbox(eventId, me.id, now, BATCH_LIMIT).map { it.toModel() }
        val (expired, live) = due.partition { now.isAfter(it.expiresAt) }
        expired.forEach { transition(it.id, DeliveryState.EXPIRED, lastError = "expired_before_send") }
        attempt(live)
        return live.size
    }

    /** Mesaj primit din mesh, deduplicat după (event_id, id), cu detectarea conflictelor de conținut. */
    suspend fun receive(message: ChatMessage): ReceiveResult {
        if (dao.insert(MessageEntity.from(message)) != -1L) return ReceiveResult.NEW
        val existing = dao.get(message.eventId, message.id)?.toModel() ?: return ReceiveResult.DUPLICATE
        return if (existing.sameContentAs(message)) ReceiveResult.DUPLICATE else ReceiveResult.CONFLICT
    }

    /**
     * Envelope de la hub, primit prin gateway (downlink). Păstrează doar mesajele de canal și DM-urile mele.
     * shortcut: semnătura ECDSA a hub-ului nu e verificată; verific-o cu cheia din /api/gateway/hub-key înainte de producție.
     */
    suspend fun receiveEnvelope(json: String): ReceiveResult? {
        val o = org.json.JSONObject(json)
        fun opt(k: String) = if (o.isNull(k)) null else o.getString(k).lowercase()
        if (o.optString("type") != "message" || opt("event_id") != eventId.lowercase()) return null
        val sender = opt("sender_id")!!
        val recipient = opt("recipient_id")
        if (recipient != null && recipient != me.id.lowercase() && sender != me.id.lowercase()) return null
        return receive(
            ChatMessage(
                id = opt("message_id")!!,
                eventId = eventId,
                senderId = sender,
                channelId = opt("channel_id"),
                recipientId = recipient,
                body = org.json.JSONObject(o.getString("payload")).getString("body"),
                priority = Priority.fromWire(o.getString("priority")),
                createdAt = java.time.Instant.parse(o.getString("created_at")),
                expiresAt = java.time.Instant.parse(o.getString("expires_at")),
                deliveryState = DeliveryState.DELIVERED,
                hubPersisted = true,
            ),
        )
    }

    /** Aplicat la ACK de la destinație (M1-08). Tranzițiile înapoi sunt ignorate. */
    suspend fun markState(messageId: String, state: DeliveryState): Boolean = transition(messageId, state)

    suspend fun seedIfEmpty() {
        if (dao.count() == 0) {
            dao.insertAll(DemoData.seedMessages(clock.instant()).map(MessageEntity::from))
        }
    }

    /** Păstrare: șterge mesajele încheiate mai vechi de RETENTION. Mesajele în așteptare nu se șterg. */
    suspend fun applyRetention(): Int = dao.deleteFinishedBefore(eventId, clock.instant().minus(RETENTION))

    private suspend fun attempt(messages: List<ChatMessage>) =
        outbox.send(messages, id = { it.id }, envelope = { Envelope.forChatMessage(it, keyId = "") }, onOutcome = ::apply)

    private suspend fun apply(message: ChatMessage, outcome: SendOutcome) {
        when (outcome) {
            is SendOutcome.Relayed -> transition(message.id, DeliveryState.RELAYED, hubPersisted = outcome.hubPersisted)
            is SendOutcome.Rejected -> transition(message.id, DeliveryState.FAILED, lastError = outcome.reason)
            is SendOutcome.Retry -> {
                val attempts = message.attempts + 1
                dao.scheduleRetry(eventId, message.id, attempts, clock.instant().plus(retryDelay(attempts)), outcome.reason)
            }
        }
    }

    /** Schimbă starea doar înainte (canMoveTo); întoarce false dacă tranziția nu e permisă. */
    private suspend fun transition(
        messageId: String,
        next: DeliveryState,
        hubPersisted: Boolean = false,
        lastError: String? = null,
    ): Boolean {
        val current = dao.get(eventId, messageId) ?: return false
        if (!current.deliveryState.canMoveTo(next)) return false
        dao.setState(eventId, messageId, next, hubPersisted, lastError)
        return true
    }

    companion object {
        /** gateway.md: cel mult 200 de envelope-uri per cerere. */
        const val BATCH_LIMIT = 200
        val RETENTION: Duration = Duration.ofDays(7)
    }
}
