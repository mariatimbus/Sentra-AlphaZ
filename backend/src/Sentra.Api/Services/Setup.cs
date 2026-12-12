using System.Net.Mail;
using System.Text.Json;
using Microsoft.EntityFrameworkCore;
using Sentra.Api.Contracts;
using Sentra.Api.Data;
using Sentra.Api.Domain;

namespace Sentra.Api.Services;

public static class Events
{
    /// Channels from the spec (§3.3): General for all, one per department, Supervisors for admins.
    public static readonly (string Name, string? Department, bool AdminOnly)[] DefaultChannels =
    [
        ("general", null, false), ("announcements", null, false), ("medical", "medical", false), ("security", "security", false),
        ("fire-safety", "fire_safety", false), ("logistics", "logistics", false), ("technical", "technical", false), ("supervisors", null, true),
    ];
    public static readonly string[] Departments = ["medical", "security", "fire_safety", "logistics", "technical"];

    /// channelId: the demo seed passes fixed ids so offline phones know the channels without calling the API.
    public static Event Create(SentraDb db, EventCreate r, DateTime now, Func<int, Guid>? channelId = null)
    {
        var ev = new Event { Id = r.Id ?? Guid.NewGuid(), Name = r.Name.Trim(), Venue = r.Venue, CreatedAt = now };
        db.Events.Add(ev);
        foreach (var z in r.Zones)
            db.Zones.Add(new Zone { Id = z.Id == Guid.Empty ? Guid.NewGuid() : z.Id, EventId = ev.Id, Name = z.Name, Short = z.Short, Kind = z.Kind, Capacity = z.Capacity, Latitude = z.Latitude, Longitude = z.Longitude, RadiusM = z.RadiusM });
        for (var i = 0; i < DefaultChannels.Length; i++)
        {
            var (name, dept, admin) = DefaultChannels[i];
            db.Channels.Add(new Channel { Id = channelId?.Invoke(i) ?? Guid.NewGuid(), EventId = ev.Id, Name = name, Department = dept, AdminOnly = admin });
        }
        return ev;
    }
}

/// Demo mode only (M2-04): the Beach, Please! event with the web console's zone ids and SIMULATION staff. Never runs unless Sentra:Demo is true.
public static class DemoSeed
{
    public static readonly Guid EventId = Guid.Parse("00000000-0000-0000-0000-000000000001");

    /// Demo channels in DefaultChannels order: general = ...0401, announcements = ...0402, ... supervisors = ...0408.
    /// The mobile app (apps/mobile DemoData) uses the same ids.
    public static Guid DemoChannelId(int index) => Guid.Parse($"00000000-0000-0000-0000-0000000004{index + 1:00}");

    public static async Task Run(SentraDb db, DateTime now)
    {
        if (await db.Events.AnyAsync(e => e.Id == EventId)) return;
        var zones = JsonSerializer.Deserialize<List<ZoneSeed>>(await File.ReadAllTextAsync(Path.Combine(AppContext.BaseDirectory, "Data", "demo-zones.json")), Json.Options)!;
        Events.Create(db, new EventCreate
        {
            Id = EventId, Name = "Beach, Please! (SIMULATION)", Venue = "Nibiru, Costinești",
            Zones = zones.Select(z => new ZoneDto(z.Id, z.Name, z.Short, z.Kind, z.Capacity, z.Latitude, z.Longitude, z.RadiusM)).ToList(),
        }, now, i => DemoChannelId(i));
        Guid Zone(string s) => zones.First(z => z.Short == s).Id;
        (string Name, string Role, string[] Quals, StaffStatus Status, string Zone, string Dept)[] staff =
        [
            ("Ioana P. · M1", "medical_responder", ["first_aid", "paramedic"], StaffStatus.Available, "MAIN", "medical"),
            ("Radu C. · M2", "medical_responder", ["first_aid"], StaffStatus.Available, "MAIN", "medical"),
            ("Elena V. · M3", "medical_responder", ["first_aid", "nurse"], StaffStatus.Busy, "ESSENCE", "medical"),
            ("Mihai D. · M4", "medical_responder", ["first_aid"], StaffStatus.Available, "MED", "medical"),
            ("Andrei S. · S1", "security_responder", ["crowd_control"], StaffStatus.Busy, "VIP", "security"),
            ("Vlad T. · S2", "security_responder", ["crowd_control"], StaffStatus.Available, "CHECK-IN", "security"),
            ("Cristi N. · S3", "security_responder", ["crowd_control", "first_aid"], StaffStatus.Available, "CAMP IN", "security"),
            ("Dana M. · S4", "security_responder", ["crowd_control"], StaffStatus.OfflineUnknown, "MAIN", "security"),
            ("Paul R. · S5", "security_responder", ["crowd_control"], StaffStatus.Available, "ESSENCE", "security"),
            ("Sorin B. · F1", "fire_safety", ["fire_extinguisher", "first_aid"], StaffStatus.Busy, "CAMP", "fire_safety"),
            ("Alex G. · F2", "fire_safety", ["fire_extinguisher"], StaffStatus.Available, "FOOD", "fire_safety"),
            ("Bianca L. · L1", "logistics", ["electrical"], StaffStatus.Busy, "FOOD", "technical"),
            ("Tudor F. · L2", "logistics", ["water", "forklift"], StaffStatus.Available, "CAMP", "logistics"),
            ("Irina H. · L3", "logistics", ["electrical"], StaffStatus.OffDuty, "HQ", "technical"),
            ("Ana Z. · Sup", "supervisor", ["incident_command"], StaffStatus.Available, "HQ", "security"),
            ("George K. · S6", "security_responder", ["crowd_control"], StaffStatus.OfflineUnknown, "CAMP", "security"),
            ("Matei P. · Stage", "stage_manager", [], StaffStatus.Available, "MAIN", "technical"),
            ("Sara L. · Sound", "sound_engineer", [], StaffStatus.Available, "MAIN", "technical"),
            ("Victor M. · Lights", "lighting_operator", [], StaffStatus.Available, "MAIN", "technical"),
            ("Oana D. · Screens", "screen_operator", [], StaffStatus.Available, "MAIN", "technical"),
            ("Ilinca R. · Safety", "safety_officer", [], StaffStatus.Available, "HQ", "fire_safety"),
            ("Dragos N. · Sec chief", "security_chief", ["crowd_control"], StaffStatus.Available, "HQ", "security"),
            ("Carmen S. · Commander", "commander", ["incident_command"], StaffStatus.Available, "HQ", "security"),
        ];
        for (var n = 0; n < staff.Length; n++)
        {
            var s = staff[n];
            db.Staff.Add(new Staff
            {
                Id = Guid.Parse($"00000000-0000-0000-0000-0000000003{n + 1:00}"), EventId = EventId, DisplayName = s.Name, Roles = [s.Role], Qualifications = [.. s.Quals],
                Status = s.Status, Department = s.Dept,
                Location = new Location { ZoneId = Zone(s.Zone), ObservedAt = s.Status == StaffStatus.OfflineUnknown ? now.AddMinutes(-14) : now, Source = LocationSource.Manual },
            });
        }
        await db.SaveChangesAsync();
    }

    private record ZoneSeed(Guid Id, string Name, string Short, string Kind, int Capacity, double Latitude, double Longitude, double RadiusM);
}

/// M2-20: staff CSV. Header: display_name,email,roles,qualifications,department,status (lists separated by ';').
public static class StaffCsv
{
    public record LineError(int Line, string Message);
    public record Report(int Imported, int Updated, List<LineError> Errors);

    public static async Task<Report> Import(SentraDb db, Guid eventId, string csv, DateTime now)
    {
        var errors = new List<LineError>();
        int added = 0, updated = 0;
        var lines = csv.Replace("\r\n", "\n").Split('\n');
        if (lines.Length == 0 || !lines[0].Trim().StartsWith("display_name", StringComparison.OrdinalIgnoreCase))
            return new Report(0, 0, [new LineError(1, "First line must be the header: display_name,email,roles,qualifications,department,status")]);
        var header = Cells(lines[0]).Select(h => h.Trim().ToLowerInvariant()).ToList();
        int Col(string n) => header.IndexOf(n);
        var seen = new HashSet<string>();
        for (var n = 1; n < lines.Length; n++)
        {
            if (string.IsNullOrWhiteSpace(lines[n])) continue;
            var c = Cells(lines[n]);
            string Get(string name) => Col(name) is var i && i >= 0 && i < c.Count ? c[i].Trim() : "";
            var name = Get("display_name");
            var email = Get("email").ToLowerInvariant();
            var roles = Split(Get("roles"));
            var bad = name.Length == 0 ? "display_name is empty"
                : email.Length > 0 && !MailAddress.TryCreate(email, out _) ? $"email '{email}' is not valid"
                : roles.Count == 0 ? "at least one role is required"
                : roles.FirstOrDefault(r => !Roles.All.Contains(r)) is { } r ? $"unknown role '{r}'"
                : email.Length > 0 && !seen.Add(email) ? $"email '{email}' appears twice in the file"
                : null;
            StaffStatus status = StaffStatus.Available;
            if (bad is null && Get("status") is { Length: > 0 } st && (!st.All(ch => char.IsLetter(ch) || ch == '_') || !Enum.TryParse(st.Replace("_", ""), true, out status))) bad = $"unknown status '{st}'";
            var dept = Get("department");
            if (bad is null && dept.Length > 0 && !Events.Departments.Contains(dept)) bad = $"unknown department '{dept}'";
            if (bad is not null) { errors.Add(new LineError(n + 1, bad)); continue; }

            var s = email.Length > 0 ? await db.Staff.FirstOrDefaultAsync(x => x.EventId == eventId && x.Email == email) : null;
            if (s is null)
            {
                db.Staff.Add(new Staff { Id = Guid.NewGuid(), EventId = eventId, DisplayName = name, Email = email.Length > 0 ? email : null, Roles = roles, Qualifications = Split(Get("qualifications")),
                    Status = status, Department = dept.Length > 0 ? dept : null, Location = new Location { ObservedAt = now, Source = LocationSource.Unknown } });
                added++;
            }
            else
            {
                s.DisplayName = name; s.Roles = roles; s.Qualifications = Split(Get("qualifications")); s.Status = status; s.Department = dept.Length > 0 ? dept : null; s.Version++;
                updated++;
            }
        }
        await db.SaveChangesAsync();
        return new Report(added, updated, errors);
    }

    private static List<string> Split(string s) => s.Split(';', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries).ToList();

    /// RFC 4180 cells: commas inside double quotes, "" for a quote.
    public static List<string> Cells(string line)
    {
        var cells = new List<string>();
        var cur = new System.Text.StringBuilder();
        var quoted = false;
        for (var i = 0; i < line.Length; i++)
        {
            var ch = line[i];
            if (quoted)
            {
                if (ch == '"' && i + 1 < line.Length && line[i + 1] == '"') { cur.Append('"'); i++; }
                else if (ch == '"') quoted = false;
                else cur.Append(ch);
            }
            else if (ch == '"') quoted = true;
            else if (ch == ',') { cells.Add(cur.ToString()); cur.Clear(); }
            else cur.Append(ch);
        }
        cells.Add(cur.ToString());
        return cells;
    }
}

/// M2-18: computed only from the audit log; anything not measurable is null and listed in `missing`.
public static class Analytics
{
    public record Durations(int Samples, double? MedianSeconds, double? P90Seconds);
    public record Report(Guid EventId, DateTime GeneratedAt, int Incidents, Dictionary<string, int> ByStatus, Dictionary<string, int> ByCategory, Dictionary<string, int> ByPriority,
        int Escalations, int Overrides, Durations ReportedToAssigned, Durations AssignedToAcknowledged, Durations ReportedToResolved, List<string> Missing, string Source);

    public static async Task<Report> Build(SentraDb db, Guid eventId, DateTime now)
    {
        var incidents = await db.Incidents.Where(i => i.EventId == eventId).ToListAsync();
        var audit = await db.Audit.Where(a => a.EventId == eventId && a.EntityType == "incident").OrderBy(a => a.At).ThenBy(a => a.Id).ToListAsync();
        var byInc = audit.GroupBy(a => a.EntityId).ToDictionary(g => g.Key, g => g.ToList());
        List<double> toAssign = [], toAck = [], toResolve = [];
        foreach (var i in incidents)
        {
            if (!byInc.TryGetValue(i.Id, out var log)) continue;
            DateTime? First(string to) => log.FirstOrDefault(a => a.ToStatus == to)?.At;
            var assigned = First("assigned"); var acked = First("acknowledged"); var resolved = First("resolved");
            if (assigned is { } a) toAssign.Add((a - i.CreatedAt).TotalSeconds);
            if (assigned is { } a2 && acked is { } k) toAck.Add((k - a2).TotalSeconds);
            if (resolved is { } r) toResolve.Add((r - i.CreatedAt).TotalSeconds);
        }
        var missing = new List<string>();
        if (toAssign.Count == 0) missing.Add("No assignments yet: time to assign is unknown.");
        if (toAck.Count == 0) missing.Add("No acknowledgements yet: time to acknowledge is unknown.");
        if (toResolve.Count == 0) missing.Add("No resolved incidents yet: time to resolve is unknown.");
        if (incidents.Any(i => !byInc.ContainsKey(i.Id))) missing.Add("Some incidents have no audit trail (created before auditing); they are counted but not timed.");
        Dictionary<string, int> Count<T>(Func<Incident, T> key) where T : struct, Enum => incidents.GroupBy(key).ToDictionary(g => AuditLog.Name(g.Key), g => g.Count());
        return new Report(eventId, now, incidents.Count, Count(i => i.Status), Count(i => i.Category), Count(i => i.Priority),
            audit.Count(a => a.Action == "escalated"), audit.Count(a => a.Action == "assigned_override"),
            Stats(toAssign), Stats(toAck), Stats(toResolve), missing, "audit_log");
    }

    private static Durations Stats(List<double> v)
    {
        if (v.Count == 0) return new Durations(0, null, null);
        v.Sort();
        double Q(double q) => v[(int)Math.Min(v.Count - 1, Math.Ceiling(q * v.Count) - 1)];
        return new Durations(v.Count, Math.Round(Q(0.5), 1), Math.Round(Q(0.9), 1));
    }
}
