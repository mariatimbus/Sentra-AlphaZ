# SENTRA pentru iOS

Aplicația React existentă este împachetată cu Capacitor în `App/App.xcodeproj`.
Fișierele web sunt incluse în aplicație; nu încarcă site-ul Vercel într-un browser extern.
La pornire, iOS deschide consola cu autentificare sau acces guest. Pe web, `/` și
`/about` deschid landing page-ul, iar `/app` deschide consola.

## Pornire pe iPhone

Din `apps/web`:

```sh
npm ci
npm run ios:sync
npm run ios:open
```

În Xcode selectează targetul **App**, echipa Apple în **Signing & Capabilities**
și un iPhone. Pentru NFC, activează **Near Field Communication Tag Reading**
în profilul aplicației. Rulează cu **Run**. Proiectul include entitlements NDEF
și explicațiile pentru permisiunile NFC și locație. Distribuirea TestFlight/App Store
necesită semnarea prin contul Apple al proprietarului.

Configurarea Supabase și a hub-ului folosește `apps/web/.env` la build.
Nu include chei private/service-role. Pentru un hub live, `VITE_API_URL` trebuie
să fie o adresă HTTPS accesibilă de pe telefon; `localhost` indică telefonul însuși.
Fără hub, consola afișează simularea etichetată; guest poate scrie și lucra cu incidentele, doar în simulare.

## Funcționalitate

- Hartă, incidente, chat, roluri și autentificare reutilizate din aplicația web.
- Core NFC nativ pentru citirea și scrierea textului NDEF al brățărilor, prin
  `SentraNFCPlugin` din `App/App/AppDelegate.swift`. Codul este verificat de
  aceeași funcție Supabase ca pe web; citirea tagului nu acordă acces singură.
- Cod introdus manual dacă NFC nu este disponibil, inclusiv în simulator.
- Ajustări safe area și câmpuri de formular pentru iPhone.

WebKit nu oferă Web Bluetooth; buildul iOS folosește un plugin CoreBluetooth nativ.
NFC trebuie verificat pe iPhone fizic cu o brățară; simulatorul nu are NFC.

## Verificare build fără semnare

```sh
DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer xcodebuild \
  -project ios/App/App.xcodeproj -scheme App -configuration Debug \
  -sdk iphoneos -destination 'generic/platform=iOS' \
  -derivedDataPath /tmp/sentra-ios CODE_SIGNING_ALLOWED=NO build
```

Integrarea folosește [Capacitor](https://capacitorjs.com/docs/ios).

Verificare locală, 12 decembrie 2026: build Debug pentru iPhone/arm64, fără semnare,
reușit cu Xcode 27.2. Simulatorul local este blocat de nepotrivirea CoreSimulator
1171.7.0 / 1174.21.0. Instalarea pe telefon și citirea/scrierea unei brățări fizice
nu au fost verificate.


## Transmitere iPhone → gateway BLE → hub

În preview-ul local pentru iPhone, ID-ul `pi1` și cheia hub-ului local se încarcă
automat la prima pornire și se copiază în Keychain. Pentru alte instalări, setează
ID-ul cheii în **Tools → Transmission** și lipește cheia base64; aplicația o păstrează
în Keychain, iar câmpul se golește după salvare.
Când hub-ul răspunde prin rețea, mesajele și rapoartele pleacă direct prin HTTP.
Doar când nu răspunde, sunt semnate HMAC pe telefon și trimise prin BLE către
un gateway SENTRA din apropiere. Gateway-ul trebuie să ruleze `apps/gateway-pi`
și să aibă acces la hub prin rețea. Hub-ul trebuie să aibă aceeași cheie în
`Gateway:Keys:pi1`; hub-ul local de dezvoltare este deja configurat cu această cheie.
Păstrează aplicația deschisă în timpul scanării și trimiterii.

Pentru identitatea și canalele de chat, telefonul trebuie să se conecteze o dată
la hub. După aceea, coada salvează mesajele pe telefon și le transmite prin BLE;
`accepted` sau `queued` înseamnă că gateway-ul/hub-ul le-a preluat, nu că un om
a răspuns.

## Coada de transmitere

Rapoartele și mesajele folosesc o coadă persistentă per cont (`src/delivery.ts`).
Datele se salvează înainte de trimitere. Același ID este păstrat la reîncercare;
confirmarea gateway-ului BLE sau HTTP a hub-ului schimbă starea în „Accepted by hub”, separat de acceptarea umană.
Coada se reia la reconectare și revenirea în aplicație. iOS poate suspenda aplicația
în fundal; păstreaz-o deschisă pentru transmitere imediată. Această coadă nu este BLE mesh.

În **Tools → Transmission** vezi ce așteaptă, ce a primit hub-ul și ce a refuzat.
Alertele vechi expiră. Coada nu elimină tacit date netrimise;
refuză explicit salvarea dacă stocarea sau limita de 200 de elemente este atinsă.
Pentru chat offline, conectează-te o dată la hub pentru identitatea de personal și canale.

Un cont Supabase cu brățară trebuie să figureze și în lista de personal a evenimentului.
Pentru conturile demo deja create, `node scripts/link-demo-staff.mjs` arată lipsurile;
`--apply` le adaugă prin importul autorizat de admin, după backup-ul bazei locale.
Scriptul este limitat la cele șase conturi demo cunoscute și la hub-ul de dezvoltare local.
