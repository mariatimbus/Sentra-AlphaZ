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
) {
    /**
     * Starea afișată. Un mesaj încă nelivrat după expires_at este arătat ca expirat;
     * nu afișăm niciodată livrare dedusă din retransmitere.
     */
    fun effectiveState(now: Instant): DeliveryState =
        if (deliveryState in PENDING && now.isAfter(expiresAt)) DeliveryState.EXPIRED else deliveryState

    private companion object {
        val PENDING = setOf(DeliveryState.QUEUED, DeliveryState.RELAYED)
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
