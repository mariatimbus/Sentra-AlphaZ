# SENTRA — Membrul 1: Mobile & Mesh Network Engineer

> Task list individuală · v1.0 · Hackathon

**Stack:** Kotlin, Jetpack Compose, Android BLE APIs, Room/SQLite  
**Director:** `mobile/`  
**Branch:** `feature/mobile-mesh`  
**Livrabil principal:** Transmiterea unui incident între trei telefoane Android, printr-un nod intermediar, fără internet.

Document complementar: `SENTRA_Platform_Specification.md`. Planul presupune 48 de ore, Android-first și un Edge Hub local. P0 este backlogul de bază propus, nu o garanție de finalizare; P1 și P2 sunt condiționate de stabilitatea fluxului critic.

## 1. Taskuri individuale

### P0 — MVP

- [ ] **M1-01 — Inițializare aplicație Android** (`P0`)
  - **Criteriu de acceptare:** Aplicația pornește pe un telefon fizic; permisiunile sunt gestionate.
- [ ] **M1-02 — Bluetooth device discovery** (`P0`)
  - **Criteriu de acceptare:** Identifică dispozitivele SENTRA din apropiere.
- [ ] **M1-03 — BLE advertising & scanning** (`P0`)
  - **Criteriu de acceptare:** Două dispozitive se descoperă reciproc; erorile sunt vizibile.
- [ ] **M1-04 — Comunicare între două dispozitive** (`P0`)
  - **Criteriu de acceptare:** Un mesaj text cu ID unic este primit fără internet.
- [ ] **M1-05 — Multi-hop message forwarding** (`P0`)
  - **Criteriu de acceptare:** A transmite către C prin B; se verifică absența legăturii directe A–C.
- [ ] **M1-06 — Identificare și deduplicare** (`P0`)
  - **Criteriu de acceptare:** Același ID nu este afișat sau procesat de două ori; TTL limitează buclele.
- [ ] **M1-07 — Store-and-forward** (`P0`)
  - **Criteriu de acceptare:** Mesajul rămâne în coadă și este retransmis când reapare o cale.
- [ ] **M1-08 — Confirmarea livrării (ACK)** (`P0`)
  - **Criteriu de acceptare:** Distinge mesajul expediat, recepționat și confirmat de operator.
- [ ] **M1-09 — Priority Queue** (`P0`)
  - **Criteriu de acceptare:** Mesajele urgente au prioritate față de chatul obișnuit.
- [ ] **M1-10 — Stocare locală offline** (`P0`)
  - **Criteriu de acceptare:** Mesajele și incidentele locale persistă după restart.
- [ ] **M1-11 — Interfață mobilă chat** (`P0`)
  - **Criteriu de acceptare:** Canalele și statusurile de livrare sunt vizibile.
- [ ] **M1-12 — Raportare incident și SOS** (`P0`)
  - **Criteriu de acceptare:** Raportul structurat este trimis chiar dacă AI-ul nu este disponibil.
- [ ] **M1-13 — Confirmarea intervențiilor** (`P0`)
  - **Criteriu de acceptare:** Stafful poate accepta și actualiza intervenția prin mesaje.
- [ ] **M1-14 — Transmitere locație și status** (`P0`)
  - **Criteriu de acceptare:** Poziția sau zona raportată include timestamp; datele vechi sunt marcate.
- [ ] **M1-15 — Integrare Edge Command Hub** (`P0`)
  - **Criteriu de acceptare:** Un telefon gateway transmite evenimente la hub prin rețea locală fără internet.
- [ ] **M1-16 — Autentificare mesaje și teste** (`P0`)
  - **Criteriu de acceptare:** Mesajele neautorizate sunt respinse; se testează pierderi și duplicate.

### P1 — Diferențiere competitivă

- [ ] **M1-17 — Self-healing mesh** (`P1`)
  - **Criteriu de acceptare:** O rută alternativă existentă permite livrarea după pierderea unui nod.
- [ ] **M1-18 — Sincronizare după reconectare** (`P1`)
  - **Criteriu de acceptare:** Evenimentele restante se sincronizează fără duplicate.
- [ ] **M1-19 — Network diagnostics** (`P1`)
  - **Criteriu de acceptare:** Afișează noduri, hop-uri, latență și rezultate măsurate.
- [ ] **M1-20 — Notificări haptice** (`P1`)
  - **Criteriu de acceptare:** Alerta urgentă generează notificare distinctă cu confirmare.

### P2 — Bonus

- [ ] **M1-21 — Autentificare NFC** (`P2`)
  - **Criteriu de acceptare:** Brățara de test este asociată unui cont autorizat; nu se bazează exclusiv pe UID.
- [ ] **M1-22 — Relay hardware** (`P2`)
  - **Criteriu de acceptare:** Un dispozitiv dedicat retransmite mesaje într-un test controlat.

## 2. Integrare și dependențe

Membrul 2: gateway și protocol; membrul 4: poziții și statusuri de livrare.

În primele două ore, stabiliți împreună schemele JSON, ID-urile, timestampurile UTC, coordonatele, stările incidentelor și semantica ACK. Folosiți mock-uri conforme contractelor până la integrare. Mesajele BLE sunt transportate spre hub printr-un gateway; conectivitatea locală nu este echivalentă cu accesul la internet.

## 3. Roadmap orientativ

- H0–H2: contracte comune și setup.
- H2–H8: BLE direct
- H8–H16: multi-hop
- H16–H24: SOS + gateway
- H24–H36: robustețe și P1.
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
