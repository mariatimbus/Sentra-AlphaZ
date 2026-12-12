#!/usr/bin/env bash
# Install the SENTRA hub on this machine as always-on systemd *user* services (no root needed):
#   sentra-hub        backend API + SignalR on :5080, restarts on crash, starts at boot
#   sentra-web        web console on :5173 for every device on the LAN (simulation/preview mode)
#   sentra-health     every minute: if /health fails twice, restart the hub
#   sentra-backup     every 10 minutes: consistent SQLite backup, keeps the last 144 (24 h)
#
# Re-run after pulling new code: it republishes the hub and restarts the services. Config and data are kept.
#   backend/deploy/install.sh            install or update
#   backend/deploy/install.sh --remove   stop and remove the services (keeps config, data and backups)
set -euo pipefail

REPO="$(cd "$(dirname "$0")/../.." && pwd)"
APP="${XDG_DATA_HOME:-$HOME/.local/share}/sentra"
CONF="${XDG_CONFIG_HOME:-$HOME/.config}/sentra"
UNITS="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
SERVICES=(sentra-hub.service sentra-web.service sentra-health.timer sentra-backup.timer)

if [[ "${1:-}" == "--remove" ]]; then
  systemctl --user disable --now "${SERVICES[@]}" 2>/dev/null || true
  rm -f "$UNITS"/sentra-*.service "$UNITS"/sentra-*.timer
  systemctl --user daemon-reload
  echo "Removed the services. Config: $CONF  Data and backups: $APP"
  exit 0
fi

DOTNET="$(command -v dotnet)" || { echo "dotnet not found (sudo apt install dotnet-sdk-10.0)"; exit 1; }
NODE="$(command -v node)" || { echo "node not found"; exit 1; }
PYTHON="$(command -v python3)"
mkdir -p "$APP/hub" "$APP/data" "$APP/backups" "$CONF" "$UNITS"

echo "==> Publishing the hub to $APP/hub"
"$DOTNET" publish "$REPO/backend/src/Sentra.Api" -c Release -o "$APP/hub.new" --nologo -v quiet
rm -rf "$APP/hub.old"; [[ -d "$APP/hub" ]] && mv "$APP/hub" "$APP/hub.old"; mv "$APP/hub.new" "$APP/hub"
# optional JSON overrides that environment variables cannot express (e.g. log levels with dots in the category)
[[ -f "$CONF/appsettings.Local.json" ]] && cp "$CONF/appsettings.Local.json" "$APP/hub/"

# ---- hub configuration: written once, then yours to edit
if [[ ! -f "$CONF/gateway.key" ]]; then openssl rand -base64 32 > "$CONF/gateway.key"; chmod 600 "$CONF/gateway.key"; fi
# signs the tokens of backend/sim (monitor, fake Pi): random per machine, never the public default
if [[ ! -f "$CONF/simulation.secret" ]]; then openssl rand -hex 32 > "$CONF/simulation.secret"; chmod 600 "$CONF/simulation.secret"; fi
if [[ ! -f "$CONF/hub.env" ]]; then
  cat > "$CONF/hub.env" <<EOF
# SENTRA hub configuration. Edit, then: systemctl --user restart sentra-hub
# SIMULATION MODE: demo event, local test login. With a Supabase project replace the JwtSecret line with
#   Supabase__Url=https://<project>.supabase.co
# (logins then come from Supabase; in Demo the sim tools keep working through Sentra__SimulationTokenSecret).
# For a real event also set Sentra__Demo=false and ASPNETCORE_ENVIRONMENT=Production.
ASPNETCORE_ENVIRONMENT=Demo
Sentra__Demo=true
Supabase__JwtSecret=$(cat "$CONF/simulation.secret")
Sentra__SimulationTokenSecret=$(cat "$CONF/simulation.secret")
Urls=http://0.0.0.0:5080
ConnectionStrings__Sentra=Data Source=$APP/data/sentra.db
Gateway__HubSigningKeyFile=$APP/data/hub-signing-key.pem
Gateway__Keys__pi1=$(cat "$CONF/gateway.key")
Gateway__KeyEvents__pi1=00000000-0000-0000-0000-000000000001
Cors__AllowPrivateNetwork=true
EOF
  chmod 600 "$CONF/hub.env"
fi

# ---- web console (preview mode: no login, admin token, API on the same host)
WEB="$REPO/apps/web"
echo "==> Installing web console dependencies"
(cd "$WEB" && PATH="$(dirname "$NODE"):$PATH" npm install --no-audit --no-fund --silent)
if grep -q '^Supabase__Url=' "$CONF/hub.env"; then
  # real logins: the console needs apps/web/.env with VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY
  [[ -f "$WEB/.env" ]] || echo "warning: $WEB/.env is missing (VITE_SUPABASE_URL, VITE_SUPABASE_ANON_KEY): the console will ask for setup"
  echo "VITE_API_URL=auto" > "$WEB/.env.local"
else
  printf 'VITE_API_URL=auto\nVITE_DEV_TOKEN=%s\n' "$("$PYTHON" "$REPO/backend/sim/sim.py" token)" > "$WEB/.env.local"
fi

# ---- units
cat > "$UNITS/sentra-hub.service" <<EOF
[Unit]
Description=SENTRA Edge Hub (API + SignalR, :5080)
After=network-online.target
Wants=network-online.target
StartLimitIntervalSec=0

[Service]
EnvironmentFile=$CONF/hub.env
WorkingDirectory=$APP/hub
ExecStart=$DOTNET $APP/hub/Sentra.Api.dll
Restart=always
RestartSec=3
TimeoutStopSec=15

[Install]
WantedBy=default.target
EOF

cat > "$UNITS/sentra-web.service" <<EOF
[Unit]
Description=SENTRA web console (LAN preview, :5173)
After=sentra-hub.service
StartLimitIntervalSec=0

[Service]
WorkingDirectory=$WEB
Environment=PATH=$(dirname "$NODE"):/usr/bin:/bin
ExecStart=$NODE $WEB/node_modules/vite/bin/vite.js --host 0.0.0.0 --port 5173 --strictPort
Restart=always
RestartSec=3

[Install]
WantedBy=default.target
EOF

cat > "$UNITS/sentra-health.service" <<EOF
[Unit]
Description=SENTRA hub health check

[Service]
Type=oneshot
ExecStart=/bin/sh -c 'curl -fsS -m 5 http://127.0.0.1:5080/health >/dev/null || { sleep 10; curl -fsS -m 5 http://127.0.0.1:5080/health >/dev/null; } || { echo "hub unhealthy, restarting"; systemctl --user restart sentra-hub.service; }'
EOF
cat > "$UNITS/sentra-health.timer" <<EOF
[Unit]
Description=SENTRA hub health check every minute

[Timer]
OnBootSec=2min
OnUnitActiveSec=1min

[Install]
WantedBy=timers.target
EOF

cat > "$UNITS/sentra-backup.service" <<EOF
[Unit]
Description=SENTRA database backup

[Service]
Type=oneshot
ExecStart=$PYTHON -I $REPO/backend/deploy/backup.py $APP/data/sentra.db $APP/backups 144
EOF
cat > "$UNITS/sentra-backup.timer" <<EOF
[Unit]
Description=SENTRA database backup every 10 minutes

[Timer]
OnBootSec=5min
OnUnitActiveSec=10min
Persistent=true

[Install]
WantedBy=timers.target
EOF

systemctl --user daemon-reload
systemctl --user enable "${SERVICES[@]}" >/dev/null
systemctl --user restart sentra-hub.service sentra-web.service
systemctl --user start sentra-health.timer sentra-backup.timer
# start at boot without anyone logging in
loginctl enable-linger "$USER" 2>/dev/null || echo "note: 'loginctl enable-linger $USER' failed; services start at login instead of at boot"

echo "==> Waiting for the hub"
for _ in $(seq 1 60); do curl -fsS -m 2 http://127.0.0.1:5080/health >/dev/null 2>&1 && break; sleep 1; done
curl -fsS -m 2 http://127.0.0.1:5080/health && echo
IPS="$(ip -4 -o addr show scope global 2>/dev/null | grep -vE ' (docker|br-|veth|virbr)' | awk '{print $4}' | cut -d/ -f1 | grep -E '^(10|172|192\.168)\.' || true)"
echo
echo "SENTRA hub is installed and running."
for ip in $IPS; do echo "  console: http://$ip:5173     gateway (Pi): http://$ip:5080"; done
echo "  gateway key id: pi1, key: $CONF/gateway.key"
echo "  status:  systemctl --user status 'sentra-*'     logs: journalctl --user -u sentra-hub -f"
