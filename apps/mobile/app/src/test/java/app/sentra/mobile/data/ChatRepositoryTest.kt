package app.sentra.mobile.data

import app.sentra.mobile.data.db.MessageDao
import app.sentra.mobile.data.db.MessageEntity
import app.sentra.mobile.data.gateway.Envelope
import app.sentra.mobile.data.model.ConversationRef
import app.sentra.mobile.data.model.DeliveryState
import app.sentra.mobile.data.model.DemoData
import app.sentra.mobile.data.model.Priority
import app.sentra.mobile.data.transport.MessageTransport
import app.sentra.mobile.data.transport.SendOutcome
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.async
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.yield
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.json.JSONObject
import org.junit.Test
import java.time.Clock
import java.time.Duration
import java.time.Instant
import java.time.ZoneId
import java.time.ZoneOffset

/** DAO în memorie care imită interogările Room folosite de repository. */
private class FakeDao : MessageDao {
    val rows = MutableStateFlow<List<MessageEntity>>(emptyList())

    override suspend fun insert(message: MessageEntity): Long {
        if (rows.value.any { it.eventId == message.eventId && it.id == message.id }) return -1
        rows.value = rows.value + message
        return rows.value.size.toLong()
    }

    override suspend fun insertAll(messages: List<MessageEntity>) = messages.forEach { insert(it) }

    override suspend fun count() = rows.value.size

    override suspend fun get(eventId: String, id: String) = rows.value.firstOrNull { it.eventId == eventId && it.id == id }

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

    override suspend fun dueOutbox(eventId: String, me: String, now: Instant, limit: Int) =
        rows.value.filter {
            it.eventId == eventId && it.senderId == me && it.deliveryState == DeliveryState.QUEUED && !it.nextAttemptAt.isAfter(now)
        }.sortedWith(compareBy({ it.priority.rank }, { it.createdAt })).take(limit)

    override suspend fun setState(eventId: String, id: String, state: DeliveryState, hubPersisted: Boolean, lastError: String?) =
        update(eventId, id) { it.copy(deliveryState = state, hubPersisted = it.hubPersisted || hubPersisted, lastError = lastError) }

    override suspend fun scheduleRetry(eventId: String, id: String, attempts: Int, nextAttemptAt: Instant, lastError: String?) =
        update(eventId, id) {
            if (it.deliveryState == DeliveryState.QUEUED) it.copy(attempts = attempts, nextAttemptAt = nextAttemptAt, lastError = lastError) else it
        }

    override suspend fun deleteFinishedBefore(eventId: String, cutoff: Instant): Int {
        val finished = setOf(DeliveryState.DELIVERED, DeliveryState.READ, DeliveryState.EXPIRED, DeliveryState.FAILED)
        val before = rows.value.size
        rows.value = rows.value.filterNot { it.eventId == eventId && it.createdAt.isBefore(cutoff) && it.deliveryState in finished }
        return before - rows.value.size
    }

    private fun update(eventId: String, id: String, f: (MessageEntity) -> MessageEntity) {
        rows.value = rows.value.map { if (it.eventId == eventId && it.id == id) f(it) else it }
    }

    fun byBody(body: String) = rows.value.single { it.body == body }
}

/** Transport fals: reține envelope-urile; `sent` le expune ca (id, body) pentru aserțiuni. */
private class FakeTransport(var outcome: (Envelope) -> SendOutcome) : MessageTransport {
    data class Sent(val id: String, val body: String)
    val sent = mutableListOf<Sent>()
    var gate: CompletableDeferred<Unit>? = null
    override suspend fun send(envelope: Envelope): SendOutcome {
        sent += Sent(envelope.messageId, JSONObject(envelope.payload).getString("body"))
        gate?.await()
        return outcome(envelope)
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
    private val transport = FakeTransport { SendOutcome.Retry("no_path") }
    private val me = DemoData.identities.first()
    private val repo = ChatRepository(dao, transport, me, clock = clock)
    private val medical = ConversationRef.ChannelRef(DemoData.channels.first { it.name == "Medical" }.id)
    private val supervisorId = DemoData.contactsFor(me).first { it.displayName.endsWith("Sup") }.id

    @Test fun sendWithoutPathStaysQueuedWithBackoff() = runBlocking {
        val m = repo.send(medical, "  test  ", Priority.URGENT)
        val stored = dao.rows.value.single()
        assertEquals(DeliveryState.QUEUED, stored.deliveryState)
        assertEquals("test", stored.body)
        assertEquals(m.channelId, stored.channelId)
        assertNull(stored.recipientId)
        assertEquals(start.plus(Duration.ofMinutes(15)), stored.expiresAt)
        assertEquals(1, stored.attempts)
        assertEquals(start.plusSeconds(5), stored.nextAttemptAt)
        assertEquals("no_path", stored.lastError)
    }

    @Test fun relayIsNotDeliveryAndHubFlagIsKept() = runBlocking {
        transport.outcome = { SendOutcome.Relayed(hubPersisted = true) }
        repo.send(medical, "x", Priority.NORMAL)
        val stored = dao.rows.value.single()
        assertEquals(DeliveryState.RELAYED, stored.deliveryState)
        assertTrue(stored.hubPersisted)
    }

    @Test fun permanentRejectionFailsWithReason() = runBlocking {
        transport.outcome = { SendOutcome.Rejected("unknown_channel") }
        repo.send(medical, "x", Priority.NORMAL)
        val stored = dao.rows.value.single()
        assertEquals(DeliveryState.FAILED, stored.deliveryState)
        assertEquals("unknown_channel", stored.lastError)
    }

    @Test fun retryWaitsForBackoffThenGrowsDelay() = runBlocking {
        repo.send(medical, "x", Priority.NORMAL) // încercarea 1 → următoarea la +5 s
        transport.sent.clear()

        clock.now = start.plusSeconds(4)
        assertEquals(0, repo.flushOutbox())
        clock.now = start.plusSeconds(5)
        assertEquals(1, repo.flushOutbox())
        val stored = dao.rows.value.single()
        assertEquals(2, stored.attempts)
        assertEquals(start.plusSeconds(5 + 10), stored.nextAttemptAt)
        assertEquals(1, transport.sent.size)
    }

    @Test fun pendingWorkSurvivesRestart() = runBlocking {
        repo.send(medical, "rămas după restart", Priority.NORMAL)
        // „Restart”: un repository nou peste aceeași bază, cu un transport care acum merge.
        val online = FakeTransport { SendOutcome.Relayed(hubPersisted = true) }
        val afterRestart = ChatRepository(dao, online, me, clock = clock)
        clock.now = start.plusSeconds(5)
        assertEquals(1, afterRestart.flushOutbox())
        assertEquals(DeliveryState.RELAYED, dao.byBody("rămas după restart").deliveryState)
        assertEquals(dao.byBody("rămas după restart").id, online.sent.single().id) // același ID la reîncercare
    }

    @Test fun concurrentFlushesDoNotSendTheSameMessageTwice() = runBlocking {
        repo.send(medical, "x", Priority.NORMAL)
        transport.sent.clear()
        clock.now = start.plusSeconds(5)
        transport.gate = CompletableDeferred()
        transport.outcome = { SendOutcome.Relayed(hubPersisted = true) }

        val a = async { repo.flushOutbox() }
        yield() // a e acum în transport, cu mesajul „în zbor”
        val b = async { repo.flushOutbox() }
        yield()
        transport.gate!!.complete(Unit)
        a.await(); b.await()

        assertEquals(1, transport.sent.size)
        assertEquals(DeliveryState.RELAYED, dao.rows.value.single().deliveryState)
    }

    @Test fun outboxIsScopedToEventAndSender() = runBlocking {
        val otherEvent = ChatRepository(dao, transport, me, eventId = "00000000-0000-0000-0000-00000000ffff", clock = clock)
        otherEvent.send(medical, "alt eveniment", Priority.NORMAL)
        val otherSender = ChatRepository(dao, transport, DemoData.identities[1], clock = clock)
        otherSender.send(medical, "alt expeditor", Priority.NORMAL)
        transport.sent.clear()

        clock.now = start.plusSeconds(5)
        assertEquals(0, repo.flushOutbox())
        assertTrue(transport.sent.isEmpty())
    }

    @Test fun statesOnlyMoveForward() = runBlocking {
        transport.outcome = { SendOutcome.Relayed(hubPersisted = true) }
        val m = repo.send(medical, "x", Priority.NORMAL)
        assertTrue(repo.markState(m.id, DeliveryState.DELIVERED))
        assertFalse(repo.markState(m.id, DeliveryState.RELAYED)) // fără regres
        assertFalse(repo.markState(m.id, DeliveryState.QUEUED))
        assertEquals(DeliveryState.DELIVERED, dao.rows.value.single().deliveryState)
    }

    @Test fun failedAndExpiredDoNotRevive() = runBlocking {
        transport.outcome = { SendOutcome.Rejected("bad_body") }
        val m = repo.send(medical, "x", Priority.NORMAL)
        assertFalse(repo.markState(m.id, DeliveryState.RELAYED))
        assertFalse(repo.markState(m.id, DeliveryState.DELIVERED))
        assertEquals(DeliveryState.FAILED, dao.rows.value.single().deliveryState)
    }

    @Test fun expiredPendingIsMarkedNotSent() = runBlocking {
        repo.send(medical, "urgent", Priority.URGENT) // expiră la +15 min
        transport.sent.clear()
        clock.now = start.plus(Duration.ofMinutes(16))
        repo.flushOutbox()
        assertTrue(transport.sent.isEmpty())
        assertEquals(DeliveryState.EXPIRED, dao.byBody("urgent").deliveryState)
    }

    @Test fun flushSendsHighestPriorityFirst() = runBlocking {
        repo.send(medical, "normal", Priority.NORMAL)
        repo.send(medical, "critic", Priority.CRITICAL)
        repo.send(medical, "scăzut", Priority.LOW)
        transport.sent.clear()
        clock.now = start.plusSeconds(5)
        transport.outcome = { SendOutcome.Relayed(hubPersisted = true) }
        repo.flushOutbox()
        assertEquals(listOf("critic", "normal", "scăzut"), transport.sent.map { it.body })
    }

    @Test fun duplicateAndConflictingReceiveAreDistinguished() = runBlocking {
        val incoming = DemoData.seedMessages(start).first()
        assertEquals(ReceiveResult.NEW, repo.receive(incoming))
        assertEquals(ReceiveResult.DUPLICATE, repo.receive(incoming))
        assertEquals(ReceiveResult.CONFLICT, repo.receive(incoming.copy(body = "alt text, același ID")))
        assertEquals(incoming.body, dao.rows.value.single().body) // originalul rămâne
    }

    @Test fun retentionKeepsPendingMessages() = runBlocking {
        repo.send(medical, "în așteptare", Priority.NORMAL)
        transport.outcome = { SendOutcome.Rejected("bad_body") }
        repo.send(medical, "eșuat", Priority.NORMAL)
        clock.now = start.plus(ChatRepository.RETENTION).plusSeconds(1)
        assertEquals(1, repo.applyRetention())
        assertEquals(listOf("în așteptare"), dao.rows.value.map { it.body })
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

    @Test fun seedRunsOnlyOnce() = runBlocking {
        repo.seedIfEmpty()
        val n = dao.rows.value.size
        repo.seedIfEmpty()
        assertEquals(n, dao.rows.value.size)
    }
}
