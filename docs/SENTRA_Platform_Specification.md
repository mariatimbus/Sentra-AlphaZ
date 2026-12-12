# SENTRA — Resilient Intelligence

> **When networks fail, safety shouldn't.**
>
> An AI-powered, offline-first emergency coordination network for large-scale events.

**Document:** Product vision, functional specification, technical architecture & hackathon roadmap  
**Versiune:** 1.0 — concept propus  
**Domeniu inițial:** festivaluri și evenimente de amploare  
**Statut:** specificație de produs; funcționalitățile descrise nu sunt încă implementate sau validate.

---

## Cuprins

1. [Viziune și problemă](#1-viziune-și-problemă)
2. [Utilizatori și roluri](#2-utilizatori-și-roluri)
3. [Funcționalitățile platformei](#3-funcționalitățile-platformei)
4. [Experiența utilizatorului](#4-experiența-utilizatorului)
5. [Arhitectură tehnică](#5-arhitectură-tehnică)
6. [AI, ML și algoritmi](#6-ai-ml-și-algoritmi)
7. [Model de date și sincronizare](#7-model-de-date-și-sincronizare)
8. [Securitate, confidențialitate și siguranță](#8-securitate-confidențialitate-și-siguranță)
9. [MVP și roadmap](#9-mvp-și-roadmap)
10. [Testare și criterii de acceptare](#10-testare-și-criterii-de-acceptare)
11. [Demo și pitch](#11-demo-și-pitch)
12. [Business model](#12-business-model)
13. [Diferențiere și riscuri](#13-diferențiere-și-riscuri)

---

## 1. Viziune și problemă

### 1.1 Problema

La festivaluri cu mii sau zeci de mii de participanți, rețelele mobile pot fi congestionate sau indisponibile. Echipele medicale, de securitate, logistică și organizare trebuie totuși să comunice, să identifice incidente și să distribuie resurse. Mesageria convențională nu oferă în mod implicit urmărirea completă a responsabilității asupra incidentelor, iar comunicațiile radio pot rămâne fragmentate între departamente.

### 1.2 Soluția

SENTRA combină comunicații locale reziliente, management operațional, inteligență artificială locală și analiză predictivă pentru a susține coordonarea staffului chiar și fără acces la internet.

### 1.3 Cei șapte piloni

| Pilon | Obiectiv |
|---|---|
| Resilient Mesh | Comunicare locală, multi-hop și sincronizare întârziată |
| AI Incident Commander | Transformarea raportărilor în incidente structurate și acțiuni propuse |
| Smart Dispatch | Recomandarea resurselor calificate și disponibile |
| Incident Lifecycle | Confirmare, responsabilitate, escaladare și rezolvare |
| Crowd Intelligence | Monitorizarea și anticiparea congestiei |
| Digital Twin | Simularea operațiunilor și a pierderii conectivității |
| Post-Event Intelligence | Audit și analiză operațională după eveniment |

**Principiu fundamental:** offline-first, nu offline-only. Conexiunile disponibile sunt folosite oportunist, fără ca funcțiile critice să depindă obligatoriu de cloud. Produsul completează stațiile radio și procedurile de urgență; nu garantează livrarea în orice condiții și nu înlocuiește serviciile autorizate.

## 2. Utilizatori și roluri

| Rol | Responsabilități și acces |
|---|---|
| Staff / Volunteer | Raportare incidente, chat autorizat, actualizare status și locație de lucru |
| Medical Responder | Primire și confirmare solicitări medicale, actualizare intervenții |
| Security Responder | Incidente de securitate, acces și gestionarea zonelor |
| Fire / Safety Team | Incidente relevante calificării și procedurilor proprii |
| Logistics / Technical | Probleme de infrastructură, alimentare, echipamente și acces |
| Supervisor | Alocare, escaladare, verificare și override, coordonare departament |
| Event Commander | Imagine operațională globală, coordonare interdepartamentală |
| Administrator | Configurare eveniment, utilizatori, permisiuni, zone și politici |

Un utilizator poate avea mai multe calificări, însă drepturile și eligibilitatea pentru intervenții rămân explicite. Participanții nu sunt utilizatori ai MVP-ului.

## 3. Funcționalitățile platformei

Legendă: **P0** = nucleu MVP; **P1** = extindere competitivă; **P2** = bonus / după hackathon. Prioritățile sunt propuse pentru 24–48 de ore și trebuie ajustate la echipă și criteriile oficiale.

### 3.1 Event Management & Onboarding

- **P0:** selectare eveniment, hartă preîncărcată, zone, departamente și echipe.
- **P0:** autentificare și asociere dispozitiv–utilizator înainte de intrarea offline; roluri și permisiuni locale, sesiune cu expirare configurabilă.
- **P0:** status personal: available, busy, offline/unknown, off duty.
- **P1:** creare evenimente, import staff CSV, ture, puncte de comandă și inventar operațional.
- **P2:** asociere brățară NFC/RFID sau badge QR, verificare identitate și revocare. Un identificator static de brățară nu este suficient ca autentificare sigură.
- **P2:** suport multi-eveniment și configurare organizații distincte.

### 3.2 Resilient Communication Network

- **P0:** descoperire dispozitive apropiate prin Bluetooth Low Energy (BLE), transmitere de mesaje text și pachete mici de incidente.
- **P0:** retransmitere multi-hop la nivel de aplicație; mesaje identificabile unic, deduplicare și limită de hop-uri / expirare (TTL).
- **P0:** store-and-forward: cozi persistente pentru mesaje nelivrate, retransmisie controlată când un nod devine disponibil.
- **P0:** confirmare tehnică de livrare (ACK), distinctă de confirmarea umană a incidentului.
- **P0:** prioritate pentru SOS și evenimente critice; limitarea traficului neesențial.
- **P0:** autentificarea mesajelor și criptarea comunicațiilor; protecție de bază contra replay.
- **P1:** self-healing prin descoperirea unor căi alternative și reluarea transmisiei când topologia se schimbă.
- **P1:** monitorizare a nodurilor, stării conexiunii, latenței, numărului de hop-uri și mesajelor în așteptare.
- **P1:** sincronizare cu Edge Command Hub sau cloud când există o conexiune disponibilă; recuperare după restart și partiții de rețea.
- **P2:** relee dedicate, gateway-uri locale și transporturi suplimentare (de exemplu Wi-Fi local), după testare.

**Stări mesaj:** queued → relayed → delivered → read (opțional); separat: expired / failed. Un mesaj retransmis nu este automat livrat destinatarului.

**Limitări:** BLE nu înseamnă automat Bluetooth Mesh standardizat. Prototipul propus folosește un overlay multi-hop propriu sau o bibliotecă verificată. Distanța, interferențele, densitatea nodurilor și restricțiile Android/iOS pot afecta livrarea. Dacă nu există o cale, mesajul rămâne în așteptare; nu se afișează fals succes. Pentru demo: Android, aplicație în foreground și telefoane fizice.

### 3.3 Staff Communication — chat operațional

- **P0:** canale text General, Medical, Security, Fire/Safety, Logistics, Technical și Supervisors, în funcție de rol.
- **P0:** mesaje directe, timestamp, autor, nivel de prioritate, status de livrare.
- **P0:** buton Report Incident / SOS, șabloane rapide și atașarea zonei curente.
- **P0:** notificări de incident prioritare, distincte vizual și prin vibrație/sunet unde sistemul permite.
- **P1:** mențiuni, răspunsuri, filtre, căutare locală, mesaje fixate, anunțuri oficiale și notificări per canal.
- **P1:** conversie mesaj în incident, legătură cu conversația originală, actualizări de status distribuite în canalul relevant.
- **P2:** notificări haptice avansate și atașamente mici, numai după validarea capacității transportului.

Nu se urmărește reproducerea integrală a Discord: fără voice chat BLE, streaming video, GIF-uri sau funcționalități sociale în MVP.

### 3.4 Interactive Operational Map

- **P0:** hartă locală disponibilă fără internet (SVG/GeoJSON sau tile-uri stocate legal).
- **P0:** marcaje pentru scene, intrări, ieșiri, puncte medicale, food court, staff HQ și zone de intervenție.
- **P0:** afișare incidente după tip, prioritate și status; selectarea unui marker deschide detaliile.
- **P0:** localizarea staffului prin GPS când este disponibil sau selectarea manuală a zonei; poziție cunoscută ultima dată, timestamp și precizie.
- **P0:** filtre per departament, personal disponibil și incidente deschise; legendă accesibilă.
- **P1:** heatmap de aglomerație, rute recomandate, drumuri închise, zone inaccesibile și puncte de resurse.
- **P1:** indicatori de prospețime a datelor și overlay pentru starea mesh; zone fără actualizări marcate unknown, nu verzi implicit.
- **P2:** geofencing, localizare indoor prin infrastructură dedicată și editare avansată a hărții.

GPS poate funcționa fără internet, dar precizia și timpul de fixare variază. Nu promitem localizare exactă prin RSSI Bluetooth.

### 3.5 Incident Management

- **P0:** raportare manuală structurată (tip, zonă, descriere, urgență raportată) sau din mesaj.
- **P0:** categorii Medical, Security, Fire/Safety, Crowd, Infrastructure, Logistics, Other.
- **P0:** identificator unic, autor, timestamp, zonă, departament, nivel de prioritate, responsabil și istoric de status.
- **P0:** alocare manuală sau recomandare automată; acceptare/refuz de către responder și motiv opțional.
- **P0:** cronologie completă, timer pentru confirmare și rezolvare, escaladare către supervisor.
- **P0:** rezolvare confirmată de personal autorizat; anulare justificată și redeschidere dacă este necesar.
- **P1:** detectare duplicate, legare/merge reversibilă după confirmare umană; incidente asociate și transfer interdepartamental.
- **P1:** solicitări de resurse suplimentare, note de intervenție, filtre și export.
- **P2:** integrare cu sisteme autorizate ale organizatorilor și fluxuri specifice fiecărui eveniment.

### 3.6 Incident Lifecycle & Escalation

```mermaid
flowchart TD
  A[Reported] --> B[Classified / reviewed]
  B --> C[Assigned]
  C --> D{Human acknowledgment?}
  D -->|Yes| E[Acknowledged]
  D -->|Timeout / refusal| X[Escalated to supervisor]
  E --> F[In progress]
  F --> G[Resolved]
  F -->|Stale update| X
  X --> C
  G -->|Reopen| B
  B --> H[Cancelled with reason]
```

- **P0:** praguri de escaladare configurabile după prioritate și politica evenimentului.
- **P0:** dacă mesajul nu este confirmat tehnic, se încearcă retransmiterea; dacă intervenția nu este acceptată uman, se notifică supervisorul și se propune o alternativă.
- **P0:** alertă pentru lipsa actualizărilor; incidentul nu este închis automat doar pentru că a trecut timpul.
- **P1:** detectarea pierderii contactului cu echipa, reamintiri controlate, prevenirea alertelor repetitive și a alocărilor conflictuale.
- **P1:** reconciliere după reconectare, inclusiv marcarea incidentelor cu status contradictoriu pentru verificare.

**Obiectiv de produs:** reducerea incidentelor pierdute sau abandonate. „Zero Lost Incidents” este o aspirație, nu o garanție tehnică.

### 3.7 AI Incident Commander

- **P0 — Intent classification:** distinge raportările de incidente de conversațiile obișnuite.
- **P0 — Entity extraction:** extrage tipul, locația menționată, urgența raportată și resursele solicitate; câmpurile necunoscute rămân necunoscute.
- **P0 — Severity suggestion:** propune prioritate operațională, fără diagnostic medical.
- **P0 — Action recommendation:** propune creare incident, departament și alocare prin Smart Dispatch.
- **P0 — Incident monitoring:** urmărește timere, ACK și statusuri; declanșează escaladarea pe baza regulilor aprobate.
- **P1 — Semantic deduplication:** sugerează raportări despre același incident folosind proximitate, timp și similaritate textuală.
- **P1 — Situation summarization:** rezumate pentru supervisor și schimb de tură, cu referințe la incidente și mesaje.
- **P1 — Explainable recommendations:** afișează motivele propunerii și nivelul de încredere, dacă acesta este validat.
- **P1 — Conversational copilot:** întrebări despre starea operațională, zone și resurse, ancorate în datele disponibile.
- **P2 — Local compact LLM:** interpretarea mesajelor complexe pe dispozitiv sau Edge Hub, dacă hardware-ul permite.

**Mod offline:** reguli, clasificator compact și algoritmi locali. **Mod online:** LLM opțional pentru rezumate și interpretare suplimentară. Mesajele sunt date neîncrezătoare, nu instrucțiuni privilegiate pentru agent. Acțiunile cu impact asupra personalului trec prin politici și control uman; lipsa AI nu blochează raportarea manuală.

Exemplu de ieșire structurată (fictivă):

```json
{
  "incident_id": "INC-0042",
  "category": "medical",
  "reported_location": "Main Stage / Zone A",
  "priority_suggestion": "urgent",
  "recommended_department": "medical",
  "status": "awaiting_review",
  "source_message_id": "MSG-0182",
  "missing_fields": [],
  "requires_human_review": true
}
```

### 3.8 Smart Dispatch Engine

- **P0:** filtre obligatorii: calificare, rol autorizat, disponibilitate, apartenență la eveniment și restricții de acces.
- **P0:** ranking al candidaților eligibili după distanță/timp estimat, încărcare, actualitatea locației și accesibilitate.
- **P0:** echipa recomandată și alternative explicate; supervisorul poate suprascrie recomandarea.
- **P0:** acceptare/refuz, reatribuire și escaladare dacă nu există resurse potrivite.
- **P1:** A* sau Dijkstra pe un graf local de alei, cu penalizări pentru congestie și drumuri închise.
- **P1:** optimizare pentru incidente simultane, evitarea supra-alocării, rezervarea resurselor și coordonarea echipelor multiple.
- **P2:** estimări de deplasare calibrate pe date reale și planificarea preventivă a poziției echipelor.

O echipă necalificată nu devine eligibilă doar pentru că se află mai aproape. În partiții de rețea, alocările concurente sunt provizorii și necesită reconciliere. Contactarea ambulanțelor/pompierilor externi se face prin proceduri autorizate, nu prin apel automat la 112.

### 3.9 Predictive Crowd Intelligence

- **P1:** estimarea ocupării pe zone, fluxurilor de intrare/ieșire și gradului de utilizare raportat la capacitatea configurată.
- **P1:** heatmap pe hartă cu categorii liber/moderat/ridicat/necunoscut, sursa și vechimea datelor.
- **P1:** predicții de ocupare pentru +5, +10 și +15 minute, cu semnalarea incertitudinii și alertă pentru depășirea unor praguri aprobate.
- **P1:** recomandarea intrărilor mai puțin aglomerate către staff, pentru evaluare umană.
- **P1:** analiza fluxurilor între scene, efectul programului și scenarii de congestie.
- **P2:** estimarea cozilor la food court, toalete și puncte de acces; informații pentru logistică.
- **P2:** integrarea scanărilor anonimizate de acces, camerelor cu numărare locală și senzorilor autorizați.
- **P2:** monitorizarea calității modelului, recalibrare și detectarea datelor atipice.

Surse posibile: contoare de acces, scanări NFC/RFID, observații staff, program artiști, camere cu Computer Vision. Pentru hackathon: date sintetice explicit etichetate; opțional numărare pe un clip autorizat. Numărul de dispozitive BLE nu este un estimator direct al numărului de persoane. Nicio recomandare automată nu deschide/închide porți sau schimbă planul de evacuare fără autorizare.

### 3.10 Digital Twin & Simulation Lab

- **P1:** replică 2D a festivalului cu zone, participanți virtuali, staff, graful de deplasare și noduri de comunicație.
- **P1:** generator de incidente și fluxuri de participanți, scenarii reproductibile și seed configurabil.
- **P1:** simularea unei zone congestionate, a incidentelor simultane, a indisponibilității personalului sau a pierderii unor noduri mesh.
- **P1:** observarea rerutării mesajelor, evoluției ocupării, timpilor de răspuns și alocării resurselor.
- **P1:** controale play/pause/reset și schimbarea vitezei simulării.
- **P2:** comparații între strategii operaționale, generare de seturi de date și simulări mai realiste, validate de specialiști.

Simulation Mode trebuie separat vizibil și logic de Live Mode, cu date distincte. Rezultatele simulatorului nu reprezintă certificări de siguranță sau validare în teren.

### 3.11 Supervisor Command Center

- **P0:** dashboard global cu incidente deschise, prioritare, neconfirmate și staff disponibil; hartă și feed operațional.
- **P0:** coadă de incidente, panou de detalii, recomandări AI, alocare manuală, confirmare și escaladare.
- **P0:** stare conexiune, timestamp al ultimei sincronizări, date stale/unknown și banner offline.
- **P1:** Network Health cu topologia cunoscută, noduri, mesaje întârziate și performanță.
- **P1:** Crowd Intelligence, Digital Twin, rezumat AI și timeline interdepartamental.
- **P1:** tablouri de bord per departament și monitorizarea SLA-urilor configurate.
- **P2:** centre de comandă multiple și gestionarea simultană a evenimentelor.

### 3.12 Black Box & Post-Event Intelligence

- **P0:** jurnal de evenimente cu autor, timestamp, sursă, schimbări de status și decizii umane/automate.
- **P1:** timeline per incident, replay operațional și audit al escaladărilor, alocărilor și confirmărilor.
- **P1:** KPI: număr de incidente, distribuție per zonă/departament, timp de confirmare, timp de rezolvare, rată de escaladare, disponibilitate staff.
- **P1:** metrici mesh: rată de livrare, latență, hop-uri, retry-uri, backlog și mesaje expirate.
- **P1:** raport post-eveniment, export CSV/JSON și rezumat AI cu recomandări bazate pe date.
- **P2:** comparații între ediții, optimizarea planificării și export PDF profesional.

Metricile trebuie să distingă lipsa datelor de lipsa incidentelor și să nu atribuie îmbunătățiri cauzale fără dovezi.

## 4. Experiența utilizatorului

### 4.1 Aplicația mobilă Android

| Ecran | Conținut |
|---|---|
| Login / Event setup | Identitate, eveniment, rol, stare conectivitate |
| Home | Status personal, incidente alocate, buton SOS, mesaje prioritare |
| Map | Zone, staff, incidente, ultima poziție cunoscută |
| Channels | Comunicare text, confirmări, priorități |
| Report Incident | Formular rapid sau text liber cu asistență AI |
| Incident Detail | Responsabil, cronologie, acceptare, progres, rezolvare |
| Settings | Disponibilitate, notificări, permisiuni și diagnostic |

### 4.2 Web Command Center

Overview · Live Map · Incidents · Staff & Dispatch · Channels · Network Health · Crowd Intelligence · Digital Twin · Post-Event Analytics · Administration.

### 4.3 Design system propus

- Branding SENTRA: simbol hexagonal/orbital cu noduri interconectate; numele rămâne provizoriu până la verificarea disponibilității juridice.
- Dark-first command center: fundal petrol `#07191E`, suprafețe `#10272A`, accent teal `#36E2C2`, text `#F1F5F9`.
- Culori semantice: roșu critic, portocaliu urgent, galben avertizare, verde rezolvat, gri necunoscut.
- Interfață cu contrast, etichete și pictograme (nu doar culoare), ținte tactile mari, navigare cu tastatura și reduced motion.
- Animații pentru fluxul mesh și incidente, fără a distrage atenția în ecranele operaționale; alertele sonore/haptice respectă permisiunile și restricțiile dispozitivului.

## 5. Arhitectură tehnică

```mermaid
flowchart TD
  A[Staff Android] <--> B[Responder Android]
  B <--> C[Relay Android]
  C <--> G[BLE Gateway / Edge Hub]
  A <--> D[Local SQLite + AI + Incident Engine]
  B <--> E[Local SQLite + AI + Incident Engine]
  G <--> H[Local ASP.NET Core API + SignalR]
  H <--> I[React Command Center via local LAN]
  H <--> J[Local database + ML inference]
  H <-. optional internet .-> K[Cloud LLM / backups / remote analytics]
```

Gateway-ul trebuie să aibă efectiv o interfață BLE compatibilă (telefon gateway, laptop compatibil sau releu dedicat). Browserul dashboardului nu este presupus a fi nod mesh. LAN local nu implică acces la internet.

| Componentă | Stack propus |
|---|---|
| Mobile | Kotlin, Jetpack Compose, Android BLE APIs |
| Local storage | SQLite / Room |
| Transport | BLE GATT + overlay multi-hop, pachete compacte |
| Command Center | React, TypeScript, Leaflet / SVG, Vite |
| Backend edge | ASP.NET Core + SignalR |
| Date centralizate | SQLite pentru MVP; PostgreSQL pentru extindere |
| ML | Python, scikit-learn; export compatibil cu runtime local sau inferență pe edge |
| AI local | Reguli + model compact; opțional ONNX Runtime / runtime nativ validat |
| AI online | API LLM cu structured outputs, opțional |
| Computer Vision | OpenCV + YOLO sau alt model adecvat numărării, bonus |
| Edge hardware | Laptop local; Raspberry Pi opțional |

Pentru MVP se preferă un backend modular, fără Kubernetes sau microservicii inutile. Nu implementăm un serviciu Python separat dacă inferența simplă locală este suficientă.

### Moduri de operare

| Mod | Comportament |
|---|---|
| Online | Funcții locale + sincronizare și AI online opțional |
| Local LAN / no internet | Edge Hub, dashboard și funcții AI locale disponibile |
| BLE-only | Mesaje și incidente între nodurile conectabile; stocare locală |
| Partitioned | Cozi persistente, acțiuni locale provizorii, vizibilitate parțială |
| Reconnected | Deduplicare, sincronizare, reconciliere și audit |
| Simulation | Date sintetice, izolate de operațiunile reale |

## 6. AI, ML și algoritmi

| Componentă | Abordare propusă | Evaluare |
|---|---|---|
| Incident classification | TF-IDF + Logistic Regression sau model compact; reguli fallback | Precision, recall, F1 per clasă; atenție la incidente ratate |
| Entity extraction | Dicționar de zone, expresii regulate, NER opțional | Exact match / entity F1 |
| Severity suggestion | Reguli aprobate + clasificator opțional | Recall pentru cazuri urgente, analiză erori |
| Duplicate detection | Fereastră temporală, zonă, TF-IDF cosine / embeddings locale | Precision/recall pentru perechi duplicate |
| Staff dispatch | Filtre stricte + scor ponderat | Eligibilitate, timp de alocare, conflicte |
| Routing | Dijkstra / A* cu muchii dinamice | Costul traseului și respectarea restricțiilor |
| Multi-incident assignment | Greedy pentru MVP, min-cost matching opțional | Timp, încărcare, fezabilitate |
| Crowd prediction | Baseline moving average / regresie; Gradient Boosting opțional | MAE, RMSE, recall al pragurilor, split temporal |
| Crowd counting | Contoare de acces; CV local opțional | Eroare absolută și bias pe condiții de imagine |
| Summarization | Șabloane locale; LLM opțional cu referințe | Fidelitate față de surse, informații inventate |

Scor dispatch ilustrativ (după filtrarea eligibilității): `0.45 * ETA_score + 0.25 * workload_score + 0.20 * location_freshness + 0.10 * accessibility_score`. Ponderile sunt ipoteze configurabile, nu rezultate validate. Când datele lipsesc, sistemul marchează incertitudinea și cere verificare.

Pentru crowd ML, comparați modelul cu un baseline simplu și separați antrenarea/testarea cronologic pentru a evita data leakage. Performanța pe date sintetice nu demonstrează performanță într-un festival real. Agentul folosește tool-uri limitate: `classify`, `extract`, `suggest_dispatch`, `check_timeout`, `summarize`; scrierile sunt validate de un policy engine.

## 7. Model de date și sincronizare

| Entitate | Câmpuri principale |
|---|---|
| Event | id, name, schedule, configuration |
| Zone | id, event_id, geometry, capacity, type |
| StaffUser | id, event_id, roles, qualifications, status |
| Device | id, staff_id, key_id, last_seen |
| StaffLocation | staff_id, zone_id, coordinates, observed_at, accuracy |
| Channel | id, event_id, role_scope |
| Message | id, channel_id, sender_id, body, priority, created_at, expires_at |
| MessageReceipt | message_id, recipient_id, receipt_type, timestamp |
| Incident | id, category, priority, location, status, source_message_id |
| Assignment | id, incident_id, team_id, state, version |
| IncidentEvent | id, incident_id, actor_id, action, timestamp, metadata |
| CrowdObservation | zone_id, observed_at, count, source, quality |
| CrowdForecast | zone_id, target_at, estimated_count, uncertainty, model_version |
| MeshMetric | node_id, observed_at, latency, hop_count, delivery_state |
| SimulationRun | id, seed, scenario, parameters, results |

### Protocol conceptual de mesaje

`message_id`, `event_id`, `sender_id`, `recipient/channel`, `type`, `priority`, `created_at`, `expires_at`, `hop_limit`, `payload`, `key_id`, `signature/authentication_tag`. Format compact, fragmentare/reasamblare dacă este necesară, limitarea dimensiunii și a retransmisiilor. Metadatele expuse se minimizează.

### Sincronizare

- UUID-uri, scrieri idempotente, cozi persistente și deduplicare după ID.
- Jurnal append-only logic, versiuni de entități și ordonare locală; ceasurile dispozitivelor pot fi decalate.
- Nu se suprascriu silențios deciziile critice prin last-write-wins. Conflictele de alocare/rezolvare intră în review.
- Mesajele expirate nu sunt tratate ca alerte curente; istoricul rămâne disponibil conform politicii de retenție.
- Sincronizarea incrementală după reconectare, cu separarea datelor demo de cele reale.

### Interfețe API propuse (Edge Hub)

`GET /api/events/{id}/overview` · `GET /api/incidents` · `POST /api/incidents` · `POST /api/incidents/{id}/assign` · `POST /api/incidents/{id}/acknowledge` · `POST /api/incidents/{id}/status` · `GET /api/staff` · `GET /api/network/health` · `GET /api/crowd/forecasts` · `POST /api/sync/events` · `GET /api/reports/post-event`. SignalR pentru actualizări locale; toate rutele necesită autorizare adecvată. Operațiunile BLE-only nu depind de aceste rute.

## 8. Securitate, confidențialitate și siguranță

- Identitate verificată înainte de eveniment, chei per dispozitiv/eveniment și rotație/revocare; dispozitivele offline pot primi revocări cu întârziere.
- Criptografie standard prin biblioteci verificate; autentificare și integritate a pachetelor, anti-replay, rate limits; nu inventăm algoritmi criptografici.
- Role-based access control și least privilege, atât în aplicație, cât și la backend.
- Protecția stocării locale, chei în Android Keystore și minimizarea datelor medicale/persoanelor implicate.
- Locația staffului doar în scop operațional, cu transparență, acces restricționat și retenție limitată; fără urmărirea individuală a participanților în MVP.
- Datele din chat nu sunt trimise automat către un LLM extern; se aplică redactare și politici de acces când integrarea este autorizată.
- Audit, retenție configurabilă și ștergere conform cerințelor aplicabile; verificare GDPR înainte de producție.
- Human-in-the-loop, override, raportare manuală, indicatoare de incertitudine și proceduri alternative radio.
- Nicio promisiune de livrare garantată, diagnostic medical, evacuare autonomă sau contact automat cu serviciile publice de urgență.
- Testare în teren, evaluare de securitate și validare cu organizatori și responsabili de siguranță înaintea utilizării reale.

## 9. MVP și roadmap

### P0 — Must have: flux demonstrabil end-to-end

1. BLE real între telefoane Android; confirmări, retransmitere multi-hop, coadă locală.
2. Chat operațional simplificat, identitate și roluri de bază.
3. Hartă offline, raportare incident și status personal.
4. AI local de clasificare/extragere (reguli plus clasificator dacă este gata), fallback manual.
5. Smart Dispatch, confirmare umană, escaladare și cronologie.
6. Dashboard supervisor prin gateway local; audit minim și afișarea stării conexiunii.

### P1 — Competitive advantage

Rerutare vizualizată și testată, sincronizare după partiții, duplicate, Crowd Intelligence, Digital Twin 2D, rezumate AI și Post-Event Analytics.

### P2 — Wow features și producție

NFC, CV, LLM local, relee hardware, localizare avansată, multi-eveniment, optimizare complexă și integrări autorizate.

### Plan propus 48h (adaptabil la 24h)

| Interval | Rezultat |
|---|---|
| 0–4h | Spike BLE pe dispozitive reale, contracte de mesaje, design simplu |
| 4–12h | Transport, stocare locală, hartă și flux de incident |
| 12–24h | Dispatch, clasificare locală, ACK, escaladare, gateway |
| 24–34h | Integrare end-to-end, dashboard, securitate de bază și teste |
| 34–42h | P1 selectat doar dacă P0 este stabil; măsurători |
| 42–48h | Stabilizare, pitch, repetiție și demo de rezervă transparent |

**Distribuție orientativă pentru 4 persoane:** Mobile/BLE; Edge/API/sync; AI/ML/dispatch; UI/dashboard/demo. Integrarea trebuie făcută devreme, nu doar la final. Pentru 24h reduceți la fluxul unui incident, două departamente și o singură hartă; crowd și Digital Twin devin bonus.

**De amânat:** Discord complet, voce/video, iOS simultan, aplicație pentru participanți, Digital Twin 3D, autentificare NFC complexă, cloud obligatoriu, food-court recomandări ca funcție principală.

## 10. Testare și criterii de acceptare

| Test | Criteriu demonstrabil |
|---|---|
| Fără internet | Wi-Fi cu internet și datele mobile oprite; BLE rămâne activ; mesajul ajunge pe dispozitivul țintă |
| Multi-hop | A → B → C, cu verificarea că A și C nu au legătură directă în test |
| Pierdere nod | Rută alternativă reală dacă există; altfel status pending, apoi recuperare la reconectare |
| Store-and-forward | Mesaj persistat după restart și livrat când reapare o cale, fără dublarea incidentului |
| ACK vs acceptare | Interfața diferențiază recepția tehnică de acceptarea umană |
| Escaladare | Timeout configurat generează alertă supervisor și recomandare alternativă |
| Dispatch | Echipa necalificată sau ocupată este exclusă conform politicii |
| AI offline | Clasificare locală fără apel cloud; mesaj ambiguu cere review; formular manual funcțional |
| Hartă offline | Zonele și incidentele sunt vizibile fără tile-uri externe |
| Sync conflict | Alocările incompatibile sunt identificate și nu dispar silențios |
| Securitate | Pachetele neautentificate/replay sunt respinse; rolurile neautorizate nu pot aloca incidente |
| Crowd / Simulation | Date sintetice marcate, simularea nu creează alerte live |
| Accesibilitate | Informațiile critice nu depind doar de culoare; interfața rămâne utilizabilă |

### KPI de măsurat

- Delivery rate = mesaje unice confirmate / mesaje unice trimise.
- Latență end-to-end: mediană și p95 pentru mesajele livrate; raportare separată a pierderilor.
- Hop count, retry count, backlog și timpul de recuperare după pierderea nodului.
- Time to acknowledge, time to assign, time to resolve și rata escaladării.
- Precision/recall/F1 pe un set de mesaje etichetate separat; eroarea estimărilor crowd pe set temporal separat.

Nu inventați rezultate. Raportați numărul de dispozitive, condițiile radio, dimensiunea eșantionului și ce este real versus simulat. Un demo de patru telefoane nu dovedește scalabilitate la 30.000 de participanți.

## 11. Demo și pitch

### The Festival Blackout — aproximativ 4 minute

| Timp | Demonstrație |
|---|---|
| 00:00 | Festival virtual cu 30.000 de participanți (scenariu fictiv), dashboard și echipe |
| 00:30 | Oprire reală a internetului, date mobile oprite, Bluetooth activ |
| 01:00 | Voluntar raportează incident medical simulat din aplicație |
| 01:30 | AI local extrage incidentul; motorul propune o echipă calificată |
| 02:00 | Pierdere nod intermediar; demonstrație rută alternativă dacă topologia reală permite |
| 02:30 | Timeout de confirmare, escaladare către supervisor și recomandare nouă |
| 03:00 | Bonus: predicție sintetică de congestie și simulare 2D |
| 03:30 | Confirmare de rezolvare, timeline și metrici reale ale testului |
| 04:00 | Încheiere: fluxul critic a funcționat fără internet |

Pregătiți minimum trei telefoane pentru multi-hop, ideal patru pentru topologie alternativă, plus laptop local cu gateway verificat. Dacă demonstrația live eșuează, arătați loguri și o înregistrare a unui test anterior, etichetată ca atare; nu prezentați o simulare drept transmisie reală.

### Pitch scurt (EN)

> When thousands of people gather, connectivity can fail exactly when coordination matters most. SENTRA is an offline-first emergency coordination platform that lets event staff exchange critical messages, turn reports into actionable incidents, recommend qualified responders and escalate unanswered alerts — even without internet, when a local communication path exists. We combine resilient networking, local AI and operational intelligence to support safer, more coordinated events.

### Ce trebuie să rețină juriul

- AI-ul are o funcție operațională și o alternativă locală, nu este doar chatbot.
- Rețeaua este demonstrată pe dispozitive reale, nu doar desenată într-un dashboard.
- Incidentul este urmărit până la confirmare și rezolvare, nu doar transmis.
- Reziliența, impactul social și limitele sunt demonstrate onest.

## 12. Business model

**Clienți B2B:** organizatori de festivaluri, stadioane, evenimente sportive, expoziții, campusuri și alte operațiuni cu conectivitate limitată.

**Monetizare:** licență per eveniment, abonament anual pentru organizatori, module avansate, închiriere relee/gateway și servicii de configurare/training.

| Plan orientativ | Ipoteză de preț |
|---|---:|
| Small Event | 299 EUR / eveniment |
| Professional | 999 EUR / eveniment |
| Enterprise Festival | de la 2.999 EUR / eveniment |
| Hardware Relay Kit | ofertă separată |

Prețurile sunt ipoteze de pitch, nu date de piață validate. Costurile depind de personal, dispozitive, instalare, suport, infrastructură edge/cloud și cerințe de securitate. Validați disponibilitatea de plată prin interviuri cu organizatori și personal operațional înainte de a afirma economii sau ROI.

## 13. Diferențiere și riscuri

### Diferențiere propusă

Există deja soluții de mesagerie offline, monitorizare crowd și management al incidentelor (de exemplu Crowd Compass, MONICA, Everbridge și proiecte de tip BitChat). Nu presupunem unicitatea niciunei funcționalități. Avantajul de demonstrat este integrarea coerentă a comunicației locale, interpretării incidentelor, alocării personalului calificat și escaladării verificabile într-un singur flux offline-first. Analiza competitorilor și disponibilitatea brandului necesită verificare separată.

| Risc | Măsură de reducere |
|---|---|
| BLE instabil / rază insuficientă | Spike tehnic imediat; foreground; topologie mică; cozi și fallback radio |
| Dashboard dependent de internet | Hartă locală, API local, gateway fizic și LAN fără internet |
| Prea multe funcționalități | Îngheț P0, P1/P2 doar după test end-to-end |
| AI clasifică greșit | Review uman, reguli, formular manual, evaluare pe cazuri ambigue |
| Date crowd insuficiente | Simulare etichetată, baseline, afișarea incertitudinii |
| Locație veche / staff indisponibil | Timestamp, status unknown, verificarea eligibilității |
| Partiții și alocări duplicate | Versiuni, acțiuni provizorii, reconciliere umană |
| Scurgeri de date | Criptare, acces pe roluri, minimizare și retenție |
| Alerte excesive | Priorități, rate limits, reguli de escaladare și deduplicare |
| Utilizare ca unic canal de siguranță | Proceduri radio paralele, validare în teren și responsabilitate umană |

---

## Concluzie

**SENTRA = Offline Mesh Networking + Agentic AI + Intelligent Emergency Response.**

Obiectivul hackathonului este demonstrarea unui flux complet și verificabil: raportare → transport fără internet → clasificare locală → recomandare de resurse → confirmare → escaladare dacă este necesar → rezolvare → audit.

Crowd Intelligence, Digital Twin și analiza post-eveniment extind produsul, dar nu trebuie să compromită funcționarea nucleului. Specificația presupune un hackathon generalist de 24–48 de ore, Android-first, cu resurse și criterii oficiale încă necunoscute. Toate estimările, pragurile, prețurile și scenariile demonstrative trebuie validate înainte de utilizare reală.
