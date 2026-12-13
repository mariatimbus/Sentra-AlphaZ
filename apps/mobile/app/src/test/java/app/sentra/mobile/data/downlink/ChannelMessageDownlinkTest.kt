package app.sentra.mobile.data.downlink

import app.sentra.mobile.data.ChatRepository
import app.sentra.mobile.data.IncidentRepository
import app.sentra.mobile.data.db.MessageDao
import app.sentra.mobile.data.db.MessageEntity
import app.sentra.mobile.data.gateway.Envelope
import app.sentra.mobile.data.gateway.HubKey
import app.sentra.mobile.data.model.DeliveryState
import app.sentra.mobile.data.model.DemoData
import app.sentra.mobile.data.transport.MessageTransport
import app.sentra.mobile.data.transport.SendOutcome
import kotlinx.coroutines.flow.emptyFlow
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Instant

/** Date reale: un mesaj trimis din consola web pe #general, semnat de hub-ul de pe laptop (resources/downlink). */
class ChannelMessageDownlinkTest {
    private fun resource(name: String) = javaClass.classLoader!!.getResource("downlink/$name")!!.readText()
    private val record = JSONObject(resource("channel-message.json"))
    private val envelope = record.getJSONObject("envelope")
    private val hubKey = HubKey.parse(resource("live-hub-key.txt"))
    private val clock = FixedClock(Instant.parse(envelope.getString("created_at")).plusSeconds(1))
    private val ioana = DemoData.identities.first { it.id.endsWith("0301") }
    private val noTransport = object : MessageTransport {
        override suspend fun send(envelope: Envelope) = SendOutcome.Retry("no_path")
    }
    private val rows = mutableListOf<MessageEntity>()
    private val dao = object : MessageDao {
        override suspend fun insert(message: MessageEntity): Long =
            if (rows.any { it.eventId == message.eventId && it.id == message.id }) -1 else { rows += message; 1 }
        override suspend fun insertAll(messages: List<MessageEntity>) = messages.forEach { insert(it) }
        override suspend fun count() = rows.size
        override suspend fun get(eventId: String, id: String) = rows.firstOrNull { it.eventId == eventId && it.id == id }
        override fun observeEvent(eventId: String) = emptyFlow<List<MessageEntity>>()
        override fun observeChannel(eventId: String, channelId: String) = emptyFlow<List<MessageEntity>>()
        override fun observeDirect(eventId: String, me: String, peer: String) = emptyFlow<List<MessageEntity>>()
        override suspend fun dueOutbox(eventId: String, me: String, now: Instant, limit: Int) = emptyList<MessageEntity>()
        override suspend fun setState(eventId: String, id: String, state: DeliveryState, hubPersisted: Boolean, lastError: String?) = Unit
        override suspend fun scheduleRetry(eventId: String, id: String, attempts: Int, nextAttemptAt: Instant, lastError: String?) = Unit
        override suspend fun deleteFinishedBefore(eventId: String, cutoff: Instant) = 0
    }
    private val cursor = MemCursor()

    private fun processor(key: HubKey? = hubKey) = DownlinkProcessor(
        me = ioana, hubKey = { key },
        incidents = IncidentRepository(FakeIncidentDao(), noTransport, ioana, clock = clock),
        chat = ChatRepository(dao, noTransport, ioana, clock = clock),
        cursor = cursor, clock = clock,
    )

    /** Exact ce primește telefonul prin BLE: doar envelope-ul, cu seq din cadru. */
    private fun bleRecord() = JSONObject().put("seq", record.getLong("seq")).put("envelope", JSONObject(envelope.toString()))

    @Test fun webChannelMessageIsVerifiedAndStored() = runBlocking {
        val r = processor().process(bleRecord())
        assertEquals(DownlinkResult.Message, r)
        val m = rows.single().toModel()
        assertEquals(envelope.getString("message_id"), m.id)
        assertEquals(JSONObject(envelope.getString("payload")).getString("body"), m.body)
        assertEquals(DeliveryState.DELIVERED, m.deliveryState)
        assertEquals(record.getLong("seq"), cursor.value)
    }

    @Test fun cursorStaysPutWhenTheHubKeyIsMissing() = runBlocking {
        val r = processor(key = null).process(bleRecord())
        assertEquals(DownlinkResult.Ignored("no_hub_key"), r)
        assertTrue(r.retry)
        assertEquals(0L, cursor.value) // nu sărim mesajul: vine din nou după ce avem cheia
    }

    @Test fun cursorStaysPutWhenTheRecordIsBroken() = runBlocking {
        val r = processor().process(JSONObject().put("seq", 5).put("envelope", JSONObject().put("type", "message")))
        assertTrue(r.retry)
        assertEquals(0L, cursor.value)
    }

    @Test fun doneFrameDoesNotSkipAnEnvelopeThatWaitsForTheKey() = runBlocking {
        var key: HubKey? = null
        val p = DownlinkProcessor(
            me = ioana, hubKey = { key },
            incidents = IncidentRepository(FakeIncidentDao(), noTransport, ioana, clock = clock),
            chat = ChatRepository(dao, noTransport, ioana, clock = clock),
            cursor = cursor, clock = clock,
        )
        val seq = record.getLong("seq")
        p.process(bleRecord())
        repeat(5) { assertEquals(DownlinkProcessor.Next.PULL_LATER, p.caughtUp(seq)) } // fără cheie nu sărim niciodată
        assertEquals(0L, cursor.value)
        key = hubKey // cheia sosește, gateway-ul retrimite
        assertEquals(DownlinkResult.Message, p.process(bleRecord()))
        assertEquals(DownlinkProcessor.Next.WAIT, p.caughtUp(seq))
        assertEquals(seq, cursor.value)
        assertEquals(1, rows.size)
    }

    @Test fun lostFramesAreAskedAgainThenTheMessageArrives() = runBlocking {
        val p = processor()
        val seq = record.getLong("seq")
        p.lost(seq)
        assertEquals(DownlinkProcessor.Next.PULL_LATER, p.caughtUp(seq)) // cere din nou de la cursor
        assertEquals(0L, cursor.value)
        assertEquals(DownlinkResult.Message, p.process(bleRecord(), advance = false))
        assertEquals(DownlinkProcessor.Next.WAIT, p.caughtUp(seq))
        assertEquals(seq, cursor.value)
    }

    @Test fun anEnvelopeThatNeverArrivesWholeIsSkippedAfterAFewTries() = runBlocking {
        val p = processor()
        repeat(3) { p.lost(41) }
        assertEquals(DownlinkProcessor.Next.WAIT, p.caughtUp(42)) // nu blochează pentru totdeauna ce vine după
        assertEquals(42L, cursor.value)
    }

    @Test fun laterMessagesDoNotMoveTheCursorPastAnEarlierFailure() = runBlocking {
        val p = processor()
        val seq = record.getLong("seq")
        p.lost(seq - 1)
        assertEquals(DownlinkResult.Message, p.process(bleRecord())) // salvat, dar cursorul rămâne înainte de seq-1
        assertEquals(0L, cursor.value)
        assertEquals(DownlinkProcessor.Next.PULL_LATER, p.caughtUp(seq))
    }

    @Test fun bleEnvelopeIsAcknowledgedOnlyByTheDoneFrameAfterItIsSaved() = runBlocking {
        val p = processor()
        val seq = record.getLong("seq")
        assertEquals(DownlinkResult.Message, p.process(bleRecord(), advance = false))
        assertEquals(1, rows.size) // salvat înainte de confirmare
        assertEquals(0L, cursor.value) // încă neconfirmat: un push poate începe după o gaură
        assertEquals(DownlinkProcessor.Next.WAIT, p.caughtUp(seq, from = 0, more = false))
        assertEquals(seq, cursor.value)
    }

    @Test fun batchThatStartsAfterAGapDoesNotMoveTheCursor() = runBlocking {
        cursor.value = 100
        val p = processor()
        // push de la gateway pentru (150, 160]: telefonul are doar până la 100, deci 101..150 lipsesc
        assertEquals(DownlinkProcessor.Next.PULL_NOW, p.caughtUp(160, from = 150, more = false))
        assertEquals(100L, cursor.value)
        // răspunsul la cererea lui, de la 100: confirmă
        assertEquals(DownlinkProcessor.Next.WAIT, p.caughtUp(160, from = 100, more = false))
        assertEquals(160L, cursor.value)
    }

    @Test fun moreAfterTheBatchMeansPullAgainRightAway() = runBlocking {
        val p = processor()
        assertEquals(DownlinkProcessor.Next.PULL_NOW, p.caughtUp(20, from = 0, more = true))
        assertEquals(20L, cursor.value) // lotul (0, 20] e complet; restul vine la cererea următoare
    }

    @Test fun oldGatewayDoneFrameStillWorks() = runBlocking {
        assertEquals(DownlinkProcessor.Next.WAIT, processor().caughtUp(7))
        assertEquals(7L, cursor.value)
    }

    @Test fun forgedMessageIsNeverStoredAndIsSkippedAfterAFewTries() = runBlocking {
        val bad = bleRecord()
        bad.getJSONObject("envelope").put("payload", "{\"body\":\"forged\"}")
        val p = processor()
        val seq = record.getLong("seq")
        repeat(2) {
            assertEquals(DownlinkResult.Ignored("bad_hub_signature"), p.process(bad, advance = false))
            assertEquals(DownlinkProcessor.Next.PULL_LATER, p.caughtUp(seq)) // poate fi doar stricat pe drum: încă o dată
        }
        assertEquals(DownlinkResult.Ignored("bad_hub_signature"), p.process(bad, advance = false))
        assertEquals(DownlinkProcessor.Next.WAIT, p.caughtUp(seq)) // a treia oară: sărit, ca să nu blocheze
        assertTrue(rows.isEmpty()) // niciodată salvat fără semnătura hub-ului
        assertEquals(seq, cursor.value)
    }

    /** Ce s-a văzut pe A56: cadre de 514 octeți tăiate de Android la 512, deci 2 octeți lipsă din semnătură. */
    @Test fun envelopeCutAtTheFrameBoundaryIsAskedAgainNotAcknowledged() = runBlocking {
        val whole = envelope.toString()
        val cut = whole.substring(0, 506) + whole.substring(508)
        val p = processor()
        val seq = record.getLong("seq")
        val r = runCatching { JSONObject(cut) }.getOrNull()?.let { p.process(JSONObject().put("seq", seq).put("envelope", it), advance = false) }
            ?: run { p.lost(seq); null }
        assertTrue(r == null || r.retry)
        assertEquals(DownlinkProcessor.Next.PULL_LATER, p.caughtUp(seq))
        assertEquals(0L, cursor.value)
        assertEquals(DownlinkResult.Message, p.process(bleRecord(), advance = false)) // retrimis întreg
        assertEquals(DownlinkProcessor.Next.WAIT, p.caughtUp(seq))
        assertEquals(1, rows.size)
    }
}
