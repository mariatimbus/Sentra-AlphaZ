#!/usr/bin/env bash
# Rulează pe Raspberry Pi: verifică legătura prin cablu cu hub-ul și pornește gateway-ul.
#
#   bash cable-check.sh          # verifică și arată comanda de pornire
#   bash cable-check.sh run      # verifică și pornește gateway-ul
#
# Laptopul (după backend/deploy/pi-cable.sh) e la 10.42.0.1 și dă IP Pi-ului prin DHCP.
set -uo pipefail

HUB=${HUB:-http://10.42.0.1:5080}
NAME=${NAME:-$(hostname)}
HOST=${HUB#http://}; HOST=${HOST%%:*}
cd "$(dirname "$0")"

eth=$(ip -br link | awk '$1 ~ /^(eth|en)/ {print $1; exit}')
echo "1) Placă Ethernet: ${eth:-LIPSĂ}  $(ip -br -4 addr show ${eth:-lo} 2>/dev/null | awk '{print $3}')"
if [ -n "$eth" ] && ! ip -4 addr show "$eth" | grep -q "inet 10.42.0."; then
  echo "   Nu am IP de la laptop. Încerc DHCP din nou..."
  sudo nmcli dev reapply "$eth" 2>/dev/null || sudo nmcli dev connect "$eth" 2>/dev/null || sudo dhclient "$eth" 2>/dev/null
  sleep 5; ip -br -4 addr show "$eth"
fi

echo -n "2) Ping laptop $HOST: "
ping -c1 -W2 "$HOST" >/dev/null && echo OK || { echo "NU (cablu? ai rulat pi-cable.sh pe laptop?)"; exit 1; }

echo -n "3) Hub $HUB/health: "
curl -fsS -m 3 "$HUB/health" && echo || { echo "NU răspunde (pe laptop: systemctl --user status sentra-hub)"; exit 1; }

echo "Totul e OK. Gateway: .venv/bin/python ble_gateway.py --hub $HUB --name $NAME"
if [ "${1:-}" = run ]; then
  [ -x .venv/bin/python ] || { python3 -m venv .venv && .venv/bin/pip install -r requirements.txt; }
  exec .venv/bin/python ble_gateway.py --hub "$HUB" --name "$NAME"
fi
