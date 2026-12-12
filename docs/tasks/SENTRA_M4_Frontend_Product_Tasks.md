# SENTRA — Membrul 4: Frontend & Product Engineer

> Task list individuală · v1.0 · Hackathon

**Stack:** React, TypeScript, Vite, Tailwind CSS, Leaflet, Recharts, SignalR  
**Director:** `frontend/`  
**Branch:** `feature/command-center`  
**Livrabil principal:** Supervisorul poate urmări, confirma și coordona incidentul din dashboard, fără terminal și fără internet public.

Document complementar: `SENTRA_Platform_Specification.md`. Planul presupune 48 de ore, Android-first și un Edge Hub local. P0 este backlogul de bază propus, nu o garanție de finalizare; P1 și P2 sunt condiționate de stabilitatea fluxului critic.

## 1. Taskuri individuale

### P0 — MVP

- [ ] **M4-01 — Inițializare React + TypeScript** (`P0`)
  - **Criteriu de acceptare:** Build local funcțional; resursele critice nu depind de CDN.
- [ ] **M4-02 — Branding SENTRA și design system** (`P0`)
  - **Criteriu de acceptare:** Culori, tipografie, stări și componente coerente, cu contrast accesibil.
- [ ] **M4-03 — Dashboard layout și navigation** (`P0`)
  - **Criteriu de acceptare:** Navigare funcțională pe laptop și layout adaptabil.
- [ ] **M4-04 — Hartă interactivă offline** (`P0`)
  - **Criteriu de acceptare:** Harta evenimentului este stocată local și funcționează fără internet.
- [ ] **M4-05 — Markere incidente și staff** (`P0`)
  - **Criteriu de acceptare:** Poziții și statusuri distincte; timestamp și poziții vechi vizibile.
- [ ] **M4-06 — Filtre departament și severitate** (`P0`)
  - **Criteriu de acceptare:** Filtrarea nu ascunde accidental alertele critice din Alert Center.
- [ ] **M4-07 — Incident Management Panel** (`P0`)
  - **Criteriu de acceptare:** Listare, detalii, creare manuală și actualizare autorizată.
- [ ] **M4-08 — AI Incident Commander Panel** (`P0`)
  - **Criteriu de acceptare:** Afișează propuneri, incertitudine și informații lipsă.
- [ ] **M4-09 — Smart Dispatch Recommendation UI** (`P0`)
  - **Criteriu de acceptare:** Arată echipe eligibile și motivele recomandării.
- [ ] **M4-10 — Confirmare și override manual** (`P0`)
  - **Criteriu de acceptare:** Supervisorul poate accepta sau modifica propunerea; erorile sunt afișate.
- [ ] **M4-11 — Incident Timeline** (`P0`)
  - **Criteriu de acceptare:** Evenimentele apar în ordine și diferențiază statusurile de livrare/intervenție.
- [ ] **M4-12 — Alert Center și escaladări** (`P0`)
  - **Criteriu de acceptare:** Alertele sunt vizibile, confirmabile și nu dispar fără acțiune.
- [ ] **M4-13 — SignalR client** (`P0`)
  - **Criteriu de acceptare:** Actualizările locale apar live; reconectarea reîncarcă starea.
- [ ] **M4-14 — Network Status și delivery indicators** (`P0`)
  - **Criteriu de acceptare:** Stările offline, deconectat și date vechi sunt distincte.
- [ ] **M4-15 — Integrare API și teste frontend** (`P0`)
  - **Criteriu de acceptare:** Fluxul de incident este testat; loading, empty și error states sunt acoperite.

### P1 — Diferențiere competitivă

- [ ] **M4-16 — Predictive Crowd Heatmap** (`P1`)
  - **Criteriu de acceptare:** Prezintă estimările cu eticheta simulare și orizontul de predicție.
- [ ] **M4-17 — Mesh Network Visualization** (`P1`)
  - **Criteriu de acceptare:** Afișează telemetrie măsurată sau simulare explicit etichetată.
- [ ] **M4-18 — Digital Twin Simulation UI** (`P1`)
  - **Criteriu de acceptare:** Scenariile ipotetice sunt separate vizual de operațiunile reale.
- [ ] **M4-19 — Post-Event Analytics Dashboard** (`P1`)
  - **Criteriu de acceptare:** KPI provin din API sau date demo marcate clar.
- [ ] **M4-20 — Black Box Timeline Viewer** (`P1`)
  - **Criteriu de acceptare:** Permite inspectarea evenimentelor și a actorilor autorizați.

### P2 — Bonus

- [ ] **M4-21 — Event Management Admin Interface** (`P2`)
  - **Criteriu de acceptare:** Configurarea zonelor și a staffului respectă permisiunile.
- [ ] **M4-22 — Export rapoarte și landing page** (`P2`)
  - **Criteriu de acceptare:** Exportul este verificabil; landing page explică produsul fără afirmații nevalidate.

## 2. Integrare și dependențe

Membrul 2: REST/SignalR; membrul 1: telemetrie și localizare; membrul 3: output AI și simulare.

În primele două ore, stabiliți împreună schemele JSON, ID-urile, timestampurile UTC, coordonatele, stările incidentelor și semantica ACK. Folosiți mock-uri conforme contractelor până la integrare. Mesajele BLE sunt transportate spre hub printr-un gateway; conectivitatea locală nu este echivalentă cu accesul la internet.

## 3. Roadmap orientativ

- H0–H2: contracte comune și setup.
- H2–H8: layout + mock
- H8–H16: hartă și incidente
- H16–H24: integrare live
- H24–H36: polish și vizualizări P1.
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

**Total:** 22 taskuri — 15 P0, 5 P1, 2 P2.
