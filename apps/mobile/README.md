# Mobile · R / M1

Kotlin 2.0, Jetpack Compose (Material 3), Room, Android BLE.

[Taskuri originale](../../docs/tasks/SENTRA_M1_Mobile_Mesh_Tasks.md) · [Contracte](../../shared/contracts/) · [Protocol gateway](../../shared/protocols/gateway.md) · [Colaborare](../../docs/collaboration.md)

## Stare

Implementat:

- **Chat (M1-11):** canale vizibile după rol (General, Announcements, Medical, Security, Fire/Safety, Logistics, Technical, Supervisors) și mesaje directe. Mesajele au autor, oră locală, prioritate (critical/urgent evidențiate) și status de livrare.
- **Persistență (M1-10):** Room. Mesajul e salvat ca `queued` înainte de trimitere. Deduplicarea se face după `(event_id, id)`. Un mesaj nelivrat după `expires_at` e afișat ca expirat.
- **Etapa 2, telefon → hub prin Wi-Fi:** mesajele pleacă drept envelope-uri semnate HMAC-SHA256, conform [gateway.md](../../shared/protocols/gateway.md), la `POST /api/gateway/envelopes`. Cheia stă în Android Keystore. Rezultatul hub-ului: `accepted` sau `duplicate` → „Retransmis”, `rejected` → „Eșuat”. Fără conexiune, mesajul rămâne „În coadă” și se reîncearcă la fiecare 15 s.
- **Etapa 3, telefon → gateway prin Bluetooth (implicit):** aplicația caută gateway-ul după UUID-ul serviciului, se conectează, împarte envelope-ul în cadre și așteaptă rezultatul. Rezultatul `accepted`, `duplicate` sau `queued` → „Retransmis”, `rejected` → „Eșuat”, fără gateway în apropiere → rămâne „În coadă”. Protocol: [ble-gateway.md](../../shared/protocols/ble-gateway.md). Gateway-ul e în [apps/gateway-pi](../gateway-pi/).
- **Etapa 4, primire prin gateway:** telefonul ține o conexiune BLE deschisă cu Pi-ul și primește pe loc mesajele hub-ului (consolă, alte telefoane); trimiterile merg pe aceeași conexiune. Un serviciu în prim-plan (`GatewayService`, notificarea „SENTRA activ”) o ține vie cu ecranul stins și pe baterie; la prima pornire aplicația cere excepție de la optimizarea bateriei. Build-urile debug pot avea cheia pre-încărcată: `sentra.gatewayKey=<base64>` în `local.properties`.
- **Date demo aliniate cu hub-ul (DemoSeed):** identitățile `…0301`–`…0316` și canalele `…0401`–`…0408`.

- **Coadă de trimitere (handoff H2):** coada e filtrată pe eveniment și expeditor. Reîncercările folosesc backoff 5 s → 10 s → … → max 5 min, limitat de `expires_at`, iar un mesaj nu e trimis de două ori în paralel. Statusul doar avansează (queued → relayed → delivered → read; expired și failed sunt finale). Mesajele în așteptare se reiau imediat după restart. Același ID primit cu alt conținut e semnalat ca conflict, iar originalul rămâne. Mesajele încheiate se șterg după 7 zile; cele în așteptare nu se șterg niciodată. Baza Room e la v2, cu migrare automată din v1.
- **Rezultate (handoff H3):** loturi de cel mult 200 de envelope-uri, potrivite după `message_id`. Respingerile legate de conținut (`expired`, `bad_body`, `unknown_channel`…) sunt definitive → „Eșuat”. Cele legate de configurare sau ceas (`bad_authentication_tag`, `unknown_key`, `created_in_the_future`) și HTTP 408/429/5xx se reîncearcă. Un 4xx pe un lot se retrimite envelope cu envelope.

Statusuri afișate (cele patru fapte sunt ținute separat):

| Status | Înseamnă |
|---|---|
| În coadă | Salvat pe telefon, încă netrimis (cu ora următoarei încercări) |
| Retransmis | Predat gateway-ului, care încă nu l-a dus la hub |
| Primit de hub | Hub-ul a răspuns `accepted`/`duplicate` |
| Livrat / Citit | Doar la ACK de la destinatar (încă neimplementat) |
| Eșuat (motiv) / Expirat | Final |

- **SOS și raportare (H4):** butonul roșu SOS (două atingeri) și ecranul „Raportează”. Sunt salvate pe telefon înainte de trimitere, iar starea afișată e reală.
- **Incidentele mele (H5):** asignările vin de la hub prin gateway (BLE) sau direct prin Wi-Fi, **semnate de hub și verificate pe telefon** cu cheia lui publică. La o asignare nouă apare o notificare cu vibrație. Accept / Refuz (cu motiv) pleacă înapoi ca `incident_ack`, prin aceeași coadă. Starea incidentului (de la hub) e ținută separat de starea deciziei mele (pe drum / ajunsă / respinsă).
- **Hartă offline:** zonele evenimentului (din `demo-zones.json`), pinii incidentelor deschise asignate mie, zoom și deplasare. Nu cere internet.

Neimplementat încă: marcarea „în lucru” / „rezolvat” din telefon (nu există încă în contract, de cerut la M2), ACK de livrare pentru mesaje directe, relay între telefoane (H1), identitate provizionată (H3, cu M2). Deschis cu echipa: trafic HTTP necriptat permis pentru toată aplicația, cheie legată de expeditor, vocabularul stărilor.

## Cheia gateway-ului (echipă)

Repo privat: cheia de test a gateway-ului e aici ca să o găsiți ușor. Nu faceți repo-ul public cu ea înăuntru; dacă ajunge undeva public, generați o cheie nouă pe hub și pe Pi.

- ID cheie: `pi1`
- Cheie (HMAC, base64): `ZI7lTOqPpehsFWPUPfmnWqKRQKhrOvF5Ns1CLwvS8n8=`

Folosire:
- **Build cu cheia inclusă** (colegii instalează și merge direct): în `apps/mobile/local.properties` adaugă `sentra.gatewayKey=ZI7lTOqPpehsFWPUPfmnWqKRQKhrOvF5Ns1CLwvS8n8=`, apoi construiește APK-ul.
- **Pe un telefon deja instalat:** butonul de rețea din bara de sus → Setări → Bluetooth prin gateway → ID `pi1`, lipește cheia → Salvează.
- Hub-ul o are ca `Gateway__Keys__pi1`, iar Pi-ul o primește cu `--key` (fișierul `gateway.key`).

Un APK semnat de alt laptop nu se poate instala peste aplicația existentă (alt certificat de debug): dezinstalează întâi.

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
