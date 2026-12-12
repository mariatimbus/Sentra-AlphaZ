# Local simulation: hub + fake Raspberry Pi gateway + web preview

Runs the whole flow on one laptop without Supabase, a phone or a Raspberry Pi. **Test only:** the secrets here are public and the data is synthetic.

```
fake Pi (sim.py pi) --signed envelopes--> hub :5080 (Demo mode) <--REST + SignalR--> web console :5173
                                               ^
                              sim.py monitor --┘ (terminal view)
```

Needs .NET 10 SDK, Python 3 (standard library only), Node 22+.

## 1. Hub

Already installed as a service with `backend/deploy/install.sh`? Skip this step: the hub runs on :5080, the console on :5173, and `sim.py pi` uses the installed gateway key. Otherwise:

```bash
backend/sim/run_hub.sh
```

Demo event and staff, a local HS256 secret instead of Supabase, gateway key `pi1` generated into `backend/sim/gateway.key` (git-ignored), database `backend/sim/sentra-sim.db` (git-ignored; delete it to start fresh).

## 2. Fake Raspberry Pi gateway

```bash
python3 backend/sim/sim.py pi                 # --speed 3 for more traffic, 0.3 for less
python3 backend/sim/sim.py pi --hub http://<hub-ip>:5080   # from another machine: copy sim.py + gateway.key
```

Both directions, like the real Pi will:

- **Up (BLE IN):** batches of signed envelopes (location, status, channel messages, incident reports, SOS), sometimes the same envelope twice to show `duplicate` handling, as when a BLE message arrives by two paths. Unsent envelopes are kept and retried when the hub is down.
- **Down (BLE OUT):** long-polls `/api/gateway/outbox`, checks the hub's signature (needs the `cryptography` package, otherwise it says so), and "broadcasts" to fake phones. Its cursor is kept in `pi-cursor.txt`.
- **Fake phones answer:** a direct message gets an `ack` from the recipient's phone (console shows `delivered`); an assignment is accepted (85 %) or declined by the responder with `incident_ack`.

Try it: in the web console, send a direct message to someone, or assign an incident, and watch it go down and come back.

## 3. Watch it

Terminal: `python3 backend/sim/sim.py monitor`

Web console without login:

```bash
cd apps/web
printf 'VITE_API_URL=http://localhost:5080\nVITE_DEV_TOKEN=%s\n' "$(python3 ../../backend/sim/sim.py token)" > .env.local
npm install && npm run dev     # http://localhost:5173, signed in as "Local preview admin"
```

`VITE_DEV_TOKEN` only works with `npm run dev`; production builds ignore it. The token expires after 24 h: run the line again. Wristbands need Supabase and stay disabled.

## Limits

- The admin token is accepted only because `run_hub.sh` sets `Supabase:JwtSecret`. A hub configured with `Supabase:Url` rejects it.
- Gateway key, JWT secret and data are for local testing; never reuse them for an event.
