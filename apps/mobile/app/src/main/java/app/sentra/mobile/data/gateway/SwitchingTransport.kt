package app.sentra.mobile.data.gateway

import app.sentra.mobile.data.transport.MessageTransport
import app.sentra.mobile.data.transport.SendOutcome

/** Alege la fiecare trimitere transportul din Setări: BLE prin gateway sau Wi-Fi direct la hub. */
class SwitchingTransport(
    private val settings: GatewaySettings,
    private val ble: MessageTransport,
    private val wifi: MessageTransport,
) : MessageTransport {
    override suspend fun send(envelope: Envelope): SendOutcome = when (settings.load().mode) {
        TransportMode.BLE -> ble.send(envelope)
        TransportMode.WIFI -> wifi.send(envelope)
    }

    override suspend fun sendBatch(envelopes: List<Envelope>): Map<String, SendOutcome> = when (settings.load().mode) {
        TransportMode.BLE -> ble.sendBatch(envelopes)
        TransportMode.WIFI -> wifi.sendBatch(envelopes)
    }
}
