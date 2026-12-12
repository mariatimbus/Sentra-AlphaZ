using System.Net;
using Microsoft.EntityFrameworkCore;

namespace Sentra.Tests;

public class RedCardTests : IClassFixture<TestApp>
{
    private readonly TestApp app;
    public RedCardTests(TestApp app) => this.app = app;

    // demo staff: 17 stage manager, 18 sound, 21 safety officer, 22 security chief, 23 commander, 1 medic
    private const string Main = "00000000-0000-0000-0000-000000000201";
    private static Task<HttpResponseMessage> Raise(HttpClient c, Guid id, string zone = Main) =>
        c.PostAsync("/api/red-cards", J.Body(new { id, event_id = TestApp.Event, zone_id = Guid.Parse(zone), reason = "SIMULATION: crush at the barrier" }));

    [Fact]
    public async Task Three_different_voting_roles_stop_the_show_and_every_step_is_recorded()
    {
        HttpClient stage = await app.Volunteer(17), sound = await app.Volunteer(18), safety = await app.Volunteer(21), chief = await app.Volunteer(22), medic = await app.Volunteer(1);
        var id = Guid.NewGuid();
        Assert.Equal(HttpStatusCode.Forbidden, (await Raise(medic, id)).StatusCode);
        Assert.Equal(HttpStatusCode.Forbidden, (await Raise(sound, id)).StatusCode);

        var card = await (await Raise(stage, id)).Read();
        Assert.Equal("raised", card.GetProperty("status").GetString());
        Assert.Equal(1, card.GetProperty("votes").GetArrayLength());
        var alerted = card.GetProperty("recipient_ids").EnumerateArray().Select(x => x.GetString()).ToList();
        Assert.Contains(TestApp.StaffNo(18).ToString(), alerted);            // sound
        Assert.Contains(TestApp.StaffNo(8).ToString(), alerted);             // security responder at the Main Stage
        Assert.DoesNotContain(TestApp.StaffNo(9).ToString(), alerted);       // security responder elsewhere
        Assert.DoesNotContain(TestApp.StaffNo(17).ToString(), alerted);      // whoever raised it
        // a second card for the same stage is the same card
        Assert.Equal(id, (await (await Raise(safety, Guid.NewGuid())).Read()).GetProperty("id").GetGuid());

        Assert.Equal(HttpStatusCode.OK, (await sound.PostAsync($"/api/red-cards/{id}/receipt", null)).StatusCode);
        Assert.Equal(HttpStatusCode.Forbidden, (await medic.PostAsync($"/api/red-cards/{id}/receipt", null)).StatusCode);
        Assert.Equal(HttpStatusCode.Forbidden, (await sound.PostAsync($"/api/red-cards/{id}/vote", null)).StatusCode);
        // the same person twice is still one vote
        var twice = await (await stage.PostAsync($"/api/red-cards/{id}/vote", null)).Read();
        Assert.Equal(1, twice.GetProperty("votes").GetArrayLength());

        var two = await (await safety.PostAsync($"/api/red-cards/{id}/vote", null)).Read();
        Assert.Equal("raised", two.GetProperty("status").GetString());
        var three = await (await chief.PostAsync($"/api/red-cards/{id}/vote", null)).Read();
        Assert.Equal("stopped", three.GetProperty("status").GetString());
        Assert.NotEqual(System.Text.Json.JsonValueKind.Null, three.GetProperty("decided_at").ValueKind);
        Assert.Equal(1, three.GetProperty("receipts").GetArrayLength());

        await app.With(async db =>
        {
            var steps = await db.Audit.Where(a => a.EntityId == id).OrderBy(a => a.Id).Select(a => a.Action).ToListAsync();
            Assert.Equal(["raised", "received", "vote", "stopped"], steps);
        });
    }

    [Fact]
    public async Task Two_people_in_one_role_count_once_and_a_false_alarm_can_be_stood_down()
    {
        HttpClient stage = await app.Volunteer(17), commander = await app.Volunteer(23), safety = await app.Volunteer(21);
        await app.With(async db =>
        {
            var medic = (await db.Staff.FindAsync(TestApp.StaffNo(2)))!;
            medic.Roles = ["stage_manager"]; // a second stage manager
            await db.SaveChangesAsync();
        });
        var other = await app.Volunteer(2);
        var id = Guid.NewGuid();
        Assert.Equal(HttpStatusCode.OK, (await Raise(stage, id, "00000000-0000-0000-0000-000000000202")).StatusCode);
        Assert.Equal(HttpStatusCode.Conflict, (await other.PostAsync($"/api/red-cards/{id}/vote", null)).StatusCode);
        Assert.Equal(HttpStatusCode.Forbidden, (await safety.PostAsync($"/api/red-cards/{id}/stand-down", J.Body(new { reason = "x" }))).StatusCode);
        Assert.Equal(HttpStatusCode.BadRequest, (await commander.PostAsync($"/api/red-cards/{id}/stand-down", J.Body(new { reason = " " }))).StatusCode);
        var down = await (await commander.PostAsync($"/api/red-cards/{id}/stand-down", J.Body(new { reason = "False alarm" }))).Read();
        Assert.Equal("stood_down", down.GetProperty("status").GetString());
        Assert.Equal(HttpStatusCode.Conflict, (await safety.PostAsync($"/api/red-cards/{id}/vote", null)).StatusCode);
    }
}
