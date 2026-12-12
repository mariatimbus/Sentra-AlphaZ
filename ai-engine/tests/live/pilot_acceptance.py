"""Live acceptance of the AI service in strict pilot mode on the loopback interface.

Not collected by pytest: it starts and stops its own service process.

    python tests/live/pilot_acceptance.py --evidence-dir <empty directory>

It uses fictional data and a throwaway credential and event identifier created for the run.
It binds only 127.0.0.1:8010, refuses to start when that port is occupied, and stops only the
process it started. Latency figures are informational: no service level is implied, and they
describe this machine only.
"""
import argparse
import json
import os
import secrets
import socket
import statistics
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

HOST, PORT = "127.0.0.1", 8010
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append({"check": name, "pass": bool(ok), "detail": detail})
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""), flush=True)
    return bool(ok)


# ----------------------------------------------------------------- fictional data
def stamp(delta=0):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + delta))


class Fixture:
    def __init__(self):
        self.event = str(uuid.uuid4())
        self.token = secrets.token_urlsafe(24)
        self.zone = str(uuid.uuid4())

    def place(self, lat=45.0, lon=25.0):
        return {"zone_id": self.zone, "coordinates": {"latitude": lat, "longitude": lon},
                "observed_at": stamp(-5), "accuracy_m": 10.0, "source": "gps"}

    def message(self, **changes):
        base = {"id": str(uuid.uuid4()), "event_id": self.event, "sender_id": str(uuid.uuid4()),
                "channel_id": str(uuid.uuid4()), "recipient_id": None,
                "body": "Fictional report: a visitor collapsed near the main stage.",
                "priority": "normal", "created_at": stamp(-10), "expires_at": stamp(3600),
                "delivery_state": "queued"}
        return {**base, **changes}

    def staff(self, n=0, **changes):
        base = {"id": str(uuid.UUID(int=0xA000 + n)), "event_id": self.event, "display_name": f"Fictional responder {n}",
                "roles": ["medical_responder"], "qualifications": ["first_aid"], "status": "available",
                "location": self.place(45.001 + n * 1e-5, 25.001), "version": 1}
        return {**base, **changes}

    def incident(self, **changes):
        base = {"id": str(uuid.uuid4()), "event_id": self.event, "category": "medical", "priority": "urgent",
                "description": "Fictional medical report", "location": self.place(), "status": "reviewed",
                "reporter_id": str(uuid.uuid4()), "assignee_id": None, "source_message_id": None,
                "created_at": stamp(-60), "updated_at": stamp(-30), "version": 1}
        return {**base, **changes}

    def analyze(self, **changes):
        return {"message": self.message(**changes)}

    def dispatch(self, count=1, **changes):
        return {"incident": self.incident(**changes), "staff": [self.staff(n) for n in range(count)]}


def encode(payload):
    return json.dumps(payload, separators=(",", ":")).encode()


def padded(payload, size):
    body = encode(payload)
    assert len(body) <= size
    return body + b" " * (size - len(body))


# --------------------------------------------------------------------- transport
class Reply:
    def __init__(self, status=None, headers=None, body=b"", elapsed=0.0):
        self.status, self.headers, self.body, self.elapsed = status, headers or {}, body, elapsed

    def json(self):
        try:
            return json.loads(self.body)
        except ValueError:
            return None

    @property
    def code(self):
        data = self.json()
        return data.get("code") if isinstance(data, dict) else None


def exchange(pieces, *, timeout=12.0, half_close=False):
    """Send (bytes, delay_after) pieces on one connection and parse one HTTP response."""
    started = time.monotonic()
    sock = socket.create_connection((HOST, PORT), timeout=timeout)
    sock.settimeout(timeout)
    try:
        try:
            for data, delay in pieces:
                sock.sendall(data)
                if delay:
                    time.sleep(delay)
            if half_close:
                sock.shutdown(socket.SHUT_WR)
        except OSError:
            pass  # the server may already have answered and closed; read whatever it said
        buffer = b""
        while b"\r\n\r\n" not in buffer:
            part = sock.recv(65536)
            if not part:
                return Reply(elapsed=time.monotonic() - started)
            buffer += part
        head, _, rest = buffer.partition(b"\r\n\r\n")
        lines = head.decode("latin-1").split("\r\n")
        status = int(lines[0].split()[1])
        headers = {k.strip().lower(): v.strip() for k, v in (line.split(":", 1) for line in lines[1:])}
        length = int(headers.get("content-length", "0"))
        while len(rest) < length:
            part = sock.recv(65536)
            if not part:
                break
            rest += part
        return Reply(status, headers, rest[:length], time.monotonic() - started)
    except (socket.timeout, ConnectionError, OSError):
        return Reply(elapsed=time.monotonic() - started)
    finally:
        sock.close()


def head(method, path, *, token=None, extra=(), length=None, content_type="application/json"):
    lines = [f"{method} {path} HTTP/1.1", f"Host: {HOST}:{PORT}", "Connection: close"]
    if token:
        lines.append(f"Authorization: Bearer {token}")
    if content_type:
        lines.append(f"Content-Type: {content_type}")
    if length is not None:
        lines.append(f"Content-Length: {length}")
    lines.extend(extra)
    return ("\r\n".join(lines) + "\r\n\r\n").encode()


def post(path, payload=None, *, token, raw=None, **kwargs):
    body = raw if raw is not None else encode(payload)
    return exchange([(head("POST", path, token=token, length=len(body), **kwargs) + body, 0)])


def get(path, *, token=None):
    return exchange([(head("GET", path, token=token, content_type=None), 0)])


# ------------------------------------------------------------- process handling
def port_state():
    """Return what is listening on the pilot port, using the operating system's own view."""
    out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True).stdout
    rows = [line.split() for line in out.splitlines() if f":{PORT} " in line and "LISTENING" in line]
    return [(row[1], int(row[-1])) for row in rows]


def port_is_free():
    return not port_state()


class Service:
    def __init__(self, python, workdir, evidence, label, fixture, settings):
        self.fixture, self.log_path = fixture, evidence / f"service-{label}.log"
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("SENTRA_")}
        env.update({"SENTRA_AI_PILOT": "1", "SENTRA_AI_HOST": HOST, "SENTRA_AI_PORT": str(PORT),
                    "SENTRA_AI_TOKEN": fixture.token, "SENTRA_AI_EVENT_IDS": fixture.event,
                    "SENTRA_AI_MODE": "rules", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1", **settings})
        self.log = open(self.log_path, "wb")
        self.proc = subprocess.Popen([python, "-B", "-m", "sentra_ai"], cwd=workdir, env=env,
                                     stdout=self.log, stderr=subprocess.STDOUT)
        self.pid = self.proc.pid

    def wait_ready(self, seconds=20):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if self.proc.poll() is not None:
                return False
            if get("/health").status == 200:
                return True
            time.sleep(0.2)
        return False

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(10)
        self.log.close()
        for _ in range(50):
            if port_is_free():
                break
            time.sleep(0.2)
        return self.proc.returncode


def hold_slot(fixture, hold_seconds):
    """Open a request that declares a body and then sends nothing: it occupies an admission slot."""
    reply = []
    pieces = [(head("POST", "/analyze", token=fixture.token, length=500) + b'{"message":', 0)]
    thread = threading.Thread(target=lambda: reply.append(exchange(pieces, timeout=hold_seconds + 10)))
    thread.start()
    return thread, reply


# ------------------------------------------------------------------------ phases
def functional_checks(fx, limits):
    token = fx.token
    health = get("/health")
    check("health is public", health.status == 200 and health.json() == {"status": "ok", "mode": "rules", "model_version": "rules-0.3"})
    check("health content type", health.headers.get("content-type", "").startswith("application/json"))
    ok = post("/analyze", fx.analyze(), token=token)
    check("analyze authorised", ok.status == 200 and ok.json()["requires_human_review"] is True and ok.json()["source_message_id"] is not None)
    d = post("/dispatch", fx.dispatch(2), token=token)
    body = d.json() or {}
    check("dispatch authorised", d.status == 200 and body.get("requires_human_review") is True and len(body.get("candidates", [])) == 2)
    for label, reply in (("missing token", post("/analyze", fx.analyze(), token=None)),
                         ("wrong token", post("/analyze", fx.analyze(), token="x" + token)),
                         ("dispatch missing token", post("/dispatch", fx.dispatch(), token=None))):
        check(f"{label} -> 401 with challenge", reply.status == 401 and reply.code == "unauthorized" and reply.headers.get("www-authenticate") == "Bearer")
    foreign = post("/analyze", fx.analyze(event_id=str(uuid.uuid4())), token=token)
    check("foreign event -> 403", foreign.status == 403 and foreign.code == "forbidden_event")
    foreign = post("/dispatch", {"incident": fx.incident(event_id=str(uuid.uuid4())), "staff": []}, token=token)
    check("foreign event on dispatch -> 403", foreign.status == 403 and foreign.code == "forbidden_event")
    bad = post("/analyze", token=token, raw=b"{")
    check("malformed JSON -> 400", bad.status == 400 and bad.code == "invalid_request")
    bad = post("/analyze", fx.analyze(), token=token, content_type="text/plain")
    check("non-JSON content type -> 400", bad.status == 400 and bad.code == "invalid_request")
    check("unknown route needs a token", get("/nope").status == 401 and get("/nope", token=token).code == "not_found")
    check("documentation routes absent", get("/docs", token=token).status == 404 and get("/openapi.json", token=token).status == 404)
    return limits


def boundary_checks(fx, limits):
    token, size, responders = fx.token, limits["body"], limits["responders"]
    check(f"body of exactly {size} bytes accepted", post("/analyze", token=token, raw=padded(fx.analyze(), size)).status == 200)
    over = post("/analyze", token=token, raw=padded(fx.analyze(), size + 1))
    check(f"body of {size + 1} bytes -> 413", over.status == 413 and over.code == "body_too_large")
    chunked_ok = exchange([(head("POST", "/analyze", token=token, extra=["Transfer-Encoding: chunked"]) +
                            hex(size)[2:].encode() + b"\r\n" + padded(fx.analyze(), size) + b"\r\n0\r\n\r\n", 0)])
    chunked_over = exchange([(head("POST", "/analyze", token=token, extra=["Transfer-Encoding: chunked"]) +
                              hex(size + 1)[2:].encode() + b"\r\n" + padded(fx.analyze(), size + 1) + b"\r\n0\r\n\r\n", 0)])
    check("chunked body at the limit accepted", chunked_ok.status == 200, str(chunked_ok.status))
    check("chunked body over the limit -> 413", chunked_over.status == 413 and chunked_over.code == "body_too_large", str(chunked_over.status))
    check(f"{responders} responders -> 200", post("/dispatch", fx.dispatch(responders), token=token).status == 200)
    many = post("/dispatch", fx.dispatch(responders + 1), token=token)
    check(f"{responders + 1} responders -> 413", many.status == 413 and many.code == "too_many_responders")
    dup = fx.dispatch(2)
    dup["staff"][1]["id"] = dup["staff"][0]["id"]
    check("duplicate staff -> 400", post("/dispatch", dup, token=token).status == 400)
    for label, value in (("non-numeric", "abc"), ("signed", "+5"), ("negative", "-1")):
        reply = exchange([(head("POST", "/analyze", token=token, extra=[f"Content-Length: {value}"], content_type="application/json") + b"{}", 0)])
        check(f"Content-Length {label}: rejected as 400, envelope optional", reply.status == 400,
              f"status={reply.status} body_bytes={len(reply.body)} type={reply.headers.get('content-type')}")
        RESULTS[-1]["observed_body"] = reply.body[:80].decode("latin-1")
    reply = exchange([(head("POST", "/analyze", token=token, length=10) + b"{}", 0)], half_close=True, timeout=limits["deadline"] + 6)
    check("half-closed short body: no hang, no 5xx", reply.status in (None, 400, 408), f"status={reply.status} after {reply.elapsed:.1f}s")


def timeout_checks(fx, limits):
    token, deadline = fx.token, limits["deadline"]
    stalled = exchange([(head("POST", "/analyze", token=token, length=300) + b'{"message":', 0)], timeout=deadline + 10)
    check("stalled body -> 408 within the deadline", stalled.status == 408 and stalled.code == "body_timeout" and deadline - 0.3 <= stalled.elapsed <= deadline + 3,
          f"{stalled.status} after {stalled.elapsed:.2f}s (deadline {deadline}s)")
    # One byte every 0.4 s keeps arriving until just before the deadline, then stops. A per-read idle
    # timeout would only fire about one deadline later; a total deadline fires at the deadline.
    pieces = [(head("POST", "/analyze", token=token, length=300), 0)] + [(b" ", 0.4)] * int((deadline - 0.4) / 0.4)
    drip = exchange(pieces, timeout=deadline + 12)
    check("steady slow drip is bounded by the total deadline -> 408", drip.status == 408 and deadline - 0.3 <= drip.elapsed <= deadline + 1.0,
          f"{drip.status} after {drip.elapsed:.2f}s (deadline {deadline}s)")
    check("recovery after timeouts", post("/analyze", fx.analyze(), token=token).status == 200)


def saturation_checks(fx, limits):
    token, slots = fx.token, limits["slots"]
    hold = limits["deadline"]
    threads = [hold_slot(fx, hold) for _ in range(slots)]
    time.sleep(0.8)
    probe = post("/analyze", fx.analyze(), token=token)
    check("saturated: authorised POST -> immediate 503", probe.status == 503 and probe.code == "service_busy" and probe.elapsed < 1.0, f"{probe.status} in {probe.elapsed:.2f}s")
    check("saturated: dispatch -> 503", post("/dispatch", fx.dispatch(), token=token).status == 503)
    check("saturated: health still answers", get("/health").status == 200)
    check("saturated: unauthenticated POST -> 401 not 503", post("/analyze", fx.analyze(), token=None).status == 401)
    for thread, _ in threads:
        thread.join()
    check("held requests ended as 408", all(r and r[0].status == 408 for _, r in threads), str([r[0].status if r else None for _, r in threads]))
    check("recovery after saturation", post("/analyze", fx.analyze(), token=token).status == 200)


def burst_and_latency(fx, limits):
    token = fx.token
    statuses, lock = [], threading.Lock()

    def one():
        reply = post("/dispatch", fx.dispatch(limits["responders"]), token=token)
        with lock:
            statuses.append(reply.status)

    threads = [threading.Thread(target=one) for _ in range(40)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    counts = {str(s): statuses.count(s) for s in sorted(set(statuses), key=str)}
    check("burst of 40 concurrent dispatches yields only 200 and 503",
          len(statuses) == 40 and set(statuses) <= {200, 503}, str(counts))
    check("service healthy after the burst", post("/analyze", fx.analyze(), token=token).status == 200)
    figures = {}
    for label, builder, path in (("analyze", lambda: fx.analyze(), "/analyze"), ("dispatch 1", lambda: fx.dispatch(1), "/dispatch"),
                                 (f"dispatch {limits['responders']}", lambda: fx.dispatch(limits["responders"]), "/dispatch")):
        times = []
        for _ in range(30):
            reply = post(path, builder(), token=token)
            if reply.status == 200:
                times.append(reply.elapsed * 1000)
        times.sort()
        figures[label] = {"n": len(times), "median_ms": round(statistics.median(times), 1), "p95_ms": round(times[int(len(times) * .95) - 1], 1), "max_ms": round(times[-1], 1)}
    RESULTS.append({"check": "latency (informational only; this machine, not a service level)", "pass": True, "detail": figures})
    print("INFO latency", json.dumps(figures), flush=True)


def bind_checks():
    states = port_state()
    check("listens on 127.0.0.1 only", states and all(addr.startswith("127.0.0.1:") for addr, _ in states), str(states))
    others = {socket.gethostbyname(socket.gethostname())} - {HOST}
    for address in others:
        try:
            socket.create_connection((address, PORT), timeout=2).close()
            reached = True
        except OSError:
            reached = False
        check(f"not reachable through this machine's other address {address}", not reached)


def refusal_checks(python, workdir, evidence):
    fx = Fixture()
    base = {"SENTRA_AI_PILOT": "1", "SENTRA_AI_HOST": HOST, "SENTRA_AI_PORT": str(PORT), "SENTRA_AI_TOKEN": fx.token,
            "SENTRA_AI_EVENT_IDS": fx.event, "SENTRA_AI_MODE": "rules"}
    cases = {"no explicit host": {"SENTRA_AI_HOST": ""}, "no explicit port": {"SENTRA_AI_PORT": ""}, "non-loopback host": {"SENTRA_AI_HOST": "0.0.0.0"},
             "other port": {"SENTRA_AI_PORT": "8011"}, "no allowlist": {"SENTRA_AI_EVENT_IDS": ""}, "empty allowlist entries": {"SENTRA_AI_EVENT_IDS": " , "},
             "invalid allowlist": {"SENTRA_AI_EVENT_IDS": "not-a-uuid"}, "no token": {"SENTRA_AI_TOKEN": ""}, "token with a space": {"SENTRA_AI_TOKEN": "a b"},
             "auto mode": {"SENTRA_AI_MODE": "auto"}, "invalid mode": {"SENTRA_AI_MODE": "ml"}, "limit out of range": {"SENTRA_AI_MAX_IN_FLIGHT": "99"},
             "pilot flag invalid": {"SENTRA_AI_PILOT": "2"}}
    for label, change in cases.items():
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("SENTRA_")}
        env.update(base)
        env.update(change)
        # Exercise the real entry point without opening a socket even if validation regresses.
        refuse = """from unittest.mock import patch
from sentra_ai.__main__ import main
with patch("uvicorn.run") as bind:
    main()
    if bind.called:
        print("unexpected bind request")
"""
        out = subprocess.run([python, "-B", "-c", refuse], cwd=workdir, env=env,
                             capture_output=True, text=True, timeout=30)
        text = out.stdout + out.stderr
        leaked = [name for name, value in (("token", fx.token), ("event", fx.event)) if value and value in text]
        check(f"refuses to start: {label}", out.returncode != 0 and not leaked and port_is_free(), f"exit={out.returncode} leaked={leaked}")


def log_hygiene(evidence, fixtures):
    for path in sorted(evidence.glob("service-*.log")):
        text = path.read_text(encoding="utf-8", errors="replace")
        leaked = [name for name, value in fixtures.items() if value in text]
        check(f"service log {path.name} holds no token, event id or message text", not leaked and "Fictional report" not in text, f"{len(text.splitlines())} lines; leaked={leaked}")


def run_phase(label, python, workdir, evidence, settings, limits, steps):
    fx = Fixture()
    service = Service(python, workdir, evidence, label, fx, settings)
    try:
        started = service.wait_ready()
        check(f"[{label}] service starts in strict pilot mode and answers health", started, f"pid={service.pid}")
        if started:
            bind_checks()
            for step in steps:
                step(fx, limits)
    finally:
        code = service.stop()
        check(f"[{label}] service stopped and port {PORT} released", port_is_free(), f"exit={code}")
    return {"token": fx.token, "event": fx.event}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--workdir", default=str(Path(__file__).resolve().parents[2]))
    parser.add_argument("--evidence-dir", required=True)
    args = parser.parse_args()
    evidence = Path(args.evidence_dir)
    evidence.mkdir(parents=True, exist_ok=True)
    if not port_is_free():
        print(f"Port {PORT} is occupied by another process {port_state()}; nothing was started.")
        return 2
    secrets_seen = {}
    # A-51: refusals first; none of them may bind the port.
    refusal_checks(args.python, args.workdir, evidence)
    reduced = {"SENTRA_AI_MAX_BODY_BYTES": "4096", "SENTRA_AI_MAX_RESPONDERS": "3", "SENTRA_AI_MAX_IN_FLIGHT": "2", "SENTRA_AI_BODY_TIMEOUT_S": "3"}
    got = run_phase("reduced-limits", args.python, args.workdir, evidence, reduced,
                    {"body": 4096, "responders": 3, "slots": 2, "deadline": 3},
                    [functional_checks, boundary_checks, timeout_checks, saturation_checks])
    secrets_seen["reduced token"], secrets_seen["reduced event"] = got["token"], got["event"]
    got = run_phase("documented-defaults", args.python, args.workdir, evidence, {},
                    {"body": 131072, "responders": 128, "slots": 4, "deadline": 5},
                    [functional_checks, boundary_checks, timeout_checks, saturation_checks, burst_and_latency])
    secrets_seen["default token"], secrets_seen["default event"] = got["token"], got["event"]
    log_hygiene(evidence, secrets_seen)
    check(f"port {PORT} is free at the end", port_is_free())
    failed = [r for r in RESULTS if not r["pass"]]
    (evidence / "live-results.json").write_text(json.dumps({"checks": RESULTS, "failed": len(failed), "total": len(RESULTS)}, indent=2), encoding="utf-8")
    print(f"\n{len(RESULTS)} checks, {len(failed)} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
