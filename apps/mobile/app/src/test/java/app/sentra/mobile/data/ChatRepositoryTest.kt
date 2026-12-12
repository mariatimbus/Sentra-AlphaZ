package app.sentra.mobile.data

import app.sentra.mobile.data.db.MessageDao
import app.sentra.mobile.data.db.MessageEntity
import app.sentra.mobile.data.model.ChatMessage
import app.sentra.mobile.data.model.ConversationRef
import app.sentra.mobile.data.model.DeliveryState
import app.sentra.mobile.data.model.DemoData
import app.sentra.mobile.data.model.Priority
import app.sentra.mobile.data.transport.MessageTransport
import app.sentra.mobile.data.transport.SendOutcome
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Clock
import java.time.Duration
import java.time.Instant
import java.time.ZoneId
import java.time.ZoneOffset

/** DAO în memorie care imită semantica Room folosită de repository (IGNORE la duplicat). */
private class FakeDao : MessageDao {
    val rows = MutableStateFlow<List<MessageEntity>>(emptyList())

    override suspend fun insert(message: MessageEntity): Long {
        if (rows.value.any { it.eventId == message.eventId && it.id == message.id }) return -1
        rows.value = rows.value + message
        return rows.value.size.toLong()
    }

    override suspend fun insertAll(messages: List<MessageEntity>) = messages.forEach { insert(it) }

    override suspend fun count() = rows.value.size

    override fun observeEvent(eventId: String): Flow<List<MessageEntity>> =
        rows.map { list -> list.filter { it.eventId == eventId }.sortedBy { it.createdAt } }

    override fun observeChannel(eventId: String, channelId: String) =
        observeEvent(eventId).map { list -> list.filter { it.channelId == channelId } }

    override fun observeDirect(eventId: String, me: String, peer: String) =
        observeEvent(eventId).map { list ->
            list.filter {
                it.channelId == null &&
                    ((it.senderId == me && it.recipientId == peer) || (it.senderId == peer && it.recipientId == me))
            }
        }

    override suspend fun outbox(me: String) =
        rows.value.filter { it.senderId == me && it.deliveryState == DeliveryState.QUEUED }
            .sortedWith(compareBy({ it.priority.rank }, { it.createdAt }))

    override suspend fun updateState(eventId: String, id: String, state: DeliveryState) {
        rows.value = rows.value.map { if (it.eventId == eventId && it.id == id) it.copy(deliveryState = state) else it }
    }
}

private class FakeTransport(var outcome: SendOutcome) : MessageTransport {
    val sent = mutableListOf<ChatMessage>()
    override suspend fun send(message: ChatMessage): SendOutcome {
        sent += message
        return outcome
    }
}

private class MutableClock(var now: Instant) : Clock() {
    override fun instant() = now
    override fun getZone(): ZoneId = ZoneOffset.UTC
    override fun withZone(zone: ZoneId?) = this
}

class ChatRepositoryTest {
    private val start = Instant.parse("2026-12-12T10:00:00Z")
    private val clock = MutableClock(start)
    private val dao = FakeDao()
    private val transport = FakeTransport(SendOutcome.NO_PATH)
    private val me = DemoData.identities.first()
    private val repo = ChatRepository(dao, transport, me, clock = clock)
    private val medical = ConversationRef.ChannelRef(DemoData.channels.first { it.name == "Medical" }.id)
    private val supervisorId = DemoData.contactsFor(me).first { it.displayName.endsWith("Sup") }.id

    @Test fun sendWithoutPathStaysQueued() = runBlocking {
        val m = repo.send(medical, "  test  ", Priority.URGENT)
        val stored = dao.rows.value.single()
        assertEquals(DeliveryState.QUEUED, stored.deliveryState)
        assertEquals("test", stored.body)
        assertEquals(m.channelId, stored.channelId)
        assertNull(stored.recipientId)
        assertEquals(start.plus(Duration.ofMinutes(15)), stored.expiresAt)
        assertEquals(1, transport.sent.size)
    }

    @Test fun relayIsNotDelivery() = runBlocking {
        transport.outcome = SendOutcome.RELAYED
        repo.send(medical, "x", Priority.NORMAL)
        assertEquals(DeliveryState.RELAYED, dao.rows.value.single().deliveryState)
    }

    @Test fun transportFailureIsVisible() = runBlocking {
        transport.outcome = SendOutcome.FAILED
        repo.send(medical, "x", Priority.NORMAL)
        assertEquals(DeliveryState.FAILED, dao.rows.value.single().deliveryState)
    }

    @Test fun directMessageHasRecipientAndNoChannel() = runBlocking {
        repo.send(ConversationRef.Direct(supervisorId), "salut", Priority.NORMAL)
        val stored = dao.rows.value.single()
        assertNull(stored.channelId)
        assertEquals(supervisorId, stored.recipientId)
        assertEquals(1, repo.observe(ConversationRef.Direct(supervisorId)).first().size)
        assertTrue(repo.observe(medical).first().isEmpty())
    }

    @Test fun blankOrTooLongBodyIsRejected() = runBlocking {
        assertTrue(runCatching { repo.send(medical, "   ", Priority.NORMAL) }.isFailure)
        assertTrue(runCatching { repo.send(medical, "a".repeat(2001), Priority.NORMAL) }.isFailure)
        assertTrue(dao.rows.value.isEmpty())
    }

    @Test fun duplicateReceiveIsIgnored() = runBlocking {
        val incoming = DemoData.seedMessages(start).first()
        assertTrue(repo.receive(incoming))
        assertFalse(repo.receive(incoming))
        assertEquals(1, dao.rows.value.size)
    }

    @Test fun flushSendsHighestPriorityFirstAndExpiresOld() = runBlocking {
        repo.send(medical, "normal", Priority.NORMAL)        // expiră la +60 min
        repo.send(medical, "urgent", Priority.URGENT)        // expiră la +15 min
        repo.send(medical, "critic", Priority.CRITICAL)      // expiră la +30 min
        transport.sent.clear()

        clock.now = start.plus(Duration.ofMinutes(20))
        transport.outcome = SendOutcome.RELAYED
        repo.flushOutbox()

        assertEquals(listOf("critic", "normal"), transport.sent.map { it.body })
        val byBody = dao.rows.value.associateBy { it.body }
        assertEquals(DeliveryState.EXPIRED, byBody.getValue("urgent").deliveryState)
        assertEquals(DeliveryState.RELAYED, byBody.getValue("critic").deliveryState)
    }

    @Test fun seedRunsOnlyOnce() = runBlocking {
        repo.seedIfEmpty()
        val n = dao.rows.value.size
        repo.seedIfEmpty()
        assertEquals(n, dao.rows.value.size)
    }
}
