namespace Sentra.Api.Domain;

// Enum names serialise as snake_case (FireSafety → "fire_safety"), matching shared/contracts.
public enum Category { Medical, Security, FireSafety, Crowd, Infrastructure, Logistics, Other }
public enum Priority { Critical, Urgent, Normal, Low }
public enum IncidentStatus { Reported, Reviewed, Assigned, Acknowledged, InProgress, Escalated, Resolved, Cancelled }
public enum StaffStatus { Available, Busy, OfflineUnknown, OffDuty }
public enum DeliveryState { Queued, Relayed, Delivered, Read, Expired, Failed }
public enum LocationSource { Gps, Manual, Unknown, Qr }
public enum AppRole { Volunteer, Admin }
public enum RedCardStatus { Raised, Stopped, StoodDown }

public static class Roles
{
    public static readonly string[] All = ["staff", "medical_responder", "security_responder", "fire_safety", "logistics", "supervisor", "commander", "administrator",
        "stage_manager", "sound_engineer", "lighting_operator", "screen_operator", "safety_officer", "security_chief"];

    /// Who may respond to which category (same table as the web console).
    public static readonly Dictionary<Category, string[]> For = new()
    {
        [Category.Medical] = ["medical_responder"],
        [Category.Security] = ["security_responder"],
        [Category.Crowd] = ["security_responder"],
        [Category.FireSafety] = ["fire_safety"],
        [Category.Infrastructure] = ["logistics"],
        [Category.Logistics] = ["logistics"],
        [Category.Other] = ["security_responder", "logistics"],
    };
}

public class Location
{
    public Guid? ZoneId { get; set; }
    public double? Latitude { get; set; }
    public double? Longitude { get; set; }
    public DateTime ObservedAt { get; set; }
    public double? AccuracyM { get; set; }
    public LocationSource Source { get; set; } = LocationSource.Unknown;
}

public class Event
{
    public Guid Id { get; set; }
    public required string Name { get; set; }
    public string? Venue { get; set; }
    public DateTime CreatedAt { get; set; }
    // escalation timers (M2-11), configurable per event
    public int CriticalEscalationSeconds { get; set; } = 180;
    public int UrgentEscalationSeconds { get; set; } = 600;
    public int AckTimeoutSeconds { get; set; } = 120;
    public int StaleLocationSeconds { get; set; } = 300;
}

public class Zone
{
    public Guid Id { get; set; }
    public Guid EventId { get; set; }
    public required string Name { get; set; }
    public required string Short { get; set; }
    public string Kind { get; set; } = "service";
    public int Capacity { get; set; }
    public double Latitude { get; set; }
    public double Longitude { get; set; }
    public double RadiusM { get; set; }
}

public class Channel
{
    public Guid Id { get; set; }
    public Guid EventId { get; set; }
    public required string Name { get; set; }
    /// null = every staff member of the event; otherwise only that department (and admins)
    public string? Department { get; set; }
    public bool AdminOnly { get; set; }
}

public class Staff
{
    public Guid Id { get; set; }
    public Guid EventId { get; set; }
    public required string DisplayName { get; set; }
    public List<string> Roles { get; set; } = [];
    public List<string> Qualifications { get; set; } = [];
    public StaffStatus Status { get; set; }
    public Location Location { get; set; } = new();
    public int Version { get; set; } = 1;
    // not in the public contract: link to the Supabase account
    public string? UserId { get; set; }
    public string? Email { get; set; }
    public string? Department { get; set; }
}

public class Incident
{
    public Guid Id { get; set; }
    public Guid EventId { get; set; }
    public Category Category { get; set; }
    public Priority Priority { get; set; }
    public required string Description { get; set; }
    public Location Location { get; set; } = new();
    public IncidentStatus Status { get; set; }
    public Guid ReporterId { get; set; }
    public Guid? AssigneeId { get; set; }
    public Guid? SourceMessageId { get; set; }
    public DateTime CreatedAt { get; set; }
    public DateTime UpdatedAt { get; set; }
    public int Version { get; set; } = 1;
    /// rank-1 candidate of the last dispatch proposal; an assignment to someone else is audited as an override
    public Guid? SuggestedStaffId { get; set; }
}

public class Message
{
    public Guid Id { get; set; }
    public Guid EventId { get; set; }
    public Guid SenderId { get; set; }
    public Guid? ChannelId { get; set; }
    public Guid? RecipientId { get; set; }
    public required string Body { get; set; }
    public Priority Priority { get; set; }
    public DateTime CreatedAt { get; set; }
    public DateTime ExpiresAt { get; set; }
    public DeliveryState DeliveryState { get; set; }
}

/// Append-only. Every state change, by whom, when and why, with a snapshot of the entity after it (black box, M2-16/M2-17).
public class AuditEntry
{
    public long Id { get; set; }
    public Guid EventId { get; set; }
    public required string EntityType { get; set; }
    public Guid EntityId { get; set; }
    public required string Action { get; set; }
    public string? FromStatus { get; set; }
    public string? ToStatus { get; set; }
    public required string ActorKind { get; set; } // human | system | gateway | ai
    public string? ActorId { get; set; }
    public string? Reason { get; set; }
    public string? Snapshot { get; set; }
    public DateTime At { get; set; }
}

/// Idempotency: a request_id seen before replays the stored answer; the same id with another payload is a conflict.
public class ProcessedRequest
{
    public Guid RequestId { get; set; }
    public required string Operation { get; set; }
    public required string PayloadHash { get; set; }
    public int StatusCode { get; set; }
    public required string ResponseJson { get; set; }
    public DateTime At { get; set; }
}

public class GatewayEnvelopeSeen
{
    public Guid EventId { get; set; }
    public Guid MessageId { get; set; }
    public required string Result { get; set; }
    public string? Reason { get; set; }
    public DateTime ReceivedAt { get; set; }
}

/// Downlink (hub → gateway → phones): envelopes signed by the hub, read by gateways in seq order.
public class OutboxEntry
{
    public long Seq { get; set; }
    public Guid EventId { get; set; }
    public required string Type { get; set; }      // message | assignment | incident_update
    public required string DedupeKey { get; set; } // one entry per message, per incident version
    public Guid MessageId { get; set; }
    public Guid? RecipientId { get; set; }
    public Guid? IncidentId { get; set; }
    public required string EnvelopeJson { get; set; }
    public DateTime CreatedAt { get; set; }
    public DateTime ExpiresAt { get; set; }
}

public class AiAnalysisRecord
{
    public Guid Id { get; set; }
    public Guid EventId { get; set; }
    public Guid SourceMessageId { get; set; }
    public required string Json { get; set; }
    public DateTime CreatedAt { get; set; }
}

public class CrowdForecastRecord
{
    public long Id { get; set; }
    public Guid EventId { get; set; }
    public Guid ZoneId { get; set; }
    public required string Json { get; set; }
    public DateTime TargetAt { get; set; }
}

/// A digital red card for one stage: who was alerted, and (in RedCardAction) who received it and who voted to stop.
public class RedCard
{
    public Guid Id { get; set; }
    public Guid EventId { get; set; }
    public Guid ZoneId { get; set; }
    public string? Reason { get; set; }
    public Guid RaisedBy { get; set; }
    public DateTime RaisedAt { get; set; }
    public RedCardStatus Status { get; set; }
    public DateTime? DecidedAt { get; set; }
    public string? StandDownReason { get; set; }
    /// staff alerted when the card was raised
    public List<string> RecipientIds { get; set; } = [];
    public int Version { get; set; } = 1;
}

public class RedCardAction
{
    public long Id { get; set; }
    public Guid CardId { get; set; }
    public Guid StaffId { get; set; }
    public required string Kind { get; set; } // receipt | vote
    public string? Role { get; set; }         // the role a vote counts for
    public DateTime At { get; set; }
}
