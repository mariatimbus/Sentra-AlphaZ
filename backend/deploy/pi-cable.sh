#!/usr/bin/env bash
# Leagă Raspberry Pi-ul de hub prin cablu Ethernet direct (laptop <-> Pi).
#
# Laptopul devine 10.42.0.1 pe portul Ethernet și dă IP Pi-ului prin DHCP
# (modul "shared" din NetworkManager; Pi-ul primește și internet prin laptop).
# Pe Pi nu configurezi nimic: hub-ul e mereu la http://10.42.0.1:5080.
#
#   backend/deploy/pi-cable.sh          # creează/pornește legătura și arată Pi-ul
#   backend/deploy/pi-cable.sh status   # doar arată starea
#   backend/deploy/pi-cable.sh off      # oprește legătura
set -euo pipefail

CON=sentra-pi
HUB_IP=10.42.0.1

iface=$(for d in /sys/class/net/*; do
  n=${d##*/}; [ -e "$d/device" ] && [ ! -e "$d/wireless" ] && echo "$n"
done | head -n1)

if [ -z "$iface" ]; then
  echo "Nu găsesc nicio placă Ethernet. Rulează:"
  echo "  sudo sh -c 'echo 1 > /sys/bus/pci/rescan'"
  echo "Dacă tot nu apare: oprește complet laptopul (shutdown, nu restart), scoate încărcătorul 30 s, pornește-l."
  exit 1
fi

show() {
  echo "Placă: $iface  link: $(cat /sys/class/net/$iface/carrier 2>/dev/null | sed 's/1/conectat/;s/0/fără cablu/')"
  ip -br addr show "$iface"
  echo "Pi-uri văzute pe cablu:"
  ip neigh show dev "$iface" | grep -v FAILED || true
  cat /var/lib/NetworkManager/dnsmasq-"$iface".leases 2>/dev/null || true
  echo "Pe Pi rulează:  bash cable-check.sh    (hub: http://$HUB_IP:5080)"
}

case "${1:-up}" in
  status) show; exit 0 ;;
  off) sudo nmcli con down "$CON" || true; exit 0 ;;
esac

if ! nmcli -t -f NAME con show | grep -qx "$CON"; then
  sudo nmcli con add type ethernet ifname "$iface" con-name "$CON" \
    ipv4.method shared ipv4.addresses "$HUB_IP/24" ipv6.method disabled \
    connection.autoconnect yes connection.autoconnect-priority 100
fi
# profilul vechi de pe același port ar concura cu cel nou
nmcli -t -f NAME con show | grep -qx netplan-"$iface" && sudo nmcli con mod netplan-"$iface" connection.autoconnect no || true
sudo nmcli con up "$CON"

# ufw e inactiv acum; dacă îl pornești, lasă Pi-ul să ajungă la hub
if command -v ufw >/dev/null && sudo ufw status | grep -q "Status: active"; then
  sudo ufw allow in on "$iface" to any port 5080 proto tcp
  sudo ufw allow in on "$iface" to any port 67 proto udp
  sudo ufw allow in on "$iface" to any port 53
fi

curl -fsS -m 3 "http://$HUB_IP:5080/health" >/dev/null && echo "Hub răspunde pe http://$HUB_IP:5080" \
  || echo "ATENȚIE: hub-ul nu răspunde pe $HUB_IP:5080 (systemctl --user status sentra-hub)"
sleep 5
show
