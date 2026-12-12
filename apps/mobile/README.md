# Mobile · R / M1

Kotlin 2.0, Jetpack Compose (Material 3), Room, Android BLE.

[Taskuri originale](../../docs/tasks/SENTRA_M1_Mobile_Mesh_Tasks.md) · [Contracte](../../shared/contracts/) · [Protocol gateway](../../shared/protocols/gateway.md) · [Colaborare](../../docs/collaboration.md)

## Stare

Implementat:

- **Chat (M1-11):** canale vizibile după rol (General, Announcements, Medical, Security, Fire/Safety, Logistics, Technical, Supervisors) și mesaje directe. Mesajele au autor, oră locală, prioritate (critical/urgent evidențiate) și status de livrare.
- **Persistență (M1-10):** Room. Mesajul e salvat ca `queued` înainte de trimitere. Deduplicarea se face după `(event_id, id)`. Un mesaj nelivrat după `expires_at` e afișat ca expirat.
- **Etapa 2, telefon → hub prin Wi-Fi:** mesajele pleacă drept envelope-uri semnate HMAC-SHA256, conform [gateway.md](../../shared/protocols/gateway.md), la `POST /api/gateway/envelopes`. Cheia stă în Android Keystore. Rezultatul hub-ului: `accepted` sau `duplicate` → „Retransmis”, `rejected` → „Eșuat”. Fără conexiune, mesajul rămâne „În coadă” și se reîncearcă la fiecare 15 s.
- **Etapa 3, telefon → gateway prin Bluetooth (implicit):** aplicația caută gateway-ul după UUID-ul serviciului, se conectează, împarte envelope-ul în cadre și așteaptă rezultatul. Rezultatul `accepted`, `duplicate` sau `queued` → „Retransmis”, `rejected` → „Eșuat”, fără gateway în apropiere → rămâne „În coadă”. Protocol: [ble-gateway.md](../../shared/protocols/ble-gateway.md). Gateway-ul e în [apps/gateway-pi](../gateway-pi/).
- **Date demo aliniate cu hub-ul (DemoSeed):** identitățile `…0301`–`…0316` și canalele `…0401`–`…0408`.

Neimplementat încă: ACK de la destinatar, SOS, primirea mesajelor de la hub, relay între telefoane (M1-05).

## Versiuni

| | |
|---|---|
| compileSdk / targetSdk | 35 |
| minSdk | 26 (Android 8.0) |
| AGP / Gradle | 8.7.3 / 8.11.1 |
| Kotlin | 2.0.21 |
| JDK pentru Gradle | 17–21 (nu 25) |

## Pornire

Din Android Studio: deschide folderul `apps/mobile/`; Gradle se sincronizează automat. Apoi Run pe un telefon fizic.

Din linia de comandă, cu Android SDK instalat și `ANDROID_HOME` setat (sau `sdk.dir` în `local.properties`):

```bash
./gradlew :app:assembleDebug
./gradlew :app:testDebugUnitTest
```

## Test cu telefonul prin Bluetooth (etapa 3)

1. Pornește hub-ul pe laptop: `apps\mobile\scripts\run-hub-for-phone.ps1`. Notează cheia afișată.
2. Pornește gateway-ul pe Raspberry Pi sau pe laptop: vezi [apps/gateway-pi](../gateway-pi/README.md). Trebuie să scrie `advertising 'SENTRA-GW'`.
3. Pe telefon, cu Bluetooth pornit, în aplicație: ⚙ → **Bluetooth prin gateway** → **Permite Bluetooth** → completează ID cheie `pi1` și cheia → **Salvează**.
4. Trimite un mesaj în `# Medical`, stând la câțiva metri de gateway. În terminalul gateway-ului apare `accepted message …`, iar pe telefon statusul devine **Retransmis**.
5. Oprește hub-ul și mai trimite un mesaj: gateway-ul răspunde `queued`. Pornește hub-ul la loc: în maxim 10 s gateway-ul scrie `delivered 1 queued envelope(s)`.

| Ce vezi în Setări | Cauză |
|---|---|
| `niciun gateway SENTRA în apropiere` | Gateway-ul nu rulează, e prea departe sau Bluetooth-ul lui e oprit |
| `lipsesc permisiunile Bluetooth` | Apasă **Permite Bluetooth** în Setări |
| `Bluetooth este oprit` | Pornește Bluetooth-ul pe telefon |
| `SENTRA-GW: rejected (bad_authentication_tag)` | Cheia din telefon diferă de cea a hub-ului |

## Test cu telefonul (etapa 2: Wi-Fi, fără gateway)

Telefonul și laptopul trebuie să fie **în aceeași rețea Wi-Fi**. Hub-ul rulează pe Windows, nu în WSL: telefonul nu vede rețeaua internă WSL.

1. Pe laptop, pornește hub-ul (cere .NET 10 SDK):
   ```powershell
   powershell -ExecutionPolicy Bypass -File apps\mobile\scripts\run-hub-for-phone.ps1
   ```
   Scriptul afișează **Adresa hub**, **ID cheie** și **Cheie**. Dacă apare Windows Firewall, permite accesul pe rețele private.
2. Instalează aplicația pe telefon: Run ▶ din Android Studio, cu USB debugging activat.
3. În aplicație: rotița din dreapta sus → **Wi-Fi direct la hub**. Completează adresa, ID-ul cheii și cheia, apoi **Salvează** și **Testează conexiunea**. Trebuie să apară `Hub accesibil: HTTP 200`.
4. Deschide `# Medical` și trimite un mesaj. Statusul devine **Retransmis**, adică hub-ul l-a acceptat. În Setări, la „Ultimul răspuns de la hub”, vezi `accepted`.
5. Verifică pe hub: consola web sau `sim.py monitor` (branch-ul `feature/local-simulation`).

Probleme frecvente:

| Ce vezi | Cauză |
|---|---|
| `hub inaccesibil` | Altă rețea Wi-Fi, firewall-ul blochează portul 5080 sau adresa e greșită |
| `rejected (bad_authentication_tag)` | Cheia din aplicație nu e cea afișată de script |
| `rejected (unknown_sender)` / `unknown_channel` | Baza hub-ului e veche: șterge `%LOCALAPPDATA%\sentra-hub\sentra-sim.db` și repornește |
| `rejected (expired)` / `created_in_the_future` | Ceasul telefonului e decalat față de laptop cu peste 5 minute |
