using System.Text.Json;
using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.ChangeTracking;
using Microsoft.EntityFrameworkCore.Storage.ValueConversion;
using Sentra.Api.Domain;

namespace Sentra.Api.Data;

public class SentraDb(DbContextOptions<SentraDb> options) : DbContext(options)
{
    public DbSet<Event> Events => Set<Event>();
    public DbSet<Zone> Zones => Set<Zone>();
    public DbSet<Channel> Channels => Set<Channel>();
    public DbSet<Staff> Staff => Set<Staff>();
    public DbSet<Incident> Incidents => Set<Incident>();
    public DbSet<Message> Messages => Set<Message>();
    public DbSet<AuditEntry> Audit => Set<AuditEntry>();
    public DbSet<ProcessedRequest> ProcessedRequests => Set<ProcessedRequest>();
    public DbSet<GatewayEnvelopeSeen> GatewaySeen => Set<GatewayEnvelopeSeen>();
    public DbSet<AiAnalysisRecord> AiAnalyses => Set<AiAnalysisRecord>();
    public DbSet<CrowdForecastRecord> CrowdForecasts => Set<CrowdForecastRecord>();
    public DbSet<OutboxEntry> Outbox => Set<OutboxEntry>();
    public DbSet<RedCard> RedCards => Set<RedCard>();
    public DbSet<RedCardAction> RedCardActions => Set<RedCardAction>();

    protected override void ConfigureConventions(ModelConfigurationBuilder b)
    {
        // SQLite has no timezone: everything is stored UTC and read back as UTC
        b.Properties<DateTime>().HaveConversion<UtcConverter>();
        b.Properties<Category>().HaveConversion<string>();
        b.Properties<Priority>().HaveConversion<string>();
        b.Properties<IncidentStatus>().HaveConversion<string>();
        b.Properties<StaffStatus>().HaveConversion<string>();
        b.Properties<DeliveryState>().HaveConversion<string>();
        b.Properties<LocationSource>().HaveConversion<string>();
        b.Properties<RedCardStatus>().HaveConversion<string>();
    }

    protected override void OnModelCreating(ModelBuilder m)
    {
        var list = new ValueConverter<List<string>, string>(v => JsonSerializer.Serialize(v, (JsonSerializerOptions?)null), v => JsonSerializer.Deserialize<List<string>>(v, (JsonSerializerOptions?)null) ?? new());
        var listCmp = new ValueComparer<List<string>>((a, b) => a!.SequenceEqual(b!), v => v.Aggregate(0, (h, s) => HashCode.Combine(h, s.GetHashCode())), v => v.ToList());

        m.Entity<Staff>(e =>
        {
            e.OwnsOne(x => x.Location);
            e.Property(x => x.Roles).HasConversion(list, listCmp);
            e.Property(x => x.Qualifications).HasConversion(list, listCmp);
            e.HasIndex(x => new { x.EventId, x.Email });
            e.HasIndex(x => x.UserId);
            e.Property(x => x.Version).IsConcurrencyToken();
        });
        m.Entity<Incident>(e =>
        {
            e.OwnsOne(x => x.Location);
            e.HasIndex(x => new { x.EventId, x.Status });
            e.Property(x => x.Version).IsConcurrencyToken();
        });
        m.Entity<Message>().HasIndex(x => new { x.EventId, x.ChannelId, x.CreatedAt });
        m.Entity<Zone>().HasIndex(x => x.EventId);
        m.Entity<Channel>().HasIndex(x => x.EventId);
        m.Entity<AuditEntry>().HasIndex(x => new { x.EventId, x.EntityId, x.At });
        m.Entity<ProcessedRequest>().HasKey(x => x.RequestId);
        m.Entity<GatewayEnvelopeSeen>().HasKey(x => new { x.EventId, x.MessageId });
        m.Entity<OutboxEntry>(e =>
        {
            e.HasKey(x => x.Seq);
            e.HasIndex(x => x.DedupeKey).IsUnique();
            e.HasIndex(x => new { x.EventId, x.Seq });
            e.HasIndex(x => x.IncidentId);
        });
        m.Entity<CrowdForecastRecord>().HasIndex(x => new { x.EventId, x.ZoneId, x.TargetAt });
        m.Entity<RedCard>(e =>
        {
            e.Property(x => x.RecipientIds).HasConversion(list, listCmp);
            e.HasIndex(x => new { x.EventId, x.RaisedAt });
            e.Property(x => x.Version).IsConcurrencyToken(); // two votes at once: one is retried, so the quorum is never missed
        });
        m.Entity<RedCardAction>().HasIndex(x => new { x.CardId, x.StaffId, x.Kind }).IsUnique();
    }

    public class UtcConverter() : ValueConverter<DateTime, DateTime>(v => v.ToUniversalTime(), v => DateTime.SpecifyKind(v, DateTimeKind.Utc));
}
