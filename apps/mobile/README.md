# Mobile · R / M1

Kotlin 2.0, Jetpack Compose (Material 3), Room. Mai târziu: Android BLE.

[Taskuri originale](../../docs/tasks/SENTRA_M1_Mobile_Mesh_Tasks.md) · [Contracte](../../shared/contracts/) · [Colaborare](../../docs/collaboration.md)

## Stare

Implementat acum (M1-11, cu bazele pentru M1-10):

- Lista de conversații: canalele vizibile după rol (General, Medical, Security, Fire/Safety, Logistics, Technical, Supervisors) și mesajele directe.
- Ecranul de chat: autor, oră locală, prioritate (critical/urgent evidențiate) și status de livrare pentru mesajele proprii.
- Persistență Room. Mesajul este salvat ca `queued` înainte de trimitere. Deduplicarea se face după `(event_id, id)`. Un mesaj nelivrat după `expires_at` este afișat ca expirat.
- `MessageTransport` este punctul de conectare pentru BLE. Implementarea implicită, `NoPathTransport`, nu pretinde nicio livrare: fără BLE, mesajele rămân „În coadă”.

Neimplementat încă: BLE (M1-02…M1-08), ACK, SOS, permisiuni, autentificarea mesajelor. Identitatea este fixă: `Demo responder (synthetic)`, rol `medical_responder`. Toate datele sunt sintetice și marcate `SIMULARE`.

## Versiuni

| | |
|---|---|
| compileSdk / targetSdk | 35 |
| minSdk | 26 (Android 8.0) |
| AGP / Gradle | 8.7.3 / 8.11.1 |
| Kotlin | 2.0.21 |
| JDK | 17+ |

## Pornire

Din Android Studio: deschide folderul `apps/mobile/`; Gradle se sincronizează automat. Apoi Run pe un telefon fizic.

Din linia de comandă, cu Android SDK instalat și `ANDROID_HOME` setat (sau `sdk.dir` în `local.properties`):

```bash
./gradlew :app:assembleDebug
./gradlew :app:testDebugUnitTest
```
