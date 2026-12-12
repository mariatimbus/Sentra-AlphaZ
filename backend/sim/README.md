# Local simulation: hub + fake Raspberry Pi gateway + web preview

Runs the whole flow on one laptop without Supabase, a phone or a Raspberry Pi. **Test only:** the secrets here are public and the data is synthetic.

```
fake Pi (sim.py pi) --signed envelopes--> hub :5080 (Demo mode) <--REST + SignalR--> web console :5173
                                               ^
                              sim.py monitor --┘ (terminal view)
```

Needs .NET 10 SDK, Python 3 (standard library only), Node 22+.

## 1. Hub

```bash
backend/sim/run_hub.sh
```

Demo event and staff, a local HS256 secret instead of Supabase, gateway key `pi1` generated into `backend/sim/gateway.key` (git-ignored), database `backend/sim/sentra-sim.db` (git-ignored; delete it to start fresh).

## 2. Fake Raspberry Pi gateway

```bash
python3 backend/sim/sim.py pi                 # --speed 3 for more traffic, 0.3 for less
python3 backend/sim/sim.py pi --hub http://<hub-ip>:5080   # from another machine: copy sim.py + gateway.key
```

Sends batches of signed envelopes (location, status, channel messages, incident reports, SOS), and sometimes the same envelope twice to show `duplicate` handling, as when a BLE message arrives by two paths.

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
