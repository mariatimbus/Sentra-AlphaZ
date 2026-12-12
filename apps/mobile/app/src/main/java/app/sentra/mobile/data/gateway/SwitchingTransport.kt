package app.sentra.mobile.data.gateway

import app.sentra.mobile.data.model.ChatMessage
import app.sentra.mobile.data.transport.MessageTransport
import app.sentra.mobile.data.transport.SendOutcome

/** Alege la fiecare trimitere transportul din Setări: BLE prin gateway sau Wi-Fi direct la hub. */
class SwitchingTransport(
    private val settings: GatewaySettings,
    private val ble: MessageTransport,
    private val wifi: MessageTransport,
) : MessageTransport {
    override suspend fun send(message: ChatMessage): SendOutcome = when (settings.load().mode) {
        TransportMode.BLE -> ble.send(message)
        TransportMode.WIFI -> wifi.send(message)
    }

    override suspend fun sendBatch(messages: List<ChatMessage>): Map<String, SendOutcome> = when (settings.load().mode) {
        TransportMode.BLE -> ble.sendBatch(messages)
        TransportMode.WIFI -> wifi.sendBatch(messages)
    }
}
