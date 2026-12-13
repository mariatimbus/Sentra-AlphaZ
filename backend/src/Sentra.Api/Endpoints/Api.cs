using System.Text.Json;
using Microsoft.EntityFrameworkCore;
using Sentra.Api.Auth;
using Sentra.Api.Contracts;
using Sentra.Api.Data;
using Sentra.Api.Domain;
using Sentra.Api.Realtime;
using Sentra.Api.Services;

namespace Sentra.Api.Endpoints;

public static class Api
{
    private static DateTime Now(TimeProvider c) => c.GetUtcNow().UtcDateTime;
    private static IResult Ok(object o) => Results.Json(o, Json.Options);
    private static IResult Out((int Status, object Body) r) => Results.Json(r.Body, Json.Options, statusCode: r.Status);
    private static IResult NoAccess => Http.Error(403, "forbidden", "No access to this event.");

    public static void Map(WebApplication app)
    {
        // M2-01
        app.MapGet("/health", async (SentraDb db, TimeProvider c) => Ok(new { status = "ok", time = Now(c), database = await db.Database.CanConnectAsync() ? "ok" : "unavailable" })).AllowAnonymous();

        var api = app.MapGroup("/api");

        // ---------- events (M2-04, M2-22) ----------
        api.MapGet("/events", async (SentraDb db, CurrentUser me) =>
        {
            var events = await db.Events.OrderBy(e => e.CreatedAt).ToListAsync();
            var visible = new List<object>();
            foreach (var e in events) if (await me.CanAccess(e.Id)) visible.Add(new { e.Id, e.Name, e.Venue, e.CreatedAt });
            return Ok(visible);
        });
        api.MapGet("/events/{id:guid}", async (Guid id, SentraDb db, CurrentUser me) =>
        {
            if (!await me.CanAccess(id)) return NoAccess;
            var e = (await db.Events.FindAsync(id))!;
            var staff = await me.StaffIn(id);
            var eventAdmin = await me.IsEventAdmin(id);
            var channels = await db.Channels.Where(c => c.EventId == id).OrderBy(c => c.Name).ToListAsync();
            return Ok(new EventDto(e.Id, e.Name, e.Venue, e.CreatedAt, e.CriticalEscalationSeconds, e.UrgentEscalationSeconds, e.AckTimeoutSeconds, e.StaleLocationSeconds,
                await db.Zones.Where(z => z.EventId == id).Select(z => z.Dto()).ToListAsync(),
                channels.Where(c => Access.CanRead(c, staff, eventAdmin, me.IsGuest)).Select(c => c.Dto()).ToList()));
        });
        api.MapPost("/events", async (EventCreate r, SentraDb db, TimeProvider c) =>
        {
            if (string.IsNullOrWhiteSpace(r.Name)) return Http.Error(400, "invalid", "name is required.");
            if (r.Id is { } id && await db.Events.AnyAsync(e => e.Id == id)) return Http.Error(409, "duplicate_id", "Event exists.");
            var ev = Events.Create(db, r, Now(c));
            await db.SaveChangesAsync();
            return Ok(new { ev.Id, ev.Name });
        }).RequireAuthorization(SupabaseAuth.AdminPolicy);
        api.MapPatch("/events/{id:guid}/config", async (Guid id, EventConfig r, SentraDb db, CurrentUser me) =>
        {
            var e = await db.Events.FindAsync(id);
            if (e is null) return Http.Error(404, "not_found", "Unknown event.");
            if (!await me.IsEventAdmin(id)) return NoAccess;
            int? bad = new[] { r.CriticalEscalationSeconds, r.UrgentEscalationSeconds, r.AckTimeoutSeconds, r.StaleLocationSeconds }.FirstOrDefault(v => v is < 10 or > 86_400);
            if (bad is not null) return Http.Error(400, "invalid", "Timers must be between 10 s and 24 h.");
            e.CriticalEscalationSeconds = r.CriticalEscalationSeconds ?? e.CriticalEscalationSeconds;
            e.UrgentEscalationSeconds = r.UrgentEscalationSeconds ?? e.UrgentEscalationSeconds;
            e.AckTimeoutSeconds = r.AckTimeoutSeconds ?? e.AckTimeoutSeconds;
            e.StaleLocationSeconds = r.StaleLocationSeconds ?? e.StaleLocationSeconds;
            await db.SaveChangesAsync();
            return Ok(new { e.CriticalEscalationSeconds, e.UrgentEscalationSeconds, e.AckTimeoutSeconds, e.StaleLocationSeconds });
        }).RequireAuthorization(SupabaseAuth.AdminPolicy);

        // ---------- incidents (M2-08..M2-10, M2-15, M2-17) ----------
        api.MapGet("/incidents", async (Guid event_id, SentraDb db, CurrentUser me) =>
            await me.CanAccess(event_id) ? Ok(await db.Incidents.Where(i => i.EventId == event_id).OrderByDescending(i => i.CreatedAt).Select(i => i.Dto()).ToListAsync()) : NoAccess);
        api.MapGet("/incidents/{id:guid}", async (Guid id, SentraDb db, CurrentUser me) =>
            await db.Incidents.FindAsync(id) is { } i ? await me.CanAccess(i.EventId) ? Ok(i.Dto()) : NoAccess : Http.Error(404, "not_found", "Unknown incident."));
        api.MapPost("/incidents", async (IncidentCreate r, Incidents svc, CurrentUser me) =>
        {
            if (!await me.CanAccess(r.EventId)) return NoAccess;
            // volunteers report as themselves; admins may record a report on someone's behalf
            if (!await me.IsEventAdmin(r.EventId) && (await me.StaffIn(r.EventId))?.Id != r.ReporterId) return Http.Error(403, "forbidden", "reporter_id must be your own staff id.");
            return Out(await svc.Create(r, Actor.Human(me.Id)));
        });
        api.MapPost("/incidents/{id:guid}/assign", async (Guid id, AssignmentRequest r, Incidents svc, Idempotency idem, CurrentUser me, SentraDb db) =>
        {
            // the event is authorised before anything is loaded or changed (model B)
            if (await db.Incidents.FindAsync(id) is not { } i) return Http.Error(404, "not_found", "Unknown incident.");
            if (!await me.IsEventAdmin(i.EventId)) return NoAccess;
            return await idem.Run(r.RequestId, $"assign:{id}", r, () => svc.Assign(id, r, Actor.Human(me.Id)));
        }).RequireAuthorization(SupabaseAuth.AdminPolicy);
        api.MapPost("/incidents/{id:guid}/acknowledge", async (Guid id, AcknowledgmentRequest r, Incidents svc, Idempotency idem, CurrentUser me, SentraDb db) =>
        {
            if (await db.Incidents.FindAsync(id) is not { } i) return Http.Error(404, "not_found", "Unknown incident.");
            if (!await me.CanAccess(i.EventId)) return NoAccess;
            var mine = (await me.StaffIn(i.EventId))?.Id;
            var lead = await me.IsEventAdmin(i.EventId);
            return await idem.Run(r.RequestId, $"ack:{id}", r, () => svc.Acknowledge(id, r, Actor.Human(me.Id), mine, lead));
        });
        api.MapPost("/incidents/{id:guid}/status", async (Guid id, StatusRequest r, Incidents svc, Idempotency idem, CurrentUser me, SentraDb db) =>
        {
            if (await db.Incidents.FindAsync(id) is not { } i) return Http.Error(404, "not_found", "Unknown incident.");
            if (!await me.CanAccess(i.EventId)) return NoAccess;
            var mine = (await me.StaffIn(i.EventId))?.Id;
            var lead = await me.IsEventAdmin(i.EventId);
            return await idem.Run(r.RequestId, $"status:{id}", r, () => svc.SetStatus(id, r, Actor.Human(me.Id), mine, lead));
        });
        api.MapPost("/incidents/{id:guid}/dispatch-suggestion", async (Guid id, SentraDb db, AiClient ai, AiHealth health, TimeProvider c, HttpContext http, CurrentUser me) =>
        {
            if (await db.Incidents.FindAsync(id) is not { } i) return Http.Error(404, "not_found", "Unknown incident.");
            // model B: the incident's event is authorised before the roster is loaded or the AI is called
            if (!await me.IsEventAdmin(i.EventId)) return NoAccess;
            var staff = await db.Staff.Where(s => s.EventId == i.EventId).ToListAsync();
            var advice = await ai.Dispatch(i, staff);
            // a valid answer, even with no candidates, is shown as returned; only a failure falls back, and the label says which
            var d = advice.Value ?? DispatchRules.Rank(i, staff, (await db.Events.FindAsync(i.EventId))!, Now(c));
            http.Response.Headers["X-Sentra-Dispatch-Source"] = advice.Value is null ? "fallback_rules" : "ai";
            http.Response.Headers["X-Sentra-Ai-State"] = health.State;
            // proposals are never applied: the supervisor assigns through /assign; we only remember rank 1 to audit overrides
            i.SuggestedStaffId = d.Candidates.FirstOrDefault()?.StaffId;
            await db.SaveChangesAsync();
            return Ok(d);
        }).RequireAuthorization(SupabaseAuth.AdminPolicy);
        api.MapGet("/incidents/{id:guid}/timeline", async (Guid id, SentraDb db, CurrentUser me) =>
        {
            if (await db.Incidents.FindAsync(id) is not { } i) return Http.Error(404, "not_found", "Unknown incident.");
            if (!await me.CanAccess(i.EventId)) return NoAccess;
            return Ok(await db.Audit.Where(a => a.EntityId == id).OrderBy(a => a.At).ThenBy(a => a.Id).Select(a => a.Dto()).ToListAsync());
        });
        // M2-17 black box: the incident exactly as it was at a moment, rebuilt from the audit trail
        api.MapGet("/incidents/{id:guid}/replay", async (Guid id, string at, SentraDb db, CurrentUser me) =>
        {
            if (await db.Incidents.FindAsync(id) is not { } i) return Http.Error(404, "not_found", "Unknown incident.");
            if (!await me.CanAccess(i.EventId)) return NoAccess;
            if (!at.EndsWith('Z') || !DateTime.TryParse(at, null, System.Globalization.DateTimeStyles.AdjustToUniversal | System.Globalization.DateTimeStyles.AssumeUniversal, out var utc))
                return Http.Error(400, "invalid", "at must be a UTC timestamp ending in Z.");
            utc = utc.AddTicks(TimeSpan.TicksPerMillisecond - 1); // timestamps travel with ms precision: include that whole millisecond
            var snap = await db.Audit.Where(a => a.EntityId == id && a.At <= utc && a.Snapshot != null).OrderByDescending(a => a.At).ThenByDescending(a => a.Id).Select(a => a.Snapshot).FirstOrDefaultAsync();
            return snap is null ? Http.Error(404, "not_found", "The incident did not exist yet at that time.") : Results.Content(snap, "application/json");
        });

        // ---------- staff (M2-06, M2-20) ----------
        api.MapGet("/staff", async (Guid event_id, SentraDb db, CurrentUser me) =>
            await me.CanAccess(event_id) ? Ok(await db.Staff.Where(s => s.EventId == event_id).OrderBy(s => s.DisplayName).Select(s => s.Dto()).ToListAsync()) : NoAccess);
        api.MapGet("/me", async (Guid event_id, CurrentUser me) =>
            await me.CanAccess(event_id) ? Ok(new { user_id = me.Id, me.Email, role = AuditLog.Name(me.Role), staff = (await me.StaffIn(event_id))?.Dto() }) : NoAccess);
        api.MapPost("/staff/{id:guid}/status", async (Guid id, StaffStatusRequest r, SentraDb db, CurrentUser me, Notifier notify, Idempotency idem, TimeProvider c) =>
        {
            if (await db.Staff.FindAsync(id) is not { } s) return Http.Error(404, "not_found", "Unknown staff.");
            if (!await me.CanAccess(s.EventId)) return NoAccess;
            if (!await me.IsEventAdmin(s.EventId) && (await me.StaffIn(s.EventId))?.Id != id) return Http.Error(403, "forbidden", "You can only change your own status.");
            return await idem.Run(r.RequestId, $"staff-status:{id}", r, async () =>
            {
                s.Status = r.Status; s.Version++;
                AuditLog.Add(db, Now(c), s, "status", Actor.Human(me.Id), null);
                await db.SaveChangesAsync();
                await notify.StaffUpdated(s);
                return (200, s.Dto());
            });
        });
        api.MapPost("/staff/{id:guid}/location", async (Guid id, StaffLocationRequest r, SentraDb db, CurrentUser me, Notifier notify) =>
        {
            if (await db.Staff.FindAsync(id) is not { } s) return Http.Error(404, "not_found", "Unknown staff.");
            if ((await me.StaffIn(s.EventId))?.Id != id) return Http.Error(403, "forbidden", "Positions come from the person's own device.");
            if (r.Location.ObservedAt <= s.Location.ObservedAt) return Ok(s.Dto()); // older than what we have (M2-19)
            s.Location = r.Location.Entity(); s.Version++;
            await db.SaveChangesAsync();
            await notify.StaffUpdated(s);
            return Ok(s.Dto());
        });
        api.MapPost("/staff/import", async (Guid event_id, HttpRequest req, SentraDb db, TimeProvider c) =>
        {
            if (!await db.Events.AnyAsync(e => e.Id == event_id)) return Http.Error(404, "not_found", "Unknown event.");
            using var reader = new StreamReader(req.Body);
            var csv = await reader.ReadToEndAsync();
            if (csv.Length > 2_000_000) return Http.Error(413, "too_large", "CSV over 2 MB.");
            return Ok(await StaffCsv.Import(db, event_id, csv, Now(c)));
        }).RequireAuthorization(SupabaseAuth.AdminPolicy).Accepts<string>("text/csv");

        // ---------- channels and messages (M2-07) ----------
        api.MapGet("/channels", async (Guid event_id, SentraDb db, CurrentUser me) =>
        {
            if (!await me.CanAccess(event_id)) return NoAccess;
            var staff = await me.StaffIn(event_id);
            var all = await db.Channels.Where(c => c.EventId == event_id).OrderBy(c => c.Name).ToListAsync();
            var lead = await me.IsEventAdmin(event_id);
            return Ok(all.Where(c => Access.CanRead(c, staff, lead, me.IsGuest)).Select(c => c.Dto()));
        });
        api.MapGet("/channels/{id:guid}/messages", async (Guid id, int? limit, SentraDb db, CurrentUser me) =>
        {
            if (await db.Channels.FindAsync(id) is not { } ch) return Http.Error(404, "not_found", "Unknown channel.");
            if (!await me.CanAccess(ch.EventId) || !Access.CanRead(ch, await me.StaffIn(ch.EventId), await me.IsEventAdmin(ch.EventId), me.IsGuest)) return Http.Error(403, "forbidden", "Not a member of this channel.");
            var n = Math.Clamp(limit ?? 100, 1, 500);
            var list = await db.Messages.Where(m => m.ChannelId == id).OrderByDescending(m => m.CreatedAt).Take(n).ToListAsync();
            return Ok(list.OrderBy(m => m.CreatedAt).Select(m => m.Dto()));
        });
        api.MapGet("/messages/direct", async (Guid event_id, SentraDb db, CurrentUser me) =>
        {
            if (!await me.CanAccess(event_id)) return NoAccess;
            if (await me.StaffIn(event_id) is not { } s) return Ok(Array.Empty<MessageDto>());
            return Ok(await db.Messages.Where(m => m.EventId == event_id && m.ChannelId == null && (m.SenderId == s.Id || m.RecipientId == s.Id)).OrderBy(m => m.CreatedAt).Select(m => m.Dto()).ToListAsync());
        });
        api.MapPost("/messages", async (MessageCreate r, SentraDb db, CurrentUser me, Notifier notify, AiQueue ai, TimeProvider c) =>
        {
            if (!await me.CanAccess(r.EventId)) return NoAccess;
            if (await me.StaffIn(r.EventId) is not { } sender) return Http.Error(403, "forbidden", "Only staff of the event can send messages.");
            if ((r.ChannelId is null) == (r.RecipientId is null)) return Http.Error(400, "invalid", "Set exactly one of channel_id or recipient_id.");
            var body = r.Body?.Trim() ?? "";
            if (body.Length is 0 or > 2000) return Http.Error(400, "invalid", "body must be 1–2000 characters.");
            if (r.ChannelId is { } chId)
            {
                var ch = await db.Channels.FindAsync(chId);
                if (ch is null || ch.EventId != r.EventId) return Http.Error(404, "not_found", "Unknown channel.");
                var lead = await me.IsEventAdmin(r.EventId);
                if (!Access.CanRead(ch, sender, lead)) return Http.Error(403, "forbidden", "Not a member of this channel.");
                if (ch.Name == "announcements" && !lead) return Http.Error(403, "forbidden", "Only admins post announcements.");
            }
            else if (!await db.Staff.AnyAsync(s => s.Id == r.RecipientId && s.EventId == r.EventId)) return Http.Error(404, "not_found", "Unknown recipient.");
            if (await db.Messages.FindAsync(r.Id) is { } dup)
                return dup.SenderId == sender.Id && dup.Body == body ? Ok(dup.Dto()) : Http.Error(409, "duplicate_id", "A message with this id and different content exists.");
            var now = Now(c);
            var m = new Message { Id = r.Id, EventId = r.EventId, SenderId = sender.Id, ChannelId = r.ChannelId, RecipientId = r.RecipientId, Body = body, Priority = r.Priority,
                CreatedAt = now, ExpiresAt = now.AddMinutes(15), DeliveryState = DeliveryState.Relayed }; // the hub holds it ("queued" means not yet at the hub in the console)
            db.Messages.Add(m);
            await db.SaveChangesAsync();
            await notify.MessageReceived(m);
            if (m.ChannelId is not null) ai.Enqueue(m.Id);
            return Ok(m.Dto());
        });

        // ---------- AI state and stored analyses ----------
        // operator-visible state of the AI integration (ok, degraded, misconfigured, contract_violation); never exposes a credential
        api.MapGet("/ai/status", (AiHealth health) => Ok(health.Snapshot()));
        // Situation summary (AI contract 0.3.0): the hub builds the snapshot from its own records, with ids and enumerations only
        // (no descriptions, no message text, no names). Event administrators only. A failure is "unavailable", never an invented summary.
        api.MapPost("/ai/summary", async (Guid event_id, string? language, SentraDb db, AiClient ai, CurrentUser me, TimeProvider c) =>
        {
            if (!await db.Events.AnyAsync(e => e.Id == event_id)) return Http.Error(404, "not_found", "Unknown event.");
            if (!await me.IsEventAdmin(event_id)) return NoAccess;
            var lang = language is "ro" ? "ro" : "en";
            var incidents = await db.Incidents.Where(i => i.EventId == event_id).ToListAsync();
            var staff = await db.Staff.Where(s => s.EventId == event_id).ToListAsync();
            if (incidents.Count > 1000 || staff.Count > 1000) return Http.Error(413, "snapshot_too_large", "The event has more records than one summary accepts. No partial summary is produced.");
            var now = Now(c);
            var asOf = new[] { now }.Concat(incidents.Select(i => i.UpdatedAt)).Max();
            var snapshotId = $"hub-{asOf:yyyyMMddHHmmss}";
            var result = await ai.Summarize(event_id, snapshotId, new
            {
                snapshot_id = snapshotId, event_id, as_of = asOf, language = lang,
                incidents = incidents.Select(i => new { i.Id, i.EventId, i.Category, i.Priority, i.Status, i.AssigneeId, i.CreatedAt, i.UpdatedAt }),
                staff = staff.Select(s => new { s.Id, s.EventId, s.Status }),
            });
            return result.Value is { } summary ? Results.Content(summary.GetRawText(), "application/json")
                : Http.Error(503, "ai_unavailable", "The situation summary is unavailable. Incidents and dispatch are unaffected.");
        }).RequireAuthorization(SupabaseAuth.AdminPolicy);
        // backfill after a reload: only analyses of messages the caller may read, evaluated now against current membership
        api.MapGet("/analyses", async (Guid event_id, SentraDb db, CurrentUser me) =>
        {
            if (!await me.CanAccess(event_id)) return NoAccess;
            var staff = await me.StaffIn(event_id);
            var lead = await me.IsEventAdmin(event_id);
            var channels = (await db.Channels.Where(c => c.EventId == event_id).ToListAsync()).ToDictionary(c => c.Id);
            var rows = await (from a in db.AiAnalyses where a.EventId == event_id
                              join m in db.Messages on a.SourceMessageId equals m.Id
                              orderby a.CreatedAt select new { a.Json, m.ChannelId, m.SenderId, m.RecipientId }).ToListAsync();
            var visible = rows.Where(x => x.ChannelId is { } ch ? channels.TryGetValue(ch, out var c) && Access.CanRead(c, staff, lead)
                : staff is not null && (x.SenderId == staff.Id || x.RecipientId == staff.Id)).Select(x => x.Json);
            return Results.Content("[" + string.Join(",", visible) + "]", "application/json");
        });

        // ---------- crowd forecasts (read side of M3's output) ----------
        api.MapGet("/crowd/forecasts", async (Guid event_id, SentraDb db, CurrentUser me) =>
        {
            if (!await me.CanAccess(event_id)) return NoAccess;
            var rows = await db.CrowdForecasts.Where(f => f.EventId == event_id).OrderBy(f => f.TargetAt).Select(f => f.Json).ToListAsync();
            return Results.Content("[" + string.Join(",", rows) + "]", "application/json");
        });

        // ---------- gateway (M2-13): authenticated per envelope by HMAC, not by a user token ----------
        app.MapPost("/api/gateway/envelopes", async (GatewayBatch b, Gateway gw) => Ok(new { results = await gw.Accept(b) })).AllowAnonymous();

        // downlink: the gateway long-polls for hub-signed envelopes after its cursor (shared/protocols/gateway.md)
        app.MapGet("/api/gateway/outbox", async (Guid event_id, long? after, int? wait, HttpRequest req, IConfiguration cfg, SentraDb db, OutboxSignal signal,
            Notifier notify, TimeProvider c, CancellationToken ct) =>
        {
            var cursor = Math.Max(0, after ?? 0);
            if (GatewayRequestAuth.Check(req, cfg, Now(c), event_id, cursor) is { } why) return Http.Error(401, "unauthorized", why);
            var waiter = signal.Next; // taken before the read, so nothing added in between is missed
            var rows = await OutboxReader.After(db, event_id, cursor, Now(c), 100);
            if (rows.Count == 0 && Math.Clamp(wait ?? 25, 0, 30) is var secs and > 0)
            {
                try { await Task.WhenAny(waiter, Task.Delay(TimeSpan.FromSeconds(secs), ct)); } catch (OperationCanceledException) { }
                if (ct.IsCancellationRequested) return Results.Empty;
                rows = await OutboxReader.After(db, event_id, cursor, Now(c), 100);
            }
            return Ok(new
            {
                entries = rows.Select(r => new { seq = r.Seq, envelope = System.Text.Json.Nodes.JsonNode.Parse(r.EnvelopeJson) }),
                next_after = rows.Count > 0 ? rows[^1].Seq : cursor,
                // newest seq the hub has; below the gateway's cursor means the hub database was reset: start again from 0
                latest_seq = await db.Outbox.Where(o => o.EventId == event_id).MaxAsync(o => (long?)o.Seq) ?? 0,
            });
        }).AllowAnonymous();
        // guest view: a read-only token for the live event, only when Sentra:GuestView is on
        app.MapPost("/api/guest/session", (GuestView g) =>
        {
            if (!g.Enabled) return Http.Error(404, "not_found", "Guest view is off on this hub.");
            var (token, expires) = g.Issue();
            return Ok(new { access_token = token, expires_at = expires });
        }).AllowAnonymous();
        app.MapGet("/api/gateway/hub-key", (HubSigner s) => Ok(new { key_id = HubSigner.KeyId, algorithm = "ECDSA-P256-SHA256", signature_format = "der-base64url", public_key_pem = s.PublicKeyPem }))
            .AllowAnonymous();

        // ---------- digital red card ----------
        RedCards.Map(api);

        // ---------- audit and analytics (M2-16, M2-18) ----------
        api.MapGet("/audit", async (Guid event_id, Guid? entity_id, int? limit, SentraDb db, CurrentUser me) =>
        {
            if (!await me.IsEventAdmin(event_id)) return NoAccess;
            var q = db.Audit.Where(a => a.EventId == event_id);
            if (entity_id is { } e) q = q.Where(a => a.EntityId == e);
            return Ok(await q.OrderByDescending(a => a.Id).Take(Math.Clamp(limit ?? 200, 1, 2000)).Select(a => a.Dto()).ToListAsync());
        }).RequireAuthorization(SupabaseAuth.AdminPolicy);
        api.MapGet("/analytics", async (Guid event_id, SentraDb db, TimeProvider c, CurrentUser me) =>
        {
            if (!await db.Events.AnyAsync(e => e.Id == event_id)) return Http.Error(404, "not_found", "Unknown event.");
            return await me.IsEventAdmin(event_id) ? Ok(await Analytics.Build(db, event_id, Now(c))) : NoAccess;
        }).RequireAuthorization(SupabaseAuth.AdminPolicy);
    }
}
