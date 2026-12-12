using System.Text.Json;
using System.Text.Json.Serialization;
using Sentra.Api.Domain;

namespace Sentra.Api.Contracts;

// Shapes of shared/contracts/*.schema.json and shared/api/backend.openapi.yaml. JSON is snake_case.

public record Coordinates(double Latitude, double Longitude);
public record LocationDto(Guid? ZoneId, Coordinates? Coordinates, DateTime ObservedAt, double? AccuracyM, LocationSource Source);
public record IncidentDto(Guid Id, Guid EventId, Category Category, Priority Priority, string Description, LocationDto Location, IncidentStatus Status,
    Guid ReporterId, Guid? AssigneeId, Guid? SourceMessageId, DateTime CreatedAt, DateTime UpdatedAt, int Version);
public record StaffDto(Guid Id, Guid EventId, string DisplayName, List<string> Roles, List<string> Qualifications, StaffStatus Status, LocationDto Location, int Version);
public record MessageDto(Guid Id, Guid EventId, Guid SenderId, Guid? ChannelId, Guid? RecipientId, string Body, Priority Priority, DateTime CreatedAt, DateTime ExpiresAt, DeliveryState DeliveryState);
public record ErrorDto(string Code, string Message);

public record ZoneDto(Guid Id, string Name, string Short, string Kind, int Capacity, double Latitude, double Longitude, double RadiusM);
public record ChannelDto(Guid Id, Guid EventId, string Name, string? Department, bool AdminOnly);
public record EventDto(Guid Id, string Name, string? Venue, DateTime CreatedAt, int CriticalEscalationSeconds, int UrgentEscalationSeconds, int AckTimeoutSeconds, int StaleLocationSeconds,
    List<ZoneDto> Zones, List<ChannelDto> Channels);
public record AuditDto(long Id, string EntityType, Guid EntityId, string Action, string? FromStatus, string? ToStatus, string ActorKind, string? ActorId, string? Reason, DateTime At);

public record DispatchCandidate(Guid StaffId, int Rank, List<string> Reasons);
public record DispatchExcluded(Guid StaffId, List<string> Reasons);
public record DispatchDto(Guid EventId, Guid IncidentId, List<DispatchCandidate> Candidates, List<DispatchExcluded> Excluded, bool RequiresHumanReview, DateTime GeneratedAt);

// ---- requests: unknown fields are rejected (additionalProperties: false), missing required ones too ----

public class IncidentCreate
{
    public required Guid Id { get; init; }
    public required Guid EventId { get; init; }
    public required Category Category { get; init; }
    public required Priority Priority { get; init; }
    public required string Description { get; init; }
    public required LocationDto Location { get; init; }
    public required Guid ReporterId { get; init; }
    public required Guid? SourceMessageId { get; init; }
    public required DateTime CreatedAt { get; init; }
}
public class AssignmentRequest { public required Guid RequestId { get; init; } public required Guid StaffId { get; init; } public required int ExpectedVersion { get; init; } }
public class AcknowledgmentRequest { public required Guid RequestId { get; init; } public required bool Accepted { get; init; } public required string? Reason { get; init; } public required int ExpectedVersion { get; init; } }
public class StatusRequest { public required Guid RequestId { get; init; } public required IncidentStatus Status { get; init; } public required string Reason { get; init; } public required int ExpectedVersion { get; init; } }

public class StaffStatusRequest { public required Guid RequestId { get; init; } public required StaffStatus Status { get; init; } }
public class StaffLocationRequest { public required LocationDto Location { get; init; } }
public class MessageCreate
{
    public required Guid Id { get; init; }
    public required Guid EventId { get; init; }
    public Guid? ChannelId { get; init; }
    public Guid? RecipientId { get; init; }
    public required string Body { get; init; }
    public required Priority Priority { get; init; }
}
public class EventCreate
{
    public Guid? Id { get; init; }
    public required string Name { get; init; }
    public string? Venue { get; init; }
    public List<ZoneDto> Zones { get; init; } = [];
}
public class EventConfig
{
    public int? CriticalEscalationSeconds { get; init; }
    public int? UrgentEscalationSeconds { get; init; }
    public int? AckTimeoutSeconds { get; init; }
    public int? StaleLocationSeconds { get; init; }
}

public static class Map
{
    public static LocationDto Dto(this Location l) =>
        new(l.ZoneId, l.Latitude is { } la && l.Longitude is { } lo ? new Coordinates(la, lo) : null, l.ObservedAt, l.AccuracyM, l.Source);
    public static Location Entity(this LocationDto l) =>
        new() { ZoneId = l.ZoneId, Latitude = l.Coordinates?.Latitude, Longitude = l.Coordinates?.Longitude, ObservedAt = l.ObservedAt.ToUniversalTime(), AccuracyM = l.AccuracyM, Source = l.Source };
    public static IncidentDto Dto(this Incident i) =>
        new(i.Id, i.EventId, i.Category, i.Priority, i.Description, i.Location.Dto(), i.Status, i.ReporterId, i.AssigneeId, i.SourceMessageId, i.CreatedAt, i.UpdatedAt, i.Version);
    public static StaffDto Dto(this Staff s) => new(s.Id, s.EventId, s.DisplayName, s.Roles, s.Qualifications, s.Status, s.Location.Dto(), s.Version);
    public static MessageDto Dto(this Message m) => new(m.Id, m.EventId, m.SenderId, m.ChannelId, m.RecipientId, m.Body, m.Priority, m.CreatedAt, m.ExpiresAt, m.DeliveryState);
    public static ZoneDto Dto(this Zone z) => new(z.Id, z.Name, z.Short, z.Kind, z.Capacity, z.Latitude, z.Longitude, z.RadiusM);
    public static ChannelDto Dto(this Channel c) => new(c.Id, c.EventId, c.Name, c.Department, c.AdminOnly);
    public static AuditDto Dto(this AuditEntry a) => new(a.Id, a.EntityType, a.EntityId, a.Action, a.FromStatus, a.ToStatus, a.ActorKind, a.ActorId, a.Reason, a.At);
}

public static class Json
{
    public static readonly JsonSerializerOptions Options = Configure(new JsonSerializerOptions(JsonSerializerDefaults.Web));

    public static JsonSerializerOptions Configure(JsonSerializerOptions o)
    {
        o.PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower;
        o.DictionaryKeyPolicy = JsonNamingPolicy.SnakeCaseLower;
        o.UnmappedMemberHandling = JsonUnmappedMemberHandling.Disallow;
        o.Converters.Add(new JsonStringEnumConverter(JsonNamingPolicy.SnakeCaseLower, allowIntegerValues: false));
        o.Converters.Add(new UtcDateTimeConverter());
        return o;
    }

    /// Contract: timestamps are UTC and end in Z.
    private class UtcDateTimeConverter : JsonConverter<DateTime>
    {
        public override DateTime Read(ref Utf8JsonReader r, Type t, JsonSerializerOptions o)
        {
            var s = r.GetString() ?? throw new JsonException("Timestamp is null.");
            if (!s.EndsWith('Z')) throw new JsonException("Timestamps must be UTC and end in Z.");
            return DateTime.Parse(s, null, System.Globalization.DateTimeStyles.AdjustToUniversal | System.Globalization.DateTimeStyles.AssumeUniversal);
        }
        public override void Write(Utf8JsonWriter w, DateTime v, JsonSerializerOptions o) =>
            w.WriteStringValue(DateTime.SpecifyKind(v.Kind == DateTimeKind.Local ? v.ToUniversalTime() : v, DateTimeKind.Utc).ToString("yyyy-MM-dd'T'HH:mm:ss.fff'Z'"));
    }
}
