# Web Command Center · A / M4

React 19 + TypeScript + Vite 8 + three.js (@react-three/fiber, drei, postprocessing). Node 22.

[Taskuri originale](../../docs/tasks/SENTRA_M4_Frontend_Product_Tasks.md) · [Contracte](../../shared/contracts/) · [Colaborare](../../docs/collaboration.md)

## Pornire

```bash
cd apps/web
npm install
npm run dev        # http://localhost:5173
npm test           # vitest: dispatch, alerte, escaladare, hub deconectat
npm run build      # dist/ servit local de Edge Hub, fără internet
```

Fonturile (Anton, Montserrat, JetBrains Mono) sunt în `public/fonts/`; bundle-ul nu folosește CDN. După `npm install`, aplicația rulează complet offline.

## Ce există

- Hartă 3D a festivalului Beach, Please! (Nibiru, Costinești): harta oficială FESTIVAL MAP retrasată în 3D la detaliu (`src/data/layout.ts`, coordonate în pixeli ai hărții oficiale), văzută implicit exact din unghiul ei izometric; geometria e un singur mesh colorat plat (`src/map/geo.ts`). Peste ea: incidente, staff, aglomerare (strat oprit implicit), rețea mesh, arc de dispatch.
- Explorare (lupa din colțul hărții): ~110 locuri din legenda hărții oficiale (`src/data/pois.ts`, toate poziții estimate, ±10 m), căutare, filtre pe categorii, rută pe alei cu distanță și timp (`src/data/nav.ts`). Moduri cameră: Drone, Map (ortografic, de sus), Walk (persoana întâi, WASD, coliziuni cu clădirile din `src/data/solids.ts`), Tour. Minimap și buton pentru harta oficială originală.
- Alert Center (alertele critice/urgente rămân până la Ack, filtrele nu le ascund; escaladare automată după 3 min), coadă incidente, detaliu cu AI Commander (incertitudine, câmpuri lipsă, review uman), dispatch cu motive și excluderi, override manual, escaladare, rezolvare confirmată, timeline (livrare / AI / supervisor / teren / sistem), raportare manuală.
- Stare rețea: hub online / date vechi / hub deconectat (blochează asignarea cu mesaj de recuperare).
- Admin → **Insights** (doar în modul live, citește jurnalul de audit al backend-ului): statistici post-eveniment (M4-19: timpi de răspuns median/P90, escaladări, override-uri, ce date lipsesc) și **Black box** (M4-20: fiecare schimbare a unui incident, cine a făcut-o și starea exactă a incidentului după fiecare pas, prin `/replay`).
- Admin → **What-if** (M4-18, digital twin): o copie privată a situației de acum, pe o hartă separată cu ramă punctată magenta și eticheta WHAT-IF. Aplici scenarii (aglomerație +X% într-o zonă, N responderi indisponibili, incident nou) și compari „Now / What-if”: zone peste 90% din capacitate, incidente pe care nu le poate prelua nimeni, timpul median până la incident, responderi disponibili. Nimic nu ajunge în store-ul echipei sau la server (`src/twin.ts`, testat în `twin.test.ts`). Fără prognoze de la serviciul AI, aglomerația de pornire e sintetică și scrie asta.
- Admin → **Insights → Export** (M4-22, merge și în demo): descarcă un raport JSON și un CSV cu incidentele. Raportul conține SHA-256 al propriului conținut și al CSV-ului, iar **Verify a report** recalculează amprentele: orice fișier modificat e respins. Datele demo sunt marcate `"data_source": "simulation"` (`src/report.ts`, testat în `report.test.ts`; SHA-256 propriu, pentru că `crypto.subtle` lipsește pe `http://<ip-lan>`).
- **Landing page** la `/` (și `/about`), consola la `/app` (M4-22): ce e SENTRA, cum ajunge un raport la supervizor, ce face AI-ul și ce nu, ce a fost testat și ce nu. Publică, fără login; are link din ecranul de autentificare și nu încarcă consola.
- **Guest mode**: „Look around as a guest” pe ecranul de login. Fără cont, numai pe date simulate: poți scrie mesaje, raporta și lucra cu incidentele, dar totul rămâne în browserul tău (nu se conectează la backend și nu citește din Supabase). Wristbands și Transmission cer cont.
- **Deploy (Vercel)**: https://sentra-command-center.vercel.app, proiectul `sentra-command-center`. Din `apps/web`: `npx vercel deploy --prod`. Pe Vercel sunt setate doar `VITE_SUPABASE_URL` și cheia publică `VITE_SUPABASE_ANON_KEY`; `VITE_API_URL` lipsește, deci site-ul public rulează pe simulare.
- Admin → People → **Import staff from CSV** (M4-21, doar live): adaugă sau actualizează staff; emailul leagă contul Supabase al persoanei la primul login, ceea ce îi dă acces la eveniment.

## Date

Două moduri, alese de `VITE_API_URL` din `.env`:

- **Live** (`VITE_API_URL=http://localhost:5080`, sau IP-ul laptopului cu backend-ul când deschizi de pe telefon): `src/live.ts` încarcă evenimentul, incidentele, staff-ul, canalele și mesajele din `backend/` (M4-13), primește schimbările prin SignalR `/hubs/operations` (M4-15) și trimite acțiunile (repartizare, stare, raport nou, mesaj) prin REST, cu `expected_version`. Erorile serverului (de ex. conflict de versiune) apar în panoul incidentului. Mesajele trimise fără conexiune rămân „queued” și pleacă la reconectare. Simularea e oprită.
- **Simulare** (`VITE_API_URL` gol): `src/data/seed.ts` generează date sintetice conforme cu `shared/contracts/`; `src/store.ts` conține motorul de simulare (mișcarea staffului, aglomerație, rapoarte noi).

În ambele moduri ranking-ul de dispatch afișat e regula locală din `store.ts`; backend-ul verifică oricum repartizarea (disponibil, poziție recentă, liber).

Paleta vine de pe beach-please.ro; fontul lor de display („gravity”) este licențiat, așa că folosim Anton ca înlocuitor liber.

## Fotografie → incident

Formularul **Report incident** acceptă fotografii pentru clasificare locală cu CLIP și estomparea fețelor cu MediaPipe. Completează automat tipul, prioritatea și descrierea când rezultatul este suficient de clar; staff-ul verifică și corectează înainte de creare. Fotografia nu este încărcată pe server. Vezi [fluxul, modelele și limitele de protecție a datelor](../../docs/photo-incidents.md).

## Client iOS

Clientul pentru iPhone este în [ios/README.md](ios/README.md). Rulează `npm run ios:sync` și `npm run ios:open` pentru Xcode.

[Demo cu două telefoane](../../docs/demo/README.md): `npm run demo:record`, cu serverul preview pornit și ffmpeg instalat. Verificarea rutelor și a interfeței de telefon: `npm run test:e2e`.

### iPhone development updates

Run `npm run ios:sync` after web changes. This builds the current app, includes the photo/AI runtime assets, and copies everything into the iOS project. For a local hub, the command replaces localhost with the Mac LAN address for iOS only. Keep the phone and Mac on the same network and keep the backend running. Set `VITE_IOS_API_URL` to use a specific LAN or HTTPS hub instead.

The iOS project includes camera, photo, location and local-network usage descriptions. Personal-team preview builds must omit NFC entitlements and set the `SentraNFCEnabled` Info.plist Boolean to false in their temporary build copy; scanning is then hidden and manually entered wristband codes remain available. Release builds retain the NFC entitlement.
