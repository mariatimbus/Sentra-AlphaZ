#!/usr/bin/env python3
"""SENTRA simulation tools (standard library only).

  python3 sim.py pi       [--hub URL] [--speed S]   fake Raspberry Pi gateway: streams signed BLE envelopes
  python3 sim.py monitor  [--hub URL]               live terminal view of what the hub holds
  python3 sim.py token                              print an admin token for apps/web/.env.local (VITE_DEV_TOKEN)
"""
import argparse, base64, hashlib, hmac, json, os, queue, random, sys, threading, time, uuid
import urllib.error, urllib.request
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
EVENT = "00000000-0000-0000-0000-000000000001"
_installed_secret = os.path.expanduser("~/.config/sentra/simulation.secret")  # backend/deploy/install.sh
JWT_SECRET = (open(_installed_secret).read().strip().encode() if os.path.exists(_installed_secret)
              else b"sentra-local-simulation-secret-0123456789abcdef")  # run_hub.sh without an install
KEY_ID = "pi1"

C = {"g": "\033[32m", "y": "\033[33m", "r": "\033[31m", "c": "\033[36m", "m": "\033[35m", "b": "\033[1m", "d": "\033[2m", "x": "\033[0m"}


def b64url(b): return base64.urlsafe_b64encode(b).decode().rstrip("=")


def admin_token():
    """HS256 token the hub accepts in simulation mode (stands in for a Supabase admin login)."""
    head = b64url(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    now = int(time.time())
    body = b64url(json.dumps({"sub": "sim-admin", "email": "sim-admin@sentra.local", "aud": "authenticated", "iss": "sentra-simulation",
                              "app_role": "admin", "iat": now, "exp": now + 86400}).encode())
    sig = b64url(hmac.new(JWT_SECRET, f"{head}.{body}".encode(), hashlib.sha256).digest())
    return f"{head}.{body}.{sig}"


def http(hub, method, path, body=None, token=None):
    req = urllib.request.Request(hub + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read() or "null")


def ts(dt): return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


# ---------------------------------------------------------------- fake Raspberry Pi gateway
REPORTS = [
    ("medical", "urgent", "Person fainted near the barrier, conscious but dizzy"),
    ("medical", "critical", "Unconscious person, not responding, needs paramedic"),
    ("security", "urgent", "Fight starting between two groups"),
    ("crowd", "urgent", "Crowd pushing hard at the front barrier"),
    ("fire_safety", "critical", "Smoke coming from a food truck generator"),
    ("infrastructure", "normal", "Light tower flickering, cable looks damaged"),
    ("logistics", "low", "Water station running out of cups"),
]
ROLE_DEPTS = {"medical_responder": ["medical"], "security_responder": ["security"], "fire_safety": ["fire_safety"],
              "logistics": ["logistics"], "supervisor": ["security"]}
CHAT = ["On my way", "Need one more person here", "Area is calm now", "Can someone bring a radio?",
        "Queue at the gate is getting long", "Medical tent is full", "Checking it now", "Copy that"]


def sign(env, key):
    canon = "\n".join(str(x) for x in [env["protocol_version"], env["message_id"], env["event_id"], env["sender_id"],
                                       env["recipient_id"] or "", env["channel_id"] or "", env["type"], env["priority"],
                                       env["created_at"], env["expires_at"], env["payload"]])
    env["authentication_tag"] = b64url(hmac.new(key, canon.encode(), hashlib.sha256).digest())
    return env


def envelope(key, sender, kind, payload, priority="normal", channel=None):
    now = datetime.now(timezone.utc)
    return sign({"protocol_version": 1, "message_id": str(uuid.uuid4()), "event_id": EVENT, "sender_id": sender,
                 "recipient_id": None, "channel_id": channel, "type": kind, "priority": priority,
                 "created_at": ts(now), "expires_at": ts(now + timedelta(minutes=15)), "hop_limit": random.randint(2, 6),
                 "payload": json.dumps(payload), "key_id": KEY_ID}, key)


def hub_verifier(hub):
    """Phones check that a downlink envelope really comes from the hub (ECDSA P-256 public key)."""
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
    except ImportError:
        return None
    pem = http(hub, "GET", "/api/gateway/hub-key")["public_key_pem"]
    pub = serialization.load_pem_public_key(pem.encode())

    def verify(env):
        canon = "\n".join(str(x) for x in [env["protocol_version"], env["message_id"], env["event_id"], env["sender_id"],
                                           env["recipient_id"] or "", env["channel_id"] or "", env["type"], env["priority"],
                                           env["created_at"], env["expires_at"], env["payload"]])
        tag = env["authentication_tag"]
        try:
            pub.verify(base64.urlsafe_b64decode(tag + "=" * (-len(tag) % 4)), canon.encode(), ec.ECDSA(hashes.SHA256()))
            return True
        except (InvalidSignature, ValueError):
            return False
    return verify


def run_pi(a):
    key = base64.b64decode(open(a.key).read().strip())
    tok = admin_token()
    ev = http(a.hub, "GET", f"/api/events/{EVENT}", token=tok)
    staff = http(a.hub, "GET", f"/api/staff?event_id={EVENT}", token=tok)
    zones, channels = ev["zones"], ev["channels"]
    names = {s["id"]: s["display_name"] for s in staff}
    names["00000000-0000-0000-0000-000000000000"] = "HUB"
    chname = {c["id"]: c["name"] for c in channels}
    verify = hub_verifier(a.hub)
    print(f"{C['b']}Fake Raspberry Pi gateway 'raspberry-pi-1'{C['x']} -> {a.hub}")
    print(f"{C['d']}event: {ev['name']} | {len(staff)} staff | {len(zones)} zones | {len(channels)} channels | "
          f"hub signatures {'checked' if verify else 'NOT checked (pip install cryptography)'}{C['x']}\n")
    sent_before = []
    uplinked = set()                 # message ids this Pi already carried up (the hub echoes them back down)
    answers = queue.Queue()          # what the fake phones say back, sent with the next uplink batch
    pending = []                     # store-and-forward: unsent (envelope, label) pairs survive a hub outage
    lock = threading.Lock()

    def say(line):
        with lock:
            print(f"{datetime.now():%H:%M:%S}  {line}", flush=True)

    field = [x for x in staff if "supervisor" not in x["roles"]]  # supervisors sit at consoles: the fake phones leave them alone

    def make():
        who = random.choice(field)
        s = who["id"]
        r = random.random()
        if r < 0.50:
            z = random.choice(zones)
            loc = {"zone_id": z["id"], "coordinates": {"latitude": z["latitude"] + random.uniform(-3e-4, 3e-4),
                                                       "longitude": z["longitude"] + random.uniform(-3e-4, 3e-4)},
                   "observed_at": ts(datetime.now(timezone.utc)), "accuracy_m": random.choice([5, 10, 20]), "source": "gps"}
            return envelope(key, s, "location", {"location": loc}), f"location  {names[s]} -> {z['short']}"
        if r < 0.67:
            st = random.choice(["available", "available", "busy", "off_duty"])
            return envelope(key, s, "status", {"status": st}), f"status    {names[s]} -> {st}"
        if r < 0.955:
            depts = {d for role in who["roles"] for d in ROLE_DEPTS.get(role, [])}
            ch = random.choice([c for c in channels if not c["admin_only"] and c["name"] != "announcements"
                                and (c["department"] is None or c["department"] in depts)])  # the hub enforces channel rules
            body = random.choice(CHAT)
            return envelope(key, s, "message", {"body": body}, channel=ch["id"]), f"message   {names[s]} in #{ch['name']}: {body}"
        if r < 0.993:  # about one incident a minute at the default speed
            cat, pr, desc = random.choice(REPORTS)
            z = random.choice(zones)
            loc = {"zone_id": z["id"], "coordinates": None, "observed_at": ts(datetime.now(timezone.utc)), "accuracy_m": None, "source": "manual"}
            return envelope(key, s, "incident_report", {"category": cat, "description": desc, "location": loc}, priority=pr), \
                f"{C['y']}REPORT    {names[s]} @ {z['short']}: [{pr}] {desc}{C['x']}"
        return envelope(key, s, "sos", {"description": "SOS button pressed"}, priority="critical"), f"{C['r']}{C['b']}SOS       {names[s]}{C['x']}"

    # ---- fake phones: react to what the Pi broadcast over BLE
    def phone_reacts(env):
        p = json.loads(env["payload"])
        to = env["recipient_id"]
        if env["type"] == "message" and to:
            time.sleep(random.uniform(0.5, 2.5))       # phone in range receives it and confirms
            answers.put((envelope(key, to, "ack", {"message_id": env["message_id"]}), f"{C['m']}ACK       {names.get(to, '?')}'s phone got the message{C['x']}"))
        elif env["type"] == "assignment":
            time.sleep(random.uniform(2, 6))            # responder reads it and decides
            ok = random.random() < 0.85
            body = {"incident_id": p["incident_id"], "accepted": ok, "expected_version": p["version"]}
            if not ok:
                body["reason"] = "Too far away, already helping someone"
            answers.put((envelope(key, to, "incident_ack", body, priority=env["priority"]),
                         f"{C['m']}{'ACCEPTS' if ok else 'DECLINES'}   {names.get(to, '?')} {'accepts' if ok else 'declines'} the assignment{C['x']}"))

    def downlink():
        cursor_file = os.path.join(HERE, "pi-cursor.txt")
        cursor = int(open(cursor_file).read()) if os.path.exists(cursor_file) else 0
        while True:
            t = int(time.time())
            sig = b64url(hmac.new(key, f"GET\n/api/gateway/outbox\n{EVENT}\n{cursor}\n{t}".encode(), hashlib.sha256).digest())
            req = urllib.request.Request(f"{a.hub}/api/gateway/outbox?event_id={EVENT}&after={cursor}&wait=25",
                                         headers={"X-Gateway-Key-Id": KEY_ID, "X-Gateway-Timestamp": str(t), "X-Gateway-Signature": sig})
            try:
                with urllib.request.urlopen(req, timeout=35) as r:
                    body = json.loads(r.read())
            except (urllib.error.URLError, OSError) as ex:
                say(f"{C['r']}downlink: hub unreachable ({ex}), retrying{C['x']}")
                time.sleep(3)
                continue
            for entry in body["entries"]:
                env = entry["envelope"]
                if env["message_id"] in uplinked:
                    continue                            # came from this Pi's own phones: already in this mesh
                if verify and not verify(env):
                    say(f"{C['r']}{C['b']}DROPPED   bad hub signature on {env['type']} {env['message_id']}{C['x']}")
                    continue
                p = json.loads(env["payload"])
                to = names.get(env["recipient_id"], "") if env["recipient_id"] else f"#{chname.get(env['channel_id'], 'all')}"
                what = {"message": lambda: f"{names.get(env['sender_id'], '?')}: {p.get('body')}",
                        "assignment": lambda: f"ASSIGNED [{env['priority']}] {p.get('category')}: {p.get('description')}",
                        "incident_update": lambda: f"incident now {p.get('status')}"}.get(env["type"], lambda: env["type"])()
                say(f"{C['c']}{C['b']}BLE OUT{C['x']}{C['c']}   -> {to}: {what}{C['x']}")
                threading.Thread(target=phone_reacts, args=(env,), daemon=True).start()
            cursor = body["next_after"]
            if body.get("latest_seq", cursor) < cursor:      # hub database was reset
                say(f"{C['y']}downlink: hub outbox restarted, resetting cursor{C['x']}")
                cursor = 0
            open(cursor_file, "w").write(str(cursor))   # survives a Pi restart

    threading.Thread(target=downlink, daemon=True).start()

    while True:
        batch = []
        while not answers.empty():
            batch.append(answers.get())
        for _ in range(random.randint(1, 2)):
            e, label = make()
            batch.append((e, label)); sent_before.append((e, label))
        if sent_before and random.random() < 0.15:  # same message reached the Pi over a second BLE path
            e, label = random.choice(sent_before[-20:])
            batch.append((e, f"{C['d']}(again via 2nd path) {label}{C['x']}"))
        pending.extend(batch)
        uplinked.update(e["message_id"] for e, _ in pending)  # before sending: the hub may echo it down at once
        try:
            res = http(a.hub, "POST", "/api/gateway/envelopes", {"gateway_id": "raspberry-pi-1", "envelopes": [e for e, _ in pending[:200]]})["results"]
            for (e, label), r in zip(pending, res):
                col = {"accepted": "g", "duplicate": "c"}.get(r["result"], "r")
                why = f" ({r['reason']})" if r["reason"] else ""
                say(f"{C['g']}BLE IN{C['x']}    {C[col]}{r['result']:<9}{C['x']}{why} {label}")
            del pending[:len(res)]
        except (urllib.error.URLError, OSError) as ex:
            say(f"{C['r']}uplink: hub unreachable ({ex}); {len(pending)} envelopes kept, will retry{C['x']}")
        time.sleep(random.uniform(2.0, 5.0) / a.speed)


# ---------------------------------------------------------------- live monitor
def run_monitor(a):
    tok = admin_token()
    ev = http(a.hub, "GET", f"/api/events/{EVENT}", token=tok)
    zname = {z["id"]: z["short"] for z in ev["zones"]}
    chname = {c["id"]: c["name"] for c in ev["channels"]}
    pcol = {"critical": "r", "urgent": "y", "normal": "x", "low": "d"}
    scol = {"available": "g", "busy": "y", "off_duty": "d", "offline_unknown": "r"}
    while True:
        try:
            health = http(a.hub, "GET", "/health")
            inc = http(a.hub, "GET", f"/api/incidents?event_id={EVENT}", token=tok)
            staff = http(a.hub, "GET", f"/api/staff?event_id={EVENT}", token=tok)
            names = {s["id"]: s["display_name"] for s in staff}
            msgs = []
            for cid in chname:
                msgs += http(a.hub, "GET", f"/api/channels/{cid}/messages?limit=5", token=tok)
            msgs.sort(key=lambda m: m["created_at"], reverse=True)
            direct = sorted(http(a.hub, "GET", f"/api/messages/direct?event_id={EVENT}", token=tok), key=lambda m: m["created_at"], reverse=True)
        except (urllib.error.URLError, OSError) as ex:
            print(f"\033[2J\033[H{C['r']}hub unreachable at {a.hub}: {ex}{C['x']}"); time.sleep(2); continue

        out = [f"\033[2J\033[H{C['b']}SENTRA hub monitor{C['x']}  {a.hub}  health={C['g']}{health['status']}{C['x']} db={health['database']}  {datetime.now():%H:%M:%S}",
               f"{C['d']}{ev['name']}  (refreshes every 2 s, Ctrl+C to quit){C['x']}", ""]
        open_inc = [i for i in inc if i["status"] not in ("resolved", "cancelled")]
        out.append(f"{C['b']}INCIDENTS{C['x']}  total {len(inc)} · open {len(open_inc)} · critical {sum(i['priority']=='critical' for i in open_inc)}")
        for i in inc[:10]:
            z = zname.get((i.get("location") or {}).get("zone_id"), "?")
            out.append(f"  {C[pcol[i['priority']]]}{i['priority']:<8}{C['x']} {i['status']:<12} {i['category']:<14} {z:<9} "
                       f"{i['description'][:40]:<40} {C['d']}by {names.get(i['reporter_id'], '?')}{C['x']}"
                       + (f" {C['c']}-> {names.get(i['assignee_id'], '?')}{C['x']}" if i.get("assignee_id") else ""))
        out += ["", f"{C['b']}STAFF{C['x']}"]
        for s in staff:
            loc = s.get("location") or {}
            out.append(f"  {s['display_name']:<18} {C[scol.get(s['status'], 'x')]}{s['status']:<16}{C['x']} {zname.get(loc.get('zone_id'), '?'):<9} "
                       f"{C['d']}seen {(loc.get('observed_at') or '')[11:19]}{C['x']}")
        dcol = {"queued": "y", "relayed": "c", "delivered": "g", "read": "g", "expired": "r", "failed": "r"}
        out += ["", f"{C['b']}DIRECT MESSAGES FROM THE CONSOLE{C['x']}  {C['d']}relayed (hub has it) -> delivered (phone ACK){C['x']}"]
        for m in direct[:5]:
            out.append(f"  {m['created_at'][11:19]} to {names.get(m['recipient_id'], '?'):<18} {C[dcol.get(m['delivery_state'], 'x')]}{m['delivery_state']:<10}{C['x']} {m['body'][:50]}")
        if not direct:
            out.append(f"  {C['d']}none yet: send one from the web console (Chat -> a person){C['x']}")
        out += ["", f"{C['b']}LATEST CHANNEL MESSAGES{C['x']}"]
        for m in msgs[:8]:
            out.append(f"  {m['created_at'][11:19]} #{chname.get(m['channel_id'], '?'):<14} {names.get(m['sender_id'], '?'):<18} {m['body']}")
        print("\n".join(out), flush=True)
        time.sleep(2)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=["pi", "monitor", "token"])
    p.add_argument("--hub", default="http://localhost:5080")
    p.add_argument("--speed", type=float, default=1.0)
    installed = os.path.expanduser("~/.config/sentra/gateway.key")  # backend/deploy/install.sh
    p.add_argument("--key", default=installed if os.path.exists(installed) else os.path.join(HERE, "gateway.key"),
                   help="gateway key file (default: the installed hub's, else the one run_hub.sh made)")
    args = p.parse_args()
    sys.stdout.reconfigure(line_buffering=True)
    if args.mode == "token":
        print(admin_token()); sys.exit()
    try:
        (run_pi if args.mode == "pi" else run_monitor)(args)
    except KeyboardInterrupt:
        pass
