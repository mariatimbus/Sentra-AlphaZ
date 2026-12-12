package app.sentra.mobile.data

import app.sentra.mobile.data.db.MessageDao
import app.sentra.mobile.data.db.MessageEntity
import app.sentra.mobile.data.model.ChatMessage
import app.sentra.mobile.data.model.ConversationRef
import app.sentra.mobile.data.model.DeliveryState
import app.sentra.mobile.data.model.DemoData
import app.sentra.mobile.data.model.MAX_BODY_LENGTH
import app.sentra.mobile.data.model.Priority
import app.sentra.mobile.data.model.StaffMember
import app.sentra.mobile.data.model.defaultTtl
import app.sentra.mobile.data.transport.MessageTransport
import app.sentra.mobile.data.transport.SendOutcome
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map
import java.time.Clock
import java.util.UUID

class ChatRepository(
    private val dao: MessageDao,
    private val transport: MessageTransport,
    val me: StaffMember,
    private val eventId: String = DemoData.EVENT_ID,
    private val clock: Clock = Clock.systemUTC(),
) {
    fun observeAll(): Flow<List<ChatMessage>> =
        dao.observeEvent(eventId).map { list -> list.map { it.toModel() } }

    fun observe(conversation: ConversationRef): Flow<List<ChatMessage>> {
        val source = when (conversation) {
            is ConversationRef.ChannelRef -> dao.observeChannel(eventId, conversation.channelId)
            is ConversationRef.Direct -> dao.observeDirect(eventId, me.id, conversation.peerId)
        }
        return source.map { list -> list.map { it.toModel() } }
    }

    /** Persistă mesajul ca `queued` înainte de orice trimitere, apoi încearcă transportul. */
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
        attempt(message)
        return message
    }

    /** Reîncearcă coada în ordinea priorității (apelat când apare o cale nouă). */
    suspend fun flushOutbox() {
        val now = clock.instant()
        for (entity in dao.outbox(me.id)) {
            val message = entity.toModel()
            if (now.isAfter(message.expiresAt)) {
                dao.updateState(eventId, message.id, DeliveryState.EXPIRED)
            } else {
                attempt(message)
            }
        }
    }

    /** Mesaj primit din mesh. Întoarce false dacă era duplicat. */
    suspend fun receive(message: ChatMessage): Boolean =
        dao.insert(MessageEntity.from(message)) != -1L

    /** Aplicat la ACK de la destinație (M1-08). */
    suspend fun markState(messageId: String, state: DeliveryState) =
        dao.updateState(eventId, messageId, state)

    suspend fun seedIfEmpty() {
        if (dao.count() == 0) {
            dao.insertAll(DemoData.seedMessages(clock.instant()).map(MessageEntity::from))
        }
    }

    private suspend fun attempt(message: ChatMessage) {
        when (transport.send(message)) {
            SendOutcome.NO_PATH -> Unit // rămâne queued
            SendOutcome.RELAYED -> dao.updateState(eventId, message.id, DeliveryState.RELAYED)
            SendOutcome.FAILED -> dao.updateState(eventId, message.id, DeliveryState.FAILED)
        }
    }
}
