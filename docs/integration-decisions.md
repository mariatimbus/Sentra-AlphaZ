# Contracte v0.1 — propuneri pentru echipă

Structura directoarelor urmează mesajul utilizatorului. Documentele originale sunt păstrate nemodificate în `docs/`; căile lor `mobile/` și `frontend/` se citesc ca `apps/mobile/` și `apps/web/`.

Propuneri inițiale incluse în setup:

- JSON snake_case; UUID; timestampuri UTC terminate în Z. Coordonate WGS84 în grade, precizie în metri; necunoscut = null. Prospețimea se evaluează din observed_at.
- Stări incident: reported, reviewed, assigned, acknowledged, in_progress, escalated, resolved, cancelled. Backend validează tranzițiile și drepturile; schema enum nu implementează state machine. Redeschidere: resolved → reviewed, cu audit.
- Mesajele au exact un destinatar direct sau canal. Receipt tehnic nu schimbă statusul incidentului. `delivered` cere ACK de la destinație, nu doar de la relay.
- Versiuni începând de la 1; scrieri cu expected_version. Conflictele critice produc 409 și review. UUID-ul cererii este cheia de idempotency; aceeași cheie cu alt payload produce conflict.
- API inițial: subset P0, nu întregul produs. Autorizare bearer și verificare event_id la fiecare resursă. Lista completă a rolurilor, emiterea tokenurilor și sesiunea offline rămân de proiectat de M2.
- Serviciul AI separat urmează taskurile M3; specificația permite și inferență integrată. Echipa poate schimba această alegere înainte de implementare.

## De stabilit împreună înainte de implementare

- Versiuni Android/.NET/Node/Python și porturi LAN definitive.
- Graful complet al tranzițiilor, permisiuni, timere și politica de date stale.
- Gateway/sync envelope, paginare/cursor și ordonare după reconectare; aceste API-uri nu sunt încă specificate în OpenAPI.
- Format binar BLE, fragmentare, limite de payload/hop-uri/retry, ACK pentru canale, chei și bibliotecă criptografică. Documentul mesh este semantic, nu wire protocol final.
- API-uri suplimentare: autentificare, overview, canale, network health, rapoarte, management evenimente; de adăugat de proprietarii componentelor.

Schimbările de contract se fac prin PR împreună cu mock-uri și validare, apoi se actualizează consumatorii.

## Implemented in `backend/` v0.1 (proposal; to review with the team)

- **State machine:** `backend/README.md`. Only an authorised supervisor (`app_role=admin`) can resolve or cancel. The escalation engine escalates and never resolves.
- **Auth:** Supabase access tokens, with the role in the `app_role` claim (hook in `apps/web/supabase/schema.sql`). An account becomes staff in an event through its email.
- **Idempotency:** `request_id` on assign, acknowledge and status. The incident and message ids serve as dedupe keys on create. Optimistic versions answer 409 `version_conflict`.
- **Gateway → hub:** `shared/protocols/gateway.md`. HMAC-SHA256 per envelope and per device key. Dedupe on (event_id, message_id). `delivered` only on the recipient's ACK.
- **AI:** 3 s timeout. If it fails, the dispatch proposal comes from local rules (header `X-Sentra-Dispatch-Source`). Analyses are proposals only (`requires_human_review: true` is mandatory).
