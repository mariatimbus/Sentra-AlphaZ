package app.sentra.mobile.data.model

import java.time.Duration
import java.time.Instant

data class StaffMember(
    val id: String,
    val displayName: String,
    val roles: Set<StaffRole>,
)

data class Channel(
    val id: String,
    val name: String,
    /** Roluri care văd canalul. Gol = toată lumea. */
    val visibleTo: Set<StaffRole>,
) {
    fun isVisibleTo(member: StaffMember): Boolean =
        visibleTo.isEmpty() ||
            member.roles.any { it in visibleTo || it in ALWAYS_VISIBLE }

    private companion object {
        val ALWAYS_VISIBLE = setOf(StaffRole.SUPERVISOR, StaffRole.COMMANDER, StaffRole.ADMINISTRATOR)
    }
}

/** O conversație are exact un canal sau un destinatar direct, ca în contractul Message. */
sealed interface ConversationRef {
    val key: String

    data class ChannelRef(val channelId: String) : ConversationRef {
        override val key get() = "channel:$channelId"
    }

    data class Direct(val peerId: String) : ConversationRef {
        override val key get() = "dm:$peerId"
    }
}

data class ChatMessage(
    val id: String,
    val eventId: String,
    val senderId: String,
    val channelId: String?,
    val recipientId: String?,
    val body: String,
    val priority: Priority,
    val createdAt: Instant,
    val expiresAt: Instant,
    val deliveryState: DeliveryState,
    /** Câmpuri locale ale telefonului, nu fac parte din contractul Message. */
    val attempts: Int = 0,
    val nextAttemptAt: Instant = Instant.EPOCH,
    /** Hub-ul a confirmat că l-a salvat (accepted/duplicate). Distinct de „predat unui releu” și de „livrat destinatarului”. */
    val hubPersisted: Boolean = false,
    val lastError: String? = null,
) {
    /** Același mesaj (aceleași câmpuri de contract), indiferent de starea locală. Folosit la detectarea conflictelor de ID. */
    fun sameContentAs(other: ChatMessage): Boolean =
        id == other.id && eventId == other.eventId && senderId == other.senderId && channelId == other.channelId &&
            recipientId == other.recipientId && body == other.body && priority == other.priority &&
            createdAt == other.createdAt && expiresAt == other.expiresAt

    /**
     * Starea afișată. Un mesaj încă nelivrat după expires_at este arătat ca expirat;
     * nu afișăm niciodată livrare dedusă din retransmitere.
     */
    fun effectiveState(now: Instant): DeliveryState {
        // Un mesaj pe care hub-ul l-a confirmat nu mai poate „expira”: a ajuns unde trebuia.
        val stillPending = deliveryState == DeliveryState.QUEUED || (deliveryState == DeliveryState.RELAYED && !hubPersisted)
        return if (stillPending && now.isAfter(expiresAt)) DeliveryState.EXPIRED else deliveryState
    }

}

/**
 * Durata de viață a unui mesaj nou, după prioritate.
 * Valori provizorii; de stabilit cu M2 (vezi docs/integration-decisions.md).
 */
fun defaultTtl(priority: Priority): Duration = when (priority) {
    Priority.CRITICAL -> Duration.ofMinutes(30)
    Priority.URGENT -> Duration.ofMinutes(15)
    Priority.NORMAL -> Duration.ofHours(1)
    Priority.LOW -> Duration.ofHours(2)
}

const val MAX_BODY_LENGTH = 2000

/**
 * Tranzițiile permise ale stării de livrare: doar înainte.
 * queued → relayed → delivered → read; expired și failed sunt finale (nu „reînvie” fără o regulă explicită).
 */
fun DeliveryState.canMoveTo(next: DeliveryState): Boolean {
    if (this == next) return false
    return when (this) {
        DeliveryState.EXPIRED, DeliveryState.FAILED, DeliveryState.READ -> false
        DeliveryState.QUEUED -> true
        DeliveryState.RELAYED -> next in setOf(DeliveryState.DELIVERED, DeliveryState.READ, DeliveryState.EXPIRED)
        DeliveryState.DELIVERED -> next == DeliveryState.READ
    }
}

/** Backoff exponențial pentru reîncercări: 5 s, 10 s, 20 s… plafonat la 5 minute. Mesajul rămâne limitat de expires_at. */
fun retryDelay(attempts: Int): Duration =
    Duration.ofSeconds(minOf(300L, 5L shl (attempts - 1).coerceIn(0, 6)))
