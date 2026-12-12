package app.sentra.mobile.data.transport

import app.sentra.mobile.data.gateway.Envelope

/** Rezultatul unei încercări de trimitere, după ce transportul a interpretat răspunsul hub-ului sau gateway-ului. */
sealed interface SendOutcome {
    /**
     * Predat mai departe. Nu înseamnă livrat destinatarului: asta cere ACK de la destinație.
     * hubPersisted = hub-ul a răspuns accepted/duplicate (direct sau prin gateway); false = doar un releu/gateway îl are.
     */
    data class Relayed(val hubPersisted: Boolean) : SendOutcome

    /** Respins definitiv: reîncercarea aceluiași envelope nu poate reuși. Mesajul devine FAILED. */
    data class Rejected(val reason: String) : SendOutcome

    /** Eșec trecător (fără cale, hub oprit, configurare de corectat): mesajul rămâne în coadă, cu backoff. */
    data class Retry(val reason: String) : SendOutcome
}

/**
 * Duce envelope-uri (gateway.md) mai departe: mesaje de chat, rapoarte de incident, SOS.
 * Envelope-urile vin nesemnate (key_id gol); transportul pune key_id-ul și semnătura din Setări.
 */
interface MessageTransport {
    suspend fun send(envelope: Envelope): SendOutcome

    /** Rezultatul e legat de fiecare message_id, nu de poziție. Implicit: unul câte unul. */
    suspend fun sendBatch(envelopes: List<Envelope>): Map<String, SendOutcome> =
        envelopes.associate { it.messageId to send(it) }
}

/** Transportul folosit când nu există niciun drum: nu pretinde nicio livrare. */
class NoPathTransport : MessageTransport {
    override suspend fun send(envelope: Envelope) = SendOutcome.Retry("no_path")
}

/**
 * Interpretează răspunsul per envelope de la hub (shared/protocols/gateway.md) și de la gateway-ul BLE.
 *
 * Motivele de respingere sunt împărțite așa:
 * - legate de conținutul mesajului (nu se repară prin reîncercare) → Rejected;
 * - legate de configurare sau de ceas (cheie greșită, ceas decalat), care se pot corecta fără să schimbe mesajul → Retry.
 * Un motiv necunoscut e tratat ca trecător, ca să nu pierdem un mesaj din cauza unui răspuns nou.
 */
object HubResults {
    private val PERMANENT = setOf(
        "expired", "bad_body", "bad_priority", "unknown_type", "invalid_payload", "unknown_channel",
        "unknown_event", "unknown_sender", "unknown_message", "need_exactly_one_of_channel_or_recipient",
        "timestamps_must_be_utc_z", "unsupported_protocol_version", "report_needs_category_and_description",
        "incident_rejected", "bad_json", "bad_frame",
        // incident_ack (gateway.md v0.2): decizia nu mai poate fi aplicată așa cum a fost luată
        "version_conflict", "invalid_transition", "forbidden", "unknown_incident", "incident_ack_rejected",
    )

    fun isPermanent(reason: String?): Boolean = reason != null && reason in PERMANENT

    /** result = accepted | duplicate | rejected | queued (doar gateway BLE). */
    fun outcome(result: String, reason: String?, viaGateway: Boolean = false): SendOutcome = when (result) {
        "accepted", "duplicate" -> SendOutcome.Relayed(hubPersisted = true)
        "queued" -> if (viaGateway) SendOutcome.Relayed(hubPersisted = false) else SendOutcome.Retry("queued")
        "rejected" -> if (reason != null && isPermanent(reason)) SendOutcome.Rejected(reason) else SendOutcome.Retry(reason ?: "rejected")
        else -> SendOutcome.Retry("unknown_result:$result")
    }

    /** HTTP non-2xx: 408, 429 și 5xx sunt trecătoare; restul 4xx înseamnă că cererea în sine e greșită. */
    fun isTransientHttp(code: Int): Boolean = code == 408 || code == 429 || code >= 500
}
