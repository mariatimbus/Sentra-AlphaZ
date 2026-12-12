# SENTRA — Resilient Intelligence

Offline-first emergency coordination for event staff. Telefoanele vorbesc cu hub-ul prin Bluetooth, printr-un Raspberry Pi, fără internet (vezi mai jos).

## Structură și responsabilități

| Director | Responsabil | Stack propus | Branch |
|---|---|---|---|
| `apps/mobile/` | R · M1 | Kotlin, Compose, BLE, Room | `feature/mobile-mesh` |
| `apps/web/` | A · M4 | React, TypeScript, Vite | `feature/command-center` |
| `backend/` | M · M2 | ASP.NET Core, EF Core, SQLite, SignalR | `feature/backend-systems` |
| `ai-engine/` | S · M3 | Python, FastAPI, scikit-learn | `feature/ai-engine` |
| `shared/` | Echipa | JSON Schema, OpenAPI, protocoale, mock-uri | PR comun |
| `docs/` | Echipa | Specificație și taskuri originale | PR comun |

Se clonează direct acest repository; nu este necesar un director suplimentar `SENTRA/`. Structura cerută are prioritate față de căile `mobile/` și `frontend/` din documentele sursă.

## Telefon ↔ Raspberry Pi ↔ hub (Bluetooth, fără internet)

```
telefon (app) ──BLE──> Raspberry Pi (apps/gateway-pi) ──Wi-Fi/LAN──> hub (laptop :5080) ──> consolă web
telefon (app) <──BLE── Raspberry Pi <── hub (long-poll /api/gateway/outbox) <── consolă / alte telefoane
```

- **Trimitere:** telefonul semnează mesajul (HMAC, cheia `pi1`) și îl dă Pi-ului prin BLE; Pi-ul îl duce la hub. Dacă hub-ul nu răspunde, Pi-ul îl păstrează și îl retrimite.
- **Primire:** Pi-ul ia de la hub mesajele noi și le împinge pe loc telefoanelor conectate.
- **O singură conexiune BLE**, ținută deschisă pentru ambele direcții, de un serviciu în prim-plan (notificarea „SENTRA activ”), ca să meargă și cu ecranul stins, fără cablu și cu Power saving.
- **Măsurat pe un Galaxy S21+ și un Pi 3:** trimitere telefon → hub 0,3–1,6 s; primire hub → telefon 0,2–0,8 s.
- **Fără criptare BLE / pairing:** autenticitatea vine din semnătura HMAC a fiecărui mesaj. Telefonul nu verifică încă semnătura hub-ului la primire.

Pornire: hub-ul cu `bash backend/deploy/install.sh` (pe laptop), gateway-ul după [apps/gateway-pi/README.md](apps/gateway-pi/README.md) cu `--key`, aplicația după [apps/mobile/README.md](apps/mobile/README.md). Protocol: [shared/protocols/ble-gateway.md](shared/protocols/ble-gateway.md).

Pe Pi 3 au fost necesare (în `/etc/bluetooth/main.conf` și pentru `bluetoothd`): `ControllerMode = le`, `DiscoverableTimeout = 0` și pornirea fără pluginurile `midi,a2dp,avrcp,sap,network,input,hog,battery,deviceinfo`; altfel Pi-ul închidea conexiunile. Dacă telefonul primește mereu eroarea 133 la conectare: pe Pi, `bluetoothctl remove` pentru toate dispozitivele, apoi restart la `bluetooth` și `sentra-gateway`.

## Pornirea colaborării

```bash
git clone https://github.com/mariatimbus/selly.git
cd selly
git switch develop
git switch feature/backend-systems # înlocuiește cu branch-ul propriu
```

PR-urile de lucru țintesc `develop`; `main` păstrează baza stabilă. Vezi [ghidul de colaborare](CONTRIBUTING.md) și [lucru individual vs. integrare](docs/collaboration.md).

## Contracte și verificare

`shared/contracts/`: șase scheme JSON Schema 2020-12. `shared/api/`: contracte OpenAPI 3.1, propuneri v0.1. `shared/protocols/`: mesh și SignalR. `shared/mocks/`: date exclusiv sintetice, nu rezultate ale unui sistem executat. Contractele pot fi revizuite împreună înainte de integrare.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r scripts/requirements.txt
.venv/bin/python scripts/validate_contracts.py
```

CI verifică schemele, mock-urile și OpenAPI. Nu verifică încă build-uri de aplicații. Nu există momentan comenzi de pornire pentru servicii.

## Documentație

- [Specificația originală](docs/SENTRA_Platform_Specification.md)
- [M1 · Mobile](docs/tasks/SENTRA_M1_Mobile_Mesh_Tasks.md)
- [M2 · Backend](docs/tasks/SENTRA_M2_Backend_Systems_Tasks.md)
- [M3 · AI/ML](docs/tasks/SENTRA_M3_AI_ML_Tasks.md)
- [M4 · Web](docs/tasks/SENTRA_M4_Frontend_Product_Tasks.md)
- [Decizii și aspecte de stabilit](docs/integration-decisions.md)

Documentele originale descriu backlogul propus, nu funcționalități finalizate. SENTRA este un prototip; deciziile operaționale rămân la personalul autorizat.
