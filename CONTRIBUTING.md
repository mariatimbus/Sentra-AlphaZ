# Colaborare

1. Pleacă din `develop` și lucrează pe branch-ul componentei proprii, ori un sub-branch `feature/<componenta>-<task>`.
2. Modifică în principal directorul propriu. Pentru `shared/`, descrie compatibilitatea și discută PR-ul cu consumatorii contractului.
3. Actualizează branch-ul cu `origin/develop` înainte de PR. Nu folosi force push pe branch-uri comune.
4. Deschide PR către `develop`: task ID, comportament, verificare și limitări. Un coleg verifică schimbările de integrare.
5. Backend coordonează integrarea; verificarea comună urmează fluxul incident → gateway → AI → dashboard → acceptare → rezolvare/escaladare.
6. Promovarea `develop` → `main` se face prin PR după verificarea fluxului demonstrabil.

Convenții: UUID, snake_case în JSON, UTC cu sufix Z, versiune explicită pentru modificări concurente. Nu comite secrete, baze de date locale sau date personale reale.

Taskurile din `docs/tasks/` sunt backlogul de referință. Bifează un task doar când criteriul său de acceptare a fost verificat; precizează simulările.

Politicile de review descrise aici sunt convenții de echipă. Protecțiile GitHub nu sunt implicite; starea lor este documentată în `docs/github-setup.md`.
