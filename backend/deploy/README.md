# Running the hub always-on

`install.sh` turns a Linux laptop into the event hub with systemd **user** services. It needs no root. Run it again after pulling new code: it republishes and restarts, and keeps your config and data.

```bash
backend/deploy/install.sh            # install or update
backend/deploy/install.sh --remove   # remove the services (config, data, backups stay)
```

| Service | What it does |
|---|---|
| `sentra-hub` | API + SignalR + gateway on `:5080`. Restarts 3 s after any crash, starts at boot (`loginctl enable-linger`). |
| `sentra-web` | Web console on `:5173` for every device on the LAN (preview mode, see below). |
| `sentra-health.timer` | Every minute: if `/health` fails twice in 10 s, restart the hub (covers a hang, which is not a crash). |
| `sentra-backup.timer` | Every 10 min: consistent SQLite backup to `~/.local/share/sentra/backups/`, newest 144 kept (24 h), plus a copy of the hub signing key. |

## Where things are

| | |
|---|---|
| Config | `~/.config/sentra/hub.env` (environment variables, see `backend/README.md`). Edit, then `systemctl --user restart sentra-hub`. |
| Gateway key | `~/.config/sentra/gateway.key`, key id `pi1`. Copy it to the Pi. |
| Database | `~/.local/share/sentra/data/sentra.db` |
| Hub signing key | `~/.local/share/sentra/data/hub-signing-key.pem`. Phones trust it: keep the backup. |
| Published hub | `~/.local/share/sentra/hub/` (previous one in `hub.old/`) |

```bash
systemctl --user status 'sentra-*'       # everything at a glance
journalctl --user -u sentra-hub -f       # hub log
python3 backend/sim/sim.py monitor       # live view
python3 backend/sim/sim.py pi            # fake Raspberry Pi against the installed hub
```

Restore a backup: `systemctl --user stop sentra-hub`, copy the backup over `sentra.db` (delete `sentra.db-wal` and `-shm`), start it again.

## Simulation vs real event

The first install writes a **simulation** config: demo event, local test login, the web console opens without login as admin. Anyone on the same network gets that admin console, which is fine for a demo and wrong for an event.

For a real event, in `hub.env`:
1. Replace `Supabase__JwtSecret=…` with `Supabase__Url=https://<project>.supabase.co`.
2. Set `Sentra__Demo=false` and `ASPNETCORE_ENVIRONMENT=Production`.
3. Stop the preview console (`systemctl --user disable --now sentra-web`). Serve a production build with real login instead (`npm run build` in `apps/web`, Supabase keys in `.env`).

## Network checklist for the event

- A router of your own. Give the hub laptop a DHCP reservation and connect it by cable.
- Open ports 5080 (gateways, consoles) and 5173 (console) to the LAN only, for example with `sudo ufw allow from 192.168.100.0/24 to any port 5080,5173 proto tcp`.
- The laptop must not sleep. On GNOME: Settings → Power → Automatic Suspend off. Closing the lid: `HandleLidSwitch=ignore` in `/etc/systemd/logind.conf`.
- The laptop battery is the UPS for the hub. Give the router and the Pi a power bank.
- Web NFC (wristbands) needs HTTPS on phones. Plain `http://<ip>` works for everything else.
