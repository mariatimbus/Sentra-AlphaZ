# SENTRA — Resilient Intelligence

Offline-first emergency coordination for event staff. Repository inițializat pentru colaborare; aplicațiile, transportul BLE și serviciile nu sunt încă implementate.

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
