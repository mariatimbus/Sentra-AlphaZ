# Ce se poate lucra individual și unde colaborăm

Structura cerută: R = Mobile/M1, M = Backend/M2, S = AI/M3, A = Web/M4. Inițialele nu sunt username-uri GitHub și nu acordă acces automat.

| Componentă | Individual după stabilirea contractelor | Puncte de colaborare |
|---|---|---|
| R · M1 | BLE discovery, advertising, relay, coadă persistentă, deduplicare, interfață mobilă și hartă locală | Cu M: gateway, idempotency, sincronizare; cu A: locații și statusuri de livrare |
| M · M2 | SQLite, entități, autorizare, lifecycle, timere și audit | Cu R: transport; cu S: inferență și dispatch; cu A: REST și SignalR |
| S · M3 | Date sintetice, clasificare locală, extracție, filtre de eligibilitate și explicații | Cu M: request/response, timeout și fallback; cu A: AI, crowd și simulare |
| A · M4 | Layout, hartă offline, incidente, timeline, loading/empty/error folosind mock-uri | Cu M: API și realtime; cu R: telemetrie; cu S: propuneri, incertitudine și simulare |

## Ordinea integrării

1. Împreună: revizuirea contractelor v0.1, UUID, UTC, coordonate, statusuri și ACK tehnic vs. acceptare umană. Documentați schimbările în `integration-decisions.md`.
2. Individual: fiecare folosește `shared/mocks/`, fără a aștepta aplicațiile celorlalți.
3. R + M: un incident ajunge de la telefonul gateway la hub, o singură dată.
4. M + S: analiza și dispatch întorc propuneri; timeout-ul păstrează fluxul manual.
5. M + A: lista REST și evenimentele SignalR reflectă aceeași versiune; reconectarea reîncarcă starea.
6. Toți: test fizic fără internet, ACK separat de acceptare, escaladare, rezolvare umană și audit.

P0 înainte de P1/P2. Crowd și Digital Twin rămân bonus până când fluxul critic funcționează. Niciun task din documentele originale nu este marcat finalizat prin simpla creare a repository-ului.
