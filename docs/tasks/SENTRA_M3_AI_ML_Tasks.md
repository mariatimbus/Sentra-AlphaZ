# SENTRA — Membrul 3: AI & ML Engineer

> Task list individuală · v1.0 · Hackathon

**Stack:** Python, FastAPI, scikit-learn, pandas, NumPy, NetworkX; ONNX/OpenCV opțional  
**Director:** `ai-engine/`  
**Branch:** `feature/ai-engine`  
**Livrabil principal:** Un mesaj este clasificat offline, transformat într-un incident propus și asociat unei echipe eligibile, cu explicație.

Document complementar: `SENTRA_Platform_Specification.md`. Planul presupune 48 de ore, Android-first și un Edge Hub local. P0 este backlogul de bază propus, nu o garanție de finalizare; P1 și P2 sunt condiționate de stabilitatea fluxului critic.

## 1. Taskuri individuale

### P0 — MVP

- [ ] **M3-01 — Inițializare serviciu Python AI** (`P0`)
  - **Criteriu de acceptare:** Endpoint local răspunde fără internet.
- [ ] **M3-02 — Dataset sintetic de incidente** (`P0`)
  - **Criteriu de acceptare:** Exemple etichetate, seed reproductibil și separare train/test; datele sunt marcate sintetice.
- [ ] **M3-03 — Incident Intent Classification** (`P0`)
  - **Criteriu de acceptare:** Distinge mesajele operaționale de raportări; raportează erorile pe setul de test.
- [ ] **M3-04 — Incident Type Classification** (`P0`)
  - **Criteriu de acceptare:** Propune categoria; cazurile ambigue sunt marcate pentru verificare.
- [ ] **M3-05 — Entity Extraction** (`P0`)
  - **Criteriu de acceptare:** Extrage locația și detaliile explicite, fără a inventa câmpuri lipsă.
- [ ] **M3-06 — Severity Recommendation** (`P0`)
  - **Criteriu de acceptare:** Propune urgența și incertitudinea; SOS explicit nu este blocat de AI.
- [ ] **M3-07 — Offline inference pipeline** (`P0`)
  - **Criteriu de acceptare:** Modelul și resursele sunt disponibile local, fără apel cloud.
- [ ] **M3-08 — Output AI JSON** (`P0`)
  - **Criteriu de acceptare:** Schema comună este validată; include explicație și câmpuri necunoscute.
- [ ] **M3-09 — Smart Dispatch Engine** (`P0`)
  - **Criteriu de acceptare:** Produce o listă ordonată de echipe eligibile sau semnalează lipsa acestora.
- [ ] **M3-10 — Filtrare calificări și disponibilitate** (`P0`)
  - **Criteriu de acceptare:** Echipele necalificate sau indisponibile sunt excluse.
- [ ] **M3-11 — Scoring distanță și încărcare** (`P0`)
  - **Criteriu de acceptare:** Scorul este reproductibil; pozițiile vechi și lipsă sunt tratate explicit.
- [ ] **M3-12 — Explicarea recomandărilor** (`P0`)
  - **Criteriu de acceptare:** Prezintă motive verificabile pentru selecție și excluderi.
- [ ] **M3-13 — Fallback determinist și teste AI** (`P0`)
  - **Criteriu de acceptare:** Raportarea manuală funcționează dacă modelul cade; se testează cazurile ambigue.

### P1 — Diferențiere competitivă

- [ ] **M3-14 — Semantic Incident Deduplication** (`P1`)
  - **Criteriu de acceptare:** Propune gruparea rapoartelor similare; nu șterge automat incidente.
- [ ] **M3-15 — Date sintetice crowd** (`P1`)
  - **Criteriu de acceptare:** Generează fluxuri pe zone cu seed și ipoteze documentate.
- [ ] **M3-16 — Crowd Density Estimation** (`P1`)
  - **Criteriu de acceptare:** Estimează ocuparea pe date simulate, marcând sursa și incertitudinea.
- [ ] **M3-17 — Congestion Forecasting Model** (`P1`)
  - **Criteriu de acceptare:** Compară predicția cu un baseline pe date sintetice separate temporal.
- [ ] **M3-18 — Pathfinding Dijkstra / A*** (`P1`)
  - **Criteriu de acceptare:** Calculează trasee pe graful local, respectând zonele închise.
- [ ] **M3-19 — Digital Twin Simulation Engine** (`P1`)
  - **Criteriu de acceptare:** Simulează scenarii reproductibile fără a modifica incidente reale.
- [ ] **M3-20 — AI Situation Summarization** (`P1`)
  - **Criteriu de acceptare:** Rezumatul se bazează pe evenimente observate și indică datele lipsă.

### P2 — Bonus

- [ ] **M3-21 — LLM online sau model local compact** (`P2`)
  - **Criteriu de acceptare:** Îmbunătățește interpretarea fără a deveni dependență critică.
- [ ] **M3-22 — Computer Vision Crowd Counting** (`P2`)
  - **Criteriu de acceptare:** Demo pe date autorizate sau sintetice; fără identificare facială.

## 2. Integrare și dependențe

Membrul 2: schema de inferență și dispatch; membrul 4: explicații, heatmap și simulare.

În primele două ore, stabiliți împreună schemele JSON, ID-urile, timestampurile UTC, coordonatele, stările incidentelor și semantica ACK. Folosiți mock-uri conforme contractelor până la integrare. Mesajele BLE sunt transportate spre hub printr-un gateway; conectivitatea locală nu este echivalentă cu accesul la internet.

## 3. Roadmap orientativ

- H0–H2: contracte comune și setup.
- H2–H8: dataset + baseline
- H8–H16: clasificare și dispatch
- H16–H24: integrare offline
- H24–H36: crowd și simulare.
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

**Total:** 22 taskuri — 13 P0, 7 P1, 2 P2.
