package app.sentra.mobile.data.transport

import app.sentra.mobile.data.model.ChatMessage

enum class SendOutcome {
    /** Nu există cale; mesajul rămâne în coadă pentru store-and-forward. */
    NO_PATH,
    /** Predat unui vecin. Nu înseamnă livrat: livrarea cere ACK de la destinație. */
    RELAYED,
    FAILED,
}

/** Punctul unde se va conecta overlay-ul BLE (M1-03..M1-08). */
interface MessageTransport {
    suspend fun send(message: ChatMessage): SendOutcome
}

/** Transportul implicit până există BLE: nu pretinde nicio livrare. */
class NoPathTransport : MessageTransport {
    override suspend fun send(message: ChatMessage) = SendOutcome.NO_PATH
}
