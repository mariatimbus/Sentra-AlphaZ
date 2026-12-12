package app.sentra.mobile.data.gateway

import app.sentra.mobile.data.model.ChatMessage
import app.sentra.mobile.data.model.Report
import app.sentra.mobile.data.model.ReportType
import java.time.Instant
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter

/**
 * Plicul trimis la hub, conform shared/protocols/gateway.md (protocol_version 1).
 * Câmpurile text (timpi, prioritate, payload) se trimit exact cum au fost semnate.
 */
data class Envelope(
    val messageId: String,
    val eventId: String,
    val senderId: String,
    val recipientId: String?,
    val channelId: String?,
    val type: String,
    val priority: String,
    val createdAt: String,
    val expiresAt: String,
    val hopLimit: Int,
    val payload: String,
    val keyId: String,
    val authenticationTag: String = "",
) {
    val protocolVersion = PROTOCOL_VERSION

    /** Textul semnat: câmpurile unite cu \n, fără hop_limit (releele îl modifică). */
    fun canonical(): String = listOf(
        protocolVersion.toString(), messageId.lowercase(), eventId.lowercase(), senderId.lowercase(),
        recipientId?.lowercase().orEmpty(), channelId?.lowercase().orEmpty(),
        type, priority, createdAt, expiresAt, payload,
    ).joinToString("\n")

    fun signedWith(signer: EnvelopeSigner): Envelope = copy(authenticationTag = signer.sign(canonical()))

    fun toJson(): String = buildString {
        append('{')
        field("protocol_version", protocolVersion); append(',')
        field("message_id", messageId.lowercase()); append(',')
        field("event_id", eventId.lowercase()); append(',')
        field("sender_id", senderId.lowercase()); append(',')
        field("recipient_id", recipientId?.lowercase()); append(',')
        field("channel_id", channelId?.lowercase()); append(',')
        field("type", type); append(',')
        field("priority", priority); append(',')
        field("created_at", createdAt); append(',')
        field("expires_at", expiresAt); append(',')
        field("hop_limit", hopLimit); append(',')
        field("payload", payload); append(',')
        field("key_id", keyId); append(',')
        field("authentication_tag", authenticationTag)
        append('}')
    }

    companion object {
        const val PROTOCOL_VERSION = 1
        const val DEFAULT_HOP_LIMIT = 4

        private val TIME = DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ss.SSS'Z'").withZone(ZoneOffset.UTC)

        /** UTC, cu milisecunde și sufix Z, ca în contracte. */
        fun timestamp(instant: Instant): String = TIME.format(instant)

        fun forChatMessage(message: ChatMessage, keyId: String): Envelope = Envelope(
            messageId = message.id,
            eventId = message.eventId,
            senderId = message.senderId,
            recipientId = message.recipientId,
            channelId = message.channelId,
            type = "message",
            priority = message.priority.wire,
            createdAt = timestamp(message.createdAt),
            expiresAt = timestamp(message.expiresAt),
            hopLimit = DEFAULT_HOP_LIMIT,
            payload = Json.obj("body" to message.body),
            keyId = keyId,
        )

        /**
         * incident_report: {"category", "description", "location"?}; sos: {"description"?, "location"?} (gateway.md).
         * Fără incident_id: hub-ul îl derivă din message_id, deci același raport pe două căi rămâne un singur incident.
         * Fără zonă, câmpul location lipsește și hub-ul folosește ultima poziție cunoscută a expeditorului.
         */
        fun forReport(report: Report, keyId: String): Envelope {
            val fields = buildList {
                if (report.type == ReportType.INCIDENT) add("\"category\":" + Json.str(report.category!!.wire))
                if (report.description.isNotBlank()) add("\"description\":" + Json.str(report.description))
                report.zoneId?.let {
                    add(
                        "\"location\":{\"zone_id\":${Json.str(it.lowercase())},\"coordinates\":null," +
                            "\"observed_at\":${Json.str(timestamp(report.createdAt))},\"accuracy_m\":null,\"source\":\"manual\"}",
                    )
                }
            }
            return Envelope(
                messageId = report.id,
                eventId = report.eventId,
                senderId = report.senderId,
                recipientId = null,
                channelId = null,
                type = report.type.wire,
                priority = report.priority.wire,
                createdAt = timestamp(report.createdAt),
                expiresAt = timestamp(report.expiresAt),
                hopLimit = DEFAULT_HOP_LIMIT,
                payload = fields.joinToString(",", "{", "}"),
                keyId = keyId,
            )
        }

        /** incident_ack (gateway.md v0.2): decizia omului asupra unui incident asignat, cu versiunea pe care a văzut-o. */
        fun forIncidentAck(
            messageId: String, eventId: String, senderId: String, incidentId: String,
            accepted: Boolean, reason: String?, expectedVersion: Int, createdAt: Instant, expiresAt: Instant, keyId: String,
        ): Envelope {
            val fields = buildList {
                add("\"incident_id\":" + Json.str(incidentId.lowercase()))
                add("\"accepted\":$accepted")
                if (!reason.isNullOrBlank()) add("\"reason\":" + Json.str(reason))
                add("\"expected_version\":$expectedVersion")
            }
            return Envelope(
                messageId = messageId, eventId = eventId, senderId = senderId, recipientId = null, channelId = null,
                type = "incident_ack", priority = "urgent",
                createdAt = timestamp(createdAt), expiresAt = timestamp(expiresAt), hopLimit = DEFAULT_HOP_LIMIT,
                payload = fields.joinToString(",", "{", "}"), keyId = keyId,
            )
        }

        /** Envelope primit (downlink), cu câmpurile text exact cum au venit, ca semnătura să poată fi verificată. */
        fun fromJson(o: org.json.JSONObject): Envelope {
            fun opt(name: String) = if (o.isNull(name)) null else o.getString(name)
            return Envelope(
                messageId = o.getString("message_id"),
                eventId = o.getString("event_id"),
                senderId = o.getString("sender_id"),
                recipientId = opt("recipient_id"),
                channelId = opt("channel_id"),
                type = o.getString("type"),
                priority = o.getString("priority"),
                createdAt = o.getString("created_at"),
                expiresAt = o.getString("expires_at"),
                hopLimit = o.optInt("hop_limit", 0),
                payload = o.getString("payload"),
                keyId = o.getString("key_id"),
                authenticationTag = o.getString("authentication_tag"),
            ).also { require(o.optInt("protocol_version", 1) == PROTOCOL_VERSION) { "unsupported_protocol_version" } }
        }

        fun batchJson(gatewayId: String, envelopes: List<Envelope>): String =
            "{\"gateway_id\":${Json.str(gatewayId)},\"envelopes\":[${envelopes.joinToString(",") { it.toJson() }}]}"
    }
}

private fun StringBuilder.field(name: String, value: Any?) {
    append(Json.str(name)).append(':')
    when (value) {
        null -> append("null")
        is Number -> append(value)
        else -> append(Json.str(value.toString()))
    }
}

/** Codificare JSON minimă, suficientă pentru șiruri și obiecte plate. */
object Json {
    fun str(s: String): String = buildString {
        append('"')
        for (c in s) {
            when (c) {
                '"' -> append("\\\"")
                '\\' -> append("\\\\")
                '\n' -> append("\\n")
                '\r' -> append("\\r")
                '\t' -> append("\\t")
                '\b' -> append("\\b")
                '\u000C' -> append("\\f")
                else -> if (c < ' ') append("\\u%04x".format(c.code)) else append(c)
            }
        }
        append('"')
    }

    fun obj(vararg fields: Pair<String, String>): String =
        fields.joinToString(",", "{", "}") { (k, v) -> "${str(k)}:${str(v)}" }
}
