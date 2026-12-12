package app.sentra.mobile.data.transport

import app.sentra.mobile.data.gateway.HttpGatewayTransport
import app.sentra.mobile.data.model.DeliveryState
import app.sentra.mobile.data.model.canMoveTo
import app.sentra.mobile.data.model.retryDelay
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Duration

class OutcomeTest {
    @Test fun hubAnswersMapToOutcomes() {
        assertEquals(SendOutcome.Relayed(true), HubResults.outcome("accepted", null))
        assertEquals(SendOutcome.Relayed(true), HubResults.outcome("duplicate", null))
        assertEquals(SendOutcome.Rejected("unknown_channel"), HubResults.outcome("rejected", "unknown_channel"))
        assertEquals(SendOutcome.Rejected("expired"), HubResults.outcome("rejected", "expired"))
    }

    @Test fun configurationAndClockProblemsAreRetried() {
        // se repară fără a schimba mesajul: cheie corectată, ceas sincronizat
        assertEquals(SendOutcome.Retry("bad_authentication_tag"), HubResults.outcome("rejected", "bad_authentication_tag"))
        assertEquals(SendOutcome.Retry("unknown_key"), HubResults.outcome("rejected", "unknown_key"))
        assertEquals(SendOutcome.Retry("created_in_the_future"), HubResults.outcome("rejected", "created_in_the_future"))
        assertEquals(SendOutcome.Retry("something_new"), HubResults.outcome("rejected", "something_new"))
    }

    @Test fun gatewayQueueIsRelayButNotHubPersistence() {
        assertEquals(SendOutcome.Relayed(false), HubResults.outcome("queued", "hub_unreachable", viaGateway = true))
        assertEquals(SendOutcome.Retry("queued"), HubResults.outcome("queued", null, viaGateway = false))
    }

    @Test fun transientHttpCodes() {
        listOf(408, 429, 500, 502, 503).forEach { assertTrue("$it", HubResults.isTransientHttp(it)) }
        listOf(400, 401, 404, 413).forEach { assertFalse("$it", HubResults.isTransientHttp(it)) }
    }

    @Test fun resultsAreMatchedByMessageIdNotPosition() {
        val body = """{"results":[
            {"message_id":"BBBBBBBB-0000-0000-0000-000000000002","result":"rejected","reason":"bad_body"},
            {"message_id":"aaaaaaaa-0000-0000-0000-000000000001","result":"accepted","reason":null}
        ]}"""
        val a = "aaaaaaaa-0000-0000-0000-000000000001"
        val b = "bbbbbbbb-0000-0000-0000-000000000002"
        val c = "cccccccc-0000-0000-0000-000000000003" // fără rezultat în răspuns
        val out = HttpGatewayTransport.reconcile(body, listOf(a, b, c))
        assertEquals(SendOutcome.Relayed(true), out[a])
        assertEquals(SendOutcome.Rejected("bad_body"), out[b])
        assertEquals(SendOutcome.Retry("missing_result"), out[c])
    }

    @Test fun backoffDoublesAndIsCapped() {
        assertEquals(listOf(5L, 10L, 20L, 40L, 80L, 160L, 300L, 300L), (1..8).map { retryDelay(it).seconds })
        assertEquals(Duration.ofMinutes(5), retryDelay(50))
    }

    @Test fun deliveryStateTransitionsAreMonotonic() {
        assertTrue(DeliveryState.QUEUED.canMoveTo(DeliveryState.RELAYED))
        assertTrue(DeliveryState.RELAYED.canMoveTo(DeliveryState.DELIVERED))
        assertTrue(DeliveryState.DELIVERED.canMoveTo(DeliveryState.READ))
        assertFalse(DeliveryState.DELIVERED.canMoveTo(DeliveryState.RELAYED))
        assertFalse(DeliveryState.RELAYED.canMoveTo(DeliveryState.QUEUED))
        assertFalse(DeliveryState.FAILED.canMoveTo(DeliveryState.QUEUED))
        assertFalse(DeliveryState.EXPIRED.canMoveTo(DeliveryState.RELAYED))
        assertFalse(DeliveryState.QUEUED.canMoveTo(DeliveryState.QUEUED))
    }
}
