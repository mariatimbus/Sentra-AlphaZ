# SENTRA — Membrul 2: Backend & Systems Engineer

> Task list individuală · v1.0 · Hackathon

**Stack:** C#, ASP.NET Core, EF Core, SQLite, SignalR; PostgreSQL opțional  
**Director:** `backend/`  
**Branch:** `feature/backend-systems`  
**Livrabil principal:** Un incident parcurge fluxul raportare → repartizare → confirmare → rezolvare sau escaladare, cu audit local.

Document complementar: `SENTRA_Platform_Specification.md`. Planul presupune 48 de ore, Android-first și un Edge Hub local. P0 este backlogul de bază propus, nu o garanție de finalizare; P1 și P2 sunt condiționate de stabilitatea fluxului critic.

## 1. Taskuri individuale

### P0 — MVP

- [ ] **M2-01 — Inițializare ASP.NET Core API** (`P0`)
  - **Criteriu de acceptare:** Health endpoint răspunde pe rețeaua locală.
- [ ] **M2-02 — Configurare SQLite Edge Hub** (`P0`)
  - **Criteriu de acceptare:** Migrațiile rulează; datele persistă fără cloud.
- [ ] **M2-03 — Entități, DTO-uri și model de date** (`P0`)
  - **Criteriu de acceptare:** Contractele și validările sunt documentate și testate.
- [ ] **M2-04 — Event Management** (`P0`)
  - **Criteriu de acceptare:** Un eveniment de demo cu zone și configurații poate fi inițializat.
- [ ] **M2-05 — Autentificare și autorizare** (`P0`)
  - **Criteriu de acceptare:** Conturile locale au roluri; accesul neautorizat este respins.
- [ ] **M2-06 — Staff Management** (`P0`)
  - **Criteriu de acceptare:** Personalul are rol, calificări, disponibilitate și poziție cu timestamp.
- [ ] **M2-07 — Departamente și canale** (`P0`)
  - **Criteriu de acceptare:** Accesul la canale respectă apartenența și rolurile.
- [ ] **M2-08 — Incident Management API** (`P0`)
  - **Criteriu de acceptare:** Creare, listare și consultare incidente; ID stabil pentru deduplicare.
- [ ] **M2-09 — Incident Lifecycle State Machine** (`P0`)
  - **Criteriu de acceptare:** Tranzițiile invalide sunt respinse; rezolvarea necesită confirmare umană.
- [ ] **M2-10 — Assignment & Acknowledgment API** (`P0`)
  - **Criteriu de acceptare:** Repartizarea și acceptarea sunt distincte; se evită alocările concurente incompatibile.
- [ ] **M2-11 — Escalation Engine** (`P0`)
  - **Criteriu de acceptare:** Timeout configurabil generează o alertă fără a marca fals incidentul rezolvat.
- [ ] **M2-12 — SignalR** (`P0`)
  - **Criteriu de acceptare:** Actualizările incidentelor ajung la dashboard conectat local.
- [ ] **M2-13 — Gateway pentru mesaje BLE** (`P0`)
  - **Criteriu de acceptare:** Evenimentele primite de la telefonul gateway sunt validate și procesate idempotent.
- [ ] **M2-14 — Integrarea serviciului AI** (`P0`)
  - **Criteriu de acceptare:** Request local, timeout și fallback; rezultatele AI sunt propuneri.
- [ ] **M2-15 — Permisiuni și override manual** (`P0`)
  - **Criteriu de acceptare:** Supervisorul autorizat poate modifica recomandarea; decizia este auditată.
- [ ] **M2-16 — Audit logs și teste backend** (`P0`)
  - **Criteriu de acceptare:** Tranzițiile, autorul și timestampurile sunt salvate; testele critice trec.

### P1 — Diferențiere competitivă

- [ ] **M2-17 — Black Box** (`P1`)
  - **Criteriu de acceptare:** Cronologia completă poate fi reconstruită din evenimente.
- [ ] **M2-18 — Post-Event Analytics API** (`P1`)
  - **Criteriu de acceptare:** Calculează timpi și incidente pe baza datelor disponibile; marchează datele lipsă.
- [ ] **M2-19 — Conflict resolution și sincronizare** (`P1`)
  - **Criteriu de acceptare:** Evenimentele duplicate sau întârziate nu corup starea incidentului.
- [ ] **M2-20 — Import staff CSV** (`P1`)
  - **Criteriu de acceptare:** Fișierul valid este importat; rândurile invalide sunt raportate.

### P2 — Bonus

- [ ] **M2-21 — Sincronizare PostgreSQL cloud** (`P2`)
  - **Criteriu de acceptare:** Sincronizare opțională; fluxul critic rămâne local.
- [ ] **M2-22 — Multi-event management** (`P2`)
  - **Criteriu de acceptare:** Datele și permisiunile sunt izolate între evenimente.

## 2. Integrare și dependențe

Membrul 1: transport; membrul 3: API AI; membrul 4: REST și SignalR. Responsabil și de integrarea tehnică.

În primele două ore, stabiliți împreună schemele JSON, ID-urile, timestampurile UTC, coordonatele, stările incidentelor și semantica ACK. Folosiți mock-uri conforme contractelor până la integrare. Mesajele BLE sunt transportate spre hub printr-un gateway; conectivitatea locală nu este echivalentă cu accesul la internet.

## 3. Roadmap orientativ

- H0–H2: contracte comune și setup.
- H2–H8: API și DB
- H8–H16: lifecycle
- H16–H24: gateway, AI și UI
- H24–H36: escaladare și audit.
- H36–H42: teste integrate, corectarea defectelor.
- H42–H48: code freeze, repetiții și pitch.

## 4. Definition of Done

- [ ] Fluxul critic propriu este demonstrabil fără internet public.
- [ ] Contractele cu celelalte componente sunt testate.
- [ ] Codul este integrat în `develop`, cu instrucțiuni de pornire și fără secrete în repo.
- [ ] Rezultatele simulate sunt etichetate; metricile reale sunt măsurate, nu inventate.
- [ ] Erorile și limitările cunoscute sunt documentate; există o cale manuală pentru operațiunile critice.
- [ ] Demo-ul este repetat împreună cu echipa.

## 5. Limite de siguranță

SENTRA este un prototip complementar procedurilor și comunicațiilor autorizate, nu un substitut pentru serviciile de urgență. Nu se pretinde livrare garantată în cazul unei partiționări totale a rețelei. Deciziile critice și confirmarea rezolvării rămân la personalul autorizat.

**Total:** 22 taskuri — 16 P0, 4 P1, 2 P2.
