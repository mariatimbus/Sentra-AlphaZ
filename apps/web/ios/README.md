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
Fără hub, consola afișează simularea etichetată; guest rămâne doar pentru citire.

## Funcționalitate

- Hartă, incidente, chat, roluri și autentificare reutilizate din aplicația web.
- Core NFC nativ pentru citirea și scrierea textului NDEF al brățărilor, prin
  `SentraNFCPlugin` din `App/App/AppDelegate.swift`. Codul este verificat de
  aceeași funcție Supabase ca pe web; citirea tagului nu acordă acces singură.
- Cod introdus manual dacă NFC nu este disponibil, inclusiv în simulator.
- Ajustări safe area și câmpuri de formular pentru iPhone.

Acest client nu implementează transportul Bluetooth mesh, coada Room sau serviciul
de fundal din aplicația Android din `apps/mobile`. WebKit nu oferă Web Bluetooth.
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
