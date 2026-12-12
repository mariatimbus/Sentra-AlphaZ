# Gateway BLE · Raspberry Pi

Leagă telefoanele de hub prin Bluetooth Low Energy, în ambele sensuri:

```
telefon (app SENTRA) ◀──BLE──▶ gateway (acest script) ◀──HTTP/LAN──▶ hub :5080
```

- **Sus:** mesaje, rapoarte, SOS și accept/refuz pe incidente. Envelope-urile sunt semnate de telefon și trimise neschimbate la hub.
- **Jos:** asignări de incident, schimbări de incident și mesaje, semnate de hub. Gateway-ul le ia prin long-poll și le difuzează prin BLE. Telefonul verifică semnătura hub-ului, deci gateway-ul nu le poate falsifica.

Protocolul BLE e descris în [ble-gateway.md](../../shared/protocols/ble-gateway.md). Envelope-urile vin deja semnate de telefon, iar gateway-ul nu le modifică. Dacă hub-ul nu răspunde, le păstrează în `queue.jsonl` și le retrimite la fiecare 10 s.

Merge pe Raspberry Pi, cu BlueZ, sau pe un laptop cu Bluetooth, ca înlocuitor al Pi-ului la teste.

## Raspberry Pi (Raspberry Pi OS Bookworm)

```bash
sudo apt install -y python3-venv bluez
cd apps/gateway-pi
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python ble_gateway.py --hub http://<ip-laptop-hub>:5080 --key-file gateway.key
```

`gateway.key` e cheia din hub (`Gateway:Keys:pi1`). Fără `--key-file` merge doar drumul în sus. Pi-ul și laptopul cu hub-ul trebuie să fie în aceeași rețea. Dacă apare o eroare de permisiuni D-Bus, rulează o dată `sudo usermod -aG bluetooth $USER`, apoi deloghează-te și loghează-te din nou.

## Laptop Windows în loc de Pi

```bash
python -m venv D:\Dev\sentra-gw-venv
D:\Dev\sentra-gw-venv\Scripts\pip install -r requirements.txt
D:\Dev\sentra-gw-venv\Scripts\python ble_gateway.py --hub http://localhost:5080
```

## Ce vezi când merge

```
14:02:11 advertising 'SENTRA-GW' (service 39530001-…), forwarding to http://192.168.1.20:5080
14:02:40 accepted  message 7f3c…
14:03:05 queued    message 91aa… hub_unreachable
14:03:15 delivered 1 queued envelope(s) to the hub
```

## Teste (fără Bluetooth)

```bash
python3 -m unittest test_frames.py test_downlink.py
```
