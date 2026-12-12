# AI engine · S / M3

Serviciu local FastAPI care întoarce **propuneri** pentru analiza mesajelor și dispatch. Nu păstrează stare, nu alocă pe nimeni și nu modifică incidente.

[Taskuri originale](../docs/tasks/SENTRA_M3_AI_ML_Tasks.md) · [Contracte](../shared/contracts/) · [API](../shared/api/ai.openapi.yaml) · [Colaborare](../docs/collaboration.md)

**Stadiu (M3.10, închis ca cercetare):** `/analyze` rulează pe regulile deterministe `rules-0.3` pentru română, engleză și mesaje mixte. Experimentele de clasificare [clasică](reports/v2/findings.md), [cu embeddings](reports/embedding/findings.md) și [compozițională `rules-0.4`](reports/rules/m3_10_b2.md) au fost respinse. Criteriile E1–E8 nu sunt îndeplinite; M3-03 și M3-04 rămân parțiale și neacceptate. ACCEPT rămâne înghețat și nefolosit. [Închidere M3.10, datorie tehnică și predare către M2/M4](reports/rules/m3_10_closure.md).

> **Cerință deschisă pentru M2 și M4:** păstrați mesajul original și accesul personalului autorizat la el inclusiv la `is_incident: false`, categorie necunoscută, timeout sau eroare AI. Raportarea manuală și SOS trebuie să funcționeze independent de analiză. Confirmați aceste fluxuri printr-un test de integrare.

## Instalare

Dezvoltat cu Python 3.13.7 pe Windows. Instalarea necesită internet o singură dată; rularea nu.

```powershell
Set-Location .\ai-engine  # din rădăcina sursei primite
py -3.13 -m venv .venv   # doar dacă .venv nu există
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt -c constraints-win-py313.txt
.\.venv\Scripts\python.exe -B verify_handoff.py
```

`requirements.txt` conține dependențele declarate de rulare, iar `requirements-dev.txt` adaugă testele. [Constrângerile Windows/Python 3.13](constraints-win-py313.txt) rețin versiunile tranzitive rezolvate în mediul curat de verificare. [Ghidul de predare](HANDOFF.md) descrie inventarul propus, testarea și excluderea datelor și modelelor locale.

## Pornirea pilotului local

Rulați în sesiunea PowerShell dedicată serviciului. Folosiți tokenul furnizat de echipă și UUID-urile aprobate pentru pilot.

```powershell
# Rulați din directorul ai-engine, după instalarea de mai sus.
$env:SENTRA_AI_TOKEN = [System.Net.NetworkCredential]::new('', (Read-Host 'Deployment bearer token' -AsSecureString)).Password
$env:SENTRA_AI_EVENT_IDS = Read-Host 'Approved event UUIDs, comma-separated'
$env:SENTRA_AI_PILOT = "1"
$env:SENTRA_AI_HOST = "127.0.0.1"
$env:SENTRA_AI_PORT = "8010"
$env:SENTRA_AI_MODE = "rules"
$env:SENTRA_AI_MAX_BODY_BYTES = "131072"
$env:SENTRA_AI_MAX_RESPONDERS = "128"
$env:SENTRA_AI_MAX_IN_FLIGHT = "4"
$env:SENTRA_AI_BODY_TIMEOUT_S = "5"
.\.venv\Scripts\python.exe -B -m sentra_ai
```

Din altă sesiune, verificați `Invoke-RestMethod http://127.0.0.1:8010/health` și așteptați `mode=rules`, `model_version=rules-0.3`. Opriți serviciul cu Ctrl+C în sesiunea dedicată. Testele in-process nu necesită un serviciu pornit.

| Variabilă | Implicit | Rol |
|---|---|---|
| `SENTRA_AI_PILOT` | `0` | `0` pentru dezvoltare, `1` pentru pilot strict. Pilotul cere host și port explicite, token, cel puțin un UUID aprobat și modul `rules`. |
| `SENTRA_AI_TOKEN` | obligatoriu | Token bearer nevid, caractere ASCII vizibile fără spații. |
| `SENTRA_AI_HOST` | `127.0.0.1` | Pilotul acceptă numai `127.0.0.1`. O topologie între mașini necesită o decizie separată de transport și autorizare. |
| `SENTRA_AI_PORT` | `8010` | Întreg de la 1 la 65535 în dezvoltare. Pilotul acceptă numai `8010`. |
| `SENTRA_AI_EVENT_IDS` | fără restricție doar dacă lipsește în dezvoltare | UUID-uri separate prin virgulă. O listă furnizată dar goală oprește pornirea. Alte evenimente primesc 403. |
| `SENTRA_AI_MODE` | `rules` | `rules` pornește fără model. În afara pilotului, `auto` păstrează verificările de acceptare și aprobare. |
| `SENTRA_AI_MAX_BODY_BYTES` | `131072` | Întreg de la 1024 la 1048576. Limita în octeți pentru corpul fiecărui POST. |
| `SENTRA_AI_MAX_RESPONDERS` | `128` | Întreg de la 1 la 512. Limita se aplică listei `staff` validate la dispatch. Listele goale sunt valide. |
| `SENTRA_AI_MAX_IN_FLIGHT` | `4` | Întreg de la 1 la 16. Limita de POST-uri admise simultan per proces, fără coadă de admitere. |
| `SENTRA_AI_BODY_TIMEOUT_S` | `5` | Întreg de la 1 la 30. Termen total de recepție după admitere, măsurat monoton. |

## API pentru M2

| Rută | Autentificare | Rezultat |
|---|---|---|
| `GET /health` | nu | `{"status":"ok","mode":"rules"|"ml","model_version":…}`; nu face parte din contractul comun |
| `POST /analyze` | bearer | conform `ai-analysis.schema.json` |
| `POST /dispatch` | bearer | conform schemei `Dispatch` |

Erorile aplicației au forma `{code, message}`. Rămân valabile 400 (cerere invalidă), 401, 403, 404, 405 și 500. Documentația interactivă este dezactivată. Codul 409 din contract rămâne nefolosit.

Pentru POST, autentificarea precede admiterea și citirea corpului. Un `Content-Length` invalid sau diferit de corpul livrat produce 400 dacă cererea ajunge la aplicație. Aplicația numără și octeții primiți efectiv, inclusiv în cereri chunked, și oprește acumularea la depășirea limitei. Urmează parsarea și validarea schemei, verificarea evenimentului și, pentru dispatch, verificarea numărului de persoane înainte de filtrare sau ordonare.

- **408 `body_timeout`** dacă recepția depășește termenul.
- **413 `body_too_large`** dacă lungimea declarată sau corpul efectiv depășește limita.
- **413 `too_many_responders`** dacă lista validată depășește limita. Lista nu este trunchiată.
- **503 `service_busy`** imediat dacă toate locurile de execuție sunt ocupate. Health rămâne disponibil separat de admitere.

Limitele sunt provizorii. Un fixture cu 128 de respondenți și poziții a avut 51.661 octeți, iar un mesaj de 2.000 de caractere Unicode escapate a avut 24.358 octeți. 128 KiB oferă marjă pentru metadate. Patru locuri limitează munca simultană într-un singur proces. Cele cinci secunde limitează recepția, independent de timpul de calcul. Codurile noi și URL-ul efectiv al pilotului trebuie reconciliate cu OpenAPI de echipă. Configurația invalidă oprește pornirea cu o eroare locală, fără răspuns HTTP.

Anularea apelantului după recepție lasă locul ocupat până se termină lucrul sincron. Nu există un termen dur de execuție pentru calcul. La ingress trebuie limitate conexiunile, antetele, ritmul, dimensiunea corpului și timpul total de transport. Unele erori de transport pot apărea înainte de aplicație și pot avea altă formă. M2 trebuie să trateze 408, 413, 503 și lipsa răspunsului, fără reluări imediate automate. Termenul M2 de două secunde este provizoriu și se verifică prin integrare.

M2/M4 păstrează vizibilitatea tuturor mesajelor și fluxul manual de raportare și SOS când serviciul este ocupat, lent sau indisponibil. Regulile ratează circa 70% dintre incidentele DEV sintetice. `is_incident: false` înseamnă „nesemnalat”. Consultați [predarea M3.10](reports/rules/m3_10_closure.md#4-integration-handoff) și [remedierea M3.11-B2](reports/m3_11_b2.md).

## Date și model

Comenzile de cercetare de mai jos documentează mediul de dezvoltare original. Predarea de cod nu include seturile locale, modelele sau toate utilitarele istorice.

```powershell
.\.venv\Scripts\python.exe -m sentra_ai.training.generate --version v1   # verifică V1 (nu îl rescrie)
.\.venv\Scripts\python.exe -m sentra_ai.training.train                   # DEV + TUNE -> models/, reports/v2/
.\.venv\Scripts\python.exe -m sentra_ai.training.train --check-reproducibility
.\.venv\Scripts\python.exe -m sentra_ai.training.accept                  # o singură dată, doar după ambele criterii
.\.venv\Scripts\python.exe -m sentra_ai.training.evaluate                # reports/v2/evaluation.*
```

`generate --version v2` a fost rulat o singură dată: a scris partițiile și a înghețat ACCEPT, iar acum refuză să mai scrie. Fără apeluri de rețea. Date și etichete: [data/v2/labeling_guide_v2.md](data/v2/labeling_guide_v2.md). Dovezile M3.2-A sunt păstrate neschimbate în `data/v1/` și `reports/v1/`.

- **Separarea datelor:** DEV pentru alegerea modelului și calibrare, TUNE pentru praguri, ACCEPT o singură dată pentru criteriul final. Antrenarea nu deschide ACCEPT.
- **Verificarea modelului la încărcare:** se încarcă doar din `models/`. Se verifică manifestul (schema 2), versiunile, hash-ul codului de decizie și SHA-256, apoi **se recalculează E1–E8 din numărători** și se cere starea ACCEPT `consumed` pentru același model. Un câmp `gate_passed` nu e citit niciodată.
- **Hash-urile:** fișierele joblib sunt pickle. Hash-ul arată că fișierul nu s-a modificat, **nu** că este de încredere.
- **Identitatea candidatului:** un singur digest acoperă artefactul, encoderul, pragurile, politica de fuziune, versiunile și hash-urile partițiilor. Dovezile de acceptare și aprobarea de activare trebuie să-l poarte.
- **Acceptare:** se revendică atomic (`data/v2/acceptance_claim.json`, nu se șterge), deci nu poate fi rulată de două ori. Evaluarea generală doar afișează raportul salvat.
- **Fallback:** dacă ceva lipsește sau nu se potrivește, serviciul pornește pe reguli și spune de ce în log.

### Politica modului ML

Se aplică doar unui model acceptat și aprobat (niciunul în prezent). Opțiunile fusion-2 (veto slab, negație, mai multe categorii) au fost măsurate și **nu** au fost păstrate.

1. Prioritate `urgent`/`critical` a expeditorului: incident.
2. Cuvânt-cheie critic: incident, chiar dacă modelul nu e de acord.
3. Scor model ≥ `t_low`: incident (sub 0,65 marcat `MODEL_UNCERTAIN`).
4. Doar cuvinte slabe: non-incident numai dacă scorul e strict sub `t_override`.
5. Niciun cuvânt: non-incident.

Categoria: a modelului dacă e sigur și nu contrazice cuvintele; a regulilor doar pentru formulări explicite; altfel `null`. `sos` este ignorat numai în construcții direct culinare (`sos de roșii`, `sos pentru burgeri`), fără alt semnal și cu prioritate `normal`/`low`; majusculele nu contează.

## Comportament `/analyze` în modul reguli

- `rules-0.3` recunoaște formulări uzuale în toate cele șapte categorii. Tratează negațiile, anulările, exercițiile și ipotezele prin indicii locale. Un semnal activ într-o altă propoziție poate menține alerta.
- M3.10-B1: „over” anulează un semnal numai când nu arată un loc („the fire is over there” rămâne activ). După „dacă nu vine nimeni” / „if nobody comes” se păstrează un raport la prezent. Cererile de medici, pompieri, pază sau poliție devin incidente fără categorie sau severitate dedusă. „Can I help?” nu mai este semnal.
- **Regresia WP1 a fost corectată în B1.1.** Blocarea unei căi de acces sau a unui punct de adunare, defecțiunea unui stingător și cererile de personal de intervenție sunt semnalate după context. Cererile de personal păstrează categoria necunoscută, iar mențiunile de rutină, anulările și ipotezele rămân filtrate. Predicțiile DEV au rămas identice cu cele ale candidatului anterior corecției. Criteriile globale de acceptare rămân separate. [Raport WP1 și măsurători](reports/rules/m3_10_b1.md)
- Pe DEV sintetic, recall-ul a trecut de la 29,47% la 29,63%: **circa 70% dintre incidente sunt încă ratate**. Criteriile E1, E3, E4 și E5 nu sunt îndeplinite.
- M3.10-B2 (potriviri compoziționale, candidat `rules-0.4`) a fost **respins și retras**: după remedierea cerută de audit, recall-ul a crescut cu 159 de incidente pe DEV, sub pragul fix de 161. Modul activ este din nou `rules-0.3`. [Istoric și măsurători](reports/rules/m3_10_b2.md)
- `sos` și `S.O.S.` explicit sau ambiguu propun `critical`. Expresiile direct culinare, precum „sos de roșii”, sunt ignorate ca semnal SOS. Alte semnale active și prioritatea expeditorului se evaluează separat.
- Prioritatea minimă este cea a expeditorului. Marcajul `urgent` sau `critical` al expeditorului păstrează mesajul semnalat. Semnalele active și cuvintele explicite de urgență pot ridica prioritatea propusă.
- Categoriile în conflict sau nesigure rămân `null`. Locația se redă textual pentru zone și porți identificate, precum `zona A` sau `Gate 2`, și pentru câteva repere explicite, precum `main stage`. Mai multe locații distincte sau lipsa unui reper recunoscut duc la `null`.
- Contractul de analiză are o singură locație textuală și nu are câmp pentru cantități, identități extrase sau coordonate deduse. Detaliile explicite, inclusiv numărul de persoane, rămân în mesajul original.
- `is_incident: false` înseamnă că regulile nu au semnalat un incident. Orice rezultat cere verificare umană. O eroare de analiză se tratează ca stare necunoscută.
- `confidence` este `null`: nu există valoare validată.
- `id` depinde de eveniment, mesaj, text, prioritate și versiunea regulilor.

## Comportament `/dispatch`

M3.4 răspunde offline, independent de clasificarea textului. Propune persoane pentru incidentul primit, cu `requires_human_review: true`. M2 păstrează autorizarea, starea, alocarea și realocarea. M4 afișează motivele și permite revizuirea. Vizibilitatea mesajului original și fluxul manual de raportare/SOS rămân condiții de integrare.

**Eligibilitate.** Se verifică înainte de orice scor: incidentul este deschis, persoana aparține aceluiași eveniment, are status `available`, cel puțin un rol cerut și toate calificările explicite. Potrivirile calificărilor sunt exacte. Singura regulă configurată rămâne `medical`: rol `medical_responder` și calificare `first_aid`. Pentru categoriile fără cerințe configurate, inclusiv `fire_safety` și `security`, rezultatul nu are candidați. Severitatea incidentului nu modifică filtrele.

**Ordine geometrică.** Dacă incidentul și fiecare persoană eligibilă au coordonate valide, sursă GPS sau manuală, precizie declarată de cel mult 50 m și observații neviitoare, se calculează distanța pe sferă în metri. Limita de vechime este 15 minute pentru incident și 5 minute pentru personal, măsurată cu timpul serverului la precizie subsecundă. Câmpul public `generated_at` păstrează formatul UTC la secundă. Valorile sunt provizorii și configurabile intern. Scorul de distanță este `1 / (1 + distanță_m / 500)`. Ordinea este descrescătoare după scor, apoi crescătoare după UUID fără diferențiere de majuscule.

**Date lipsă.** O poziție neutilizabilă în grupul eligibil sau la incident duce la ordonarea întregii liste după UUID (`UNSCORED_ORDER`). Un `zone_id` singur nu oferă distanță. Pozițiile nu schimbă eligibilitatea. Când se folosește distanța, `GEOMETRIC_DISTANCE_ORDER` include distanța geometrică aproximativă și precizează că timpul de deplasare și încărcarea nu sunt disponibile. M4 trebuie să distingă ordinea geometrică de ordinea administrativă și să păstreze explicațiile. Scorurile interne sunt indici de ordonare, fără interpretare probabilistică.

**Încărcare internă.** [ScoringSettings](sentra_ai/dispatch/scoring.py) permite configurarea ponderilor și scalelor. Cu ambele valori disponibile, scorul compus este `0,70 × scor_distanță + 0,30 × (1 / (1 + alocări_active / 2))`. Intrările incomplete nu produc scor compus. Endpointul aplică doar ordinea geometrică sau fallback-ul după UUID, fiindcă nu primește numărul de alocări active.

**Persoana deja alocată.** `assignee_id` nu influențează eligibilitatea sau ordinea. M2 și M4 trebuie să stabilească dacă persoana deja alocată apare în recomandări și cum este prezentată în fluxul de realocare.

Motivele folosesc `ELIGIBLE`, `GEOMETRIC_DISTANCE_ORDER` sau `UNSCORED_ORDER`, și `PROVISIONAL_POLICY`. Excluderile folosesc `INCIDENT_CLOSED`, `EVENT_MISMATCH`, `NOT_AVAILABLE`, `POLICY_UNDEFINED`, `ROLE_MISSING` și `QUALIFICATION_MISSING`. Un incident fără personal eligibil are lista `candidates` goală. Forma JSON și autentificarea sunt cele existente.

### Politici provizorii

[config/dispatch_policy.json](config/dispatch_policy.json) **nu este aprobată** de echipă sau de un responsabil de siguranță.

- Doar `medical` are cerințe (`medical_responder` + `first_aid`). Celelalte categorii nu au candidați (`POLICY_UNDEFINED`).
- O calificare necunoscută nu acordă niciun drept.
- Maparea categorie → departament este tot provizorie: crowd → security, infrastructure → technical, other → supervisors.

## Rutare locală internă (M3.5)

`sentra_ai.routing` calculează trasee consultative pe un graf local explicit. Rutarea nu are endpoint public și nu schimbă analiza, ordinea de dispatch sau starea alocărilor. Rezultatul nu acordă acces în zone restricționate.

- `Graph(nodes, edges)` conține noduri cu ID-uri stabile unice, coordonate plane opționale `(x, y)` într-un sistem comun și marcaj `closed`. Muchiile au ID-uri unice, două noduri existente, cost de traversare, penalizare opțională `congestion` și marcaj de închidere. Muchiile sunt direcționate implicit. `bidirectional=True` aplică același cost și aceleași restricții în ambele sensuri.
- Costul optimizat este suma costurilor de traversare și a penalizărilor, în unități comune stabilite de furnizorul grafului. Valorile trebuie să fie finite și nenegative. Coordonatele sunt folosite la estimarea euristică, iar distanța geometrică nu este convertită în ETA.
- `dijkstra(graph, origin, destination)` folosește un heap cu estimare zero. `astar(...)` folosește distanța plană până la destinație înmulțită cu cel mai mic raport cost de bază / lungime dintre muchiile deschise cu lungime pozitivă. Penalizările nenegative păstrează limita inferioară. Dacă lipsesc coordonate pentru noduri deschise sau estimarea pozitivă nu poate fi certificată pe muchii, A* folosește estimarea zero.
- Ambele întorc `Route(path, edge_ids, total_cost)`. Heap-ul departajează după cost estimat, cost parcurs și ID de nod, iar muchiile vecine sunt parcurse după ID destinație și ID muchie. La cost egal se păstrează primul predecesor; algoritmii pot alege trasee diferite cu același cost minim.
- Un capăt închis sau o destinație inaccesibilă întoarce `None`. Un ID necunoscut produce `KeyError`. Originea identică cu o destinație deschisă produce un traseu de cost zero. Graful respinge intrările invalide, iar un cost total care depășește intervalul numeric finit produce `OverflowError`.

Exemplu sintetic în unități arbitrare, cu puncte fictive:

```python
from dataclasses import replace
from sentra_ai.routing import Edge, Graph, Node, astar, dijkstra

graph = Graph(
    nodes=(Node("A", (0, 0)), Node("B", (1, 0)), Node("C", (0, 1)), Node("D", (2, 0))),
    edges=(Edge("ab", "A", "B", 1), Edge("bd", "B", "D", 1),
           Edge("ac", "A", "C", 2), Edge("cd", "C", "D", 2)),
)
dijkstra(graph, "A", "D")  # A → B → D, cost 2
closed = replace(graph, edges=(replace(graph.edges[0], closed=True), *graph.edges[1:]))
astar(closed, "A", "D")  # A → C → D, cost 4
congested = replace(graph, edges=(replace(graph.edges[0], congestion=3), *graph.edges[1:]))
astar(congested, "A", "D")  # A → C → D, cost 4
```

Instantaneele sunt imuabile. Un apelant poate construi un instantaneu nou cu penalizări de congestie sau cu stări simulate și poate recalcula traseul. Integrarea G2 cere un graf aprobat, o mapare între ID-urile de zonă și noduri, geometrie locală, unități de cost și reguli pentru publicarea și actualizarea închiderilor.

## Crowd intern (M3.6-A)

`sentra_ai.crowd` produce observații **sintetice** și calculează densitatea pe zone. Nu are endpoint public, nu folosește ML și nu schimbă analiza, dispatch-ul sau rutarea.

### Date sintetice

```powershell
.\.venv\Scripts\python.exe -m sentra_ai.crowd.synthetic           # scrie data/crowd/
.\.venv\Scripts\python.exe -m sentra_ai.crowd.synthetic --check   # compară cu fișierele
```

18.000 de rânduri, seed `3605`: 5 tipuri de scenarii × 2 replici × 6 zone × 300 de minute. [manifest.json](data/crowd/manifest.json) reține seed-ul, zonele, unitățile și SHA-256.

| Scenariu | Ce simulează |
|---|---|
| `normal_day` | sosiri și plecări treptate, sub capacitate |
| `concert_peak` | vârf la scena mare, ușor peste capacitate |
| `zone_movement` | deplasări între scene și food court |
| `temporary_congestion` | food court și intrare mult peste capacitate, apoi revenire |
| `post_event_dispersal` | plecare în masă prin intrare, până la zone goale |

| Câmp | Unitate / sens |
|---|---|
| `scenario_id`, `scenario_type`, `zone_id` | identificatori sintetici (`syn-…`), nu UUID-uri de festival |
| `observed_at` | UTC, la un minut |
| `people_count`, `capacity` | persoane |
| `area_m2` | metri pătrați |
| `arrivals`, `departures` | persoane în ultimul minut: `count[t] = count[t-1] + arrivals - departures` |
| `internal_arrivals`, `internal_departures` | partea mutată între zone; suma lor se conservă |
| `source` | mereu `synthetic` |

Zonele, suprafețele, capacitățile și comportamentul sunt **inventate**. Aglomerația peste capacitate este intenționată și nu e plafonată. Pentru M3.6-B: separați pe `scenario_id` sau în timp, folosiți numai rânduri până în momentul predicției, iar `scenario_type` este o etichetă a generatorului, nu o trăsătură.

### Densitate și ocupare

`analyze_zone(istoric, as_of)` și `analyze_zones(observații, as_of)` din [density.py](sentra_ai/crowd/density.py):

| Rezultat | Formulă |
|---|---|
| densitate | `people_count / area_m2` (persoane/m²) |
| ocupare | `people_count / capacity`, și ×100 pentru procent |
| capacitate rămasă / depășire | `max(capacity − count, 0)` / `max(count − capacity, 0)` |
| tendință | panta celor mai mici pătrate pe ultimele 5 minute; `stable` dacă `|pantă| ≤ max(1, 0,5% din capacitate)` persoane/minut |

Niveluri **demonstrative, nevalidate ca standard de siguranță**: `low` sub 50%, `moderate` de la 50%, `high` de la 80% până la 100% inclusiv, `over_capacity` peste 100%. Fără capacitate nivelul este `unknown`; suprafața singură nu spune dacă o zonă e sigură. O observație mai veche de 5 minute este `stale`, cu nivel și tendință `unknown`. Fără observații nu există rezultat (necunoscut, nu gol). Rezultatul poartă `source`, `count_basis` (`synthetic` sau `observed`) și `uncertainty: null` (neestimată).

Limite tehnice comune cu simularea: numărul de persoane este în intervalul `0..2**53-1`, iar capacitatea furnizată în `1..2**53-1`, pentru reprezentare exactă în binary64. Suprafața furnizată trebuie să fie pozitivă și să permită o densitate finită chiar la numărul maxim acceptat. Intrările din afara acestor limite sunt respinse. Lipsa suprafeței sau a capacității rămâne distinctă de zero. Timpii se normalizează în UTC, iar fereastra de tendință se calculează din diferențe de timp, inclusiv la limita inferioară a calendarului.

### Integrare viitoare (G2, G7)

M2 ar trimite, pe zonă aprobată: ID de eveniment și de zonă, timp UTC, număr de persoane, sursă, plus suprafața și capacitatea din configurația evenimentului. M4 ar afișa nivelul împreună cu sursa, vechimea datelor și marcajul de simulare; `unknown` și `stale` trebuie să arate diferit de „liber”. Rămân de stabilit: UUID-urile și geometria zonelor, capacitățile și pragurile aprobate, schema observațiilor și unitatea pentru `uncertainty`.

## Prognoza aglomerației (M3.6-B)

`forecast_zone(istoric, as_of, load_forecaster())` din [forecast.py](sentra_ai/crowd/forecast.py) estimează numărul de persoane la +5, +10 și +15 minute. Este consultativă, internă, antrenată numai pe date sintetice și nu e importată de serviciu. [Rezultate și limite](reports/forecasting/findings.md): **ratează multe debuturi de supraaglomerare** (recall 0,40 la +15).

- **Model:** regresie liniară, coeficienți în [config/forecast.json](config/forecast.json). Trăsături, toate din trecut și raportate la capacitate: valoarea curentă, schimbările pe 1, 5, 10 și 15 minute, panta pe 5 minute, abaterea mediilor pe 5 și 15 minute, variabilitatea schimbărilor. Fără etichete sau identificatori de scenariu, zonă, oră sau valori viitoare.
- **Rezultat (`ZoneForecast`):** `value_kind="forecast"`, intrarea marcată `synthetic` sau `observed`, `quality` (`known`, `stale`, `unknown`), metoda folosită, iar pe fiecare orizont `target_at`, `estimated_count`, `occupancy_ratio`, `over_capacity`, interval empiric. Valorile nu sunt plafonate la capacitate.
- **Reguli:** fără capacitate nu există ocupare; istoric scurt înseamnă tendință sau ultima valoare; date vechi sau lipsă înseamnă nicio estimare.
- **Limite de reprezentare:** o proiecție care nu încape în intervalul numeric acceptat folosește ordinea de rezervă existentă (model, tendință, persistență). Un interval empiric nereprezentabil lipsește, iar estimarea validă rămâne. Dacă una dintre cele trei ținte depășește calendarul UTC, rezultatul păstrează observația și nu afișează orizonturi. Starea este `unknown` pentru date recente și rămâne `stale` pentru date vechi.
- **Pentru rutare și Digital Twin:** `occupancy_ratio` pe orizont poate informa o penalizare `congestion` aleasă de apelant. Modulul nu face această conversie și nu închide trasee.

Antrenarea a rulat o singură dată (`python -m sentra_ai.crowd.forecast_experiment`) și refuză a doua rulare.

## Risc de congestie experimental (M3.6-D)

`assess_risk(istoric, as_of, load_forecaster())` întoarce semnale consultative cu politica implicită Linear Trend (`trend`). Apelanții de cercetare pot alege explicit altă politică. `as_of` este obligatoriu și trebuie să fie momentul evaluării pentru date curente. Un replay folosește un moment istoric explicit. Calculele modelului cu rezultat nefinit folosesc rezerva deterministă existentă (tendința, apoi ultima valoare), fără intervalul modelului.

- `OBSERVED_OVER_CAPACITY` are prioritate pentru un număr curent, proaspăt, peste capacitate.
- `PREDICTED_EXCEEDANCE` semnalează depășirea în estimarea punctuală a metodei alese de politică.
- `ELEVATED_ATTENTION` semnalează depășirea prin limita empirică superioară, dacă politica folosește intervalul. Intervalul este bazat pe erori din date sintetice și nu oferă garanții de siguranță.
- `NO_SIGNAL` înseamnă că dovezile cerute de politică sunt disponibile și niciun criteriu nu a declanșat un semnal. `UNKNOWN` indică date lipsă, date vechi, lipsa capacității sau dovezi insuficiente.

Rezultatul numește politica activă și separă dovezile folosite de aceasta de rezultatele suplimentare, inclusiv dezacordul și depășirea limitei empirice. Orizonturile sunt ancorate la `observed_at`. Interfața internă oferă `target_at` și `issued_at`, iar timpul efectiv până la țintă la emitere este `target_at - issued_at`. Explicația de risc afișează ținta și timpul rămas la evaluare. Tendința contribuie numai când are suficient istoric pentru pantă. O rezervă a regresiei pe bază de tendință nu contează ca o a doua metodă.

Ocuparea curentă rămâne informația principală. `NO_SIGNAL` poate coexista cu ocupare ridicată, inclusiv la 95–100% din capacitate. M2 și M4 trebuie să păstreze starea distinctă de orice indicație de siguranță. Peste 90 s, rezultatul de risc devine `UNKNOWN`. M4 trebuie să păstreze vizibil ultimul număr observat peste capacitate, cu vechimea lui și un marcaj istoric distinct de situația curentă. Pot exista pericole locale sub capacitatea declarată. Prognoza și riscul rămân experimentale.

[Protocolul înghețat](data/crowd_risk/manifest.json) fixează cinci politici, pragul de 50% precizie și limita de două episoade de semnal fals pe zonă-oră monitorizată, la fiecare orizont. Selecția folosește numai dezvoltarea, maximizând media F2 între politicile care trec cele două limite. La egalitate se păstrează ordinea declarată. [Dezvoltarea](reports/crowd_risk/development.json) a selectat Linear Trend pentru semnalizare la egalitate cu politicile hibride. Modelul numeric Linear Regression și coeficienții săi rămân cei din M3.6-B. [Evaluarea finală](reports/crowd_risk/final.json) are recall de 55,0%, 62,5% și 56,7% la +5/+10/+15 min. Țintele de cercetare de 95%, 90% și 80% nu au fost atinse.

Datele fictive au câte șase scenarii independente de 90 de minute în fiecare partiție, cu toate datele finale ulterioare dezvoltării. Fiecare pereche din `samples` conține numărul real sintetic la minutul respectiv și întârzierea, în minute, până la disponibilitatea observației. Predicțiile rămân ancorate la observație, iar evaluarea țintește minutul emiterii plus orizontul. Rapoartele separă minutele cu semnal de episoade și păstrează rezultatele pe scenariu și pe creșteri bruște.

Manifestul și rapoartele păstrează hash-urile implementării evaluate la M3.6-D. Corecțiile ulterioare de robustețe și prezentare nu au reluat evaluarea și nu au modificat datele, coeficienții sau rapoartele.

G2 și G7 rămân deschise. M2 trebuie să furnizeze capacități și metadate aprobate, momentele observațiilor, proveniența și calitatea datelor. M4 trebuie să afișeze separat situația curentă și prognoza, cu stări necunoscute sau vechi și marcaje sintetice și experimentale vizibile. Proprietarul politicii de alertare și fluxul de verificare umană trebuie convenite înainte de integrare. Componenta nu declanșează închideri de trasee, incidente, dispatch sau notificări către servicii de urgență.

## Deduplicarea rapoartelor (M3.7-A)

`sentra_ai.dedup` propune, pentru un raport nou, dacă un candidat **poate** descrie același incident. Este intern (fără endpoint, G6), offline, fără ML, și **nu unește, nu ascunde și nu modifică nimic**. [Rezultate](reports/dedup/findings.md): precizie 0,94 și recall 0,50 pe perechi sintetice; ambele ținte ratate. Experimental.

**Corecție M3.7-A2** ([detalii](reports/dedup/hardening.md)): rapoartele care spun stări diferite (încheiat, revenit, agravat, anulat, încă în curs) nu mai sunt propuse ca duplicate. Cifrele de mai sus descriu versiunea evaluată `dedup-1`; versiunea curentă `dedup-2` nu are evaluare pe date nevăzute. `POSSIBLE_UPDATE` este experimental, iar rezumatele trebuie să folosească starea oficială a incidentului din M2.

**Corecții M3.7-D1** ([detalii](reports/dedup/integration_hardening.md), `dedup-3`): candidați cu același ID și date diferite dau un conflict explicit, în orice ordine; întrebările despre stare nu devin duplicat. Pentru situația curentă `as_of` este obligatoriu; fără el `Result.time_checked` este `False`.

**Interfață.** `assess(raport_nou, candidați, as_of=acum)` (politica implicită este cea selectată, `contextual` 0,65) din [engine.py](sentra_ai/dedup/engine.py). `Report` păstrează textul original neschimbat, `report_id`, `event_id`, momentul, și opțional categoria (cu `category_confirmed`), locul, `zone_id`, statusul, prioritatea, expeditorul, incidentul și referințele explicite. `report_from_message` și `report_from_incident` folosesc contractele existente. Necunoscutul rămâne `None`.

**Rezultate per candidat:** `POSSIBLE_DUPLICATE`, `POSSIBLE_UPDATE`, `INSUFFICIENT_EVIDENCE`, `NO_MATCH`, cu scor, dovezi, contradicții, informații lipsă, explicație, `human_review_required` și `keep_both_visible` mereu adevărate. Sunt valori interne propuse, nu contract aprobat. Perechile se evaluează separat; nu există grupare tranzitivă.

**Filtrare:** alt eveniment sau peste 60 de minute: exclus, cu motiv. Duplicat doar în 15 minute. Momente din viitor (peste 60 s față de `as_of`) sunt excluse. Același `report_id` cu același conținut = retransmisie; cu alt conținut = identificatori în conflict.

**Text:** NFKD, litere mici, fără diacritice; un mic dicționar RO/EN de locuri, semne și sinonime ([text.py](sentra_ai/dedup/text.py)); similaritate = media cosinusului pe cuvinte și pe trigrame de caractere. Nu depinde de ceilalți candidați și nu folosește TF-IDF sau corpus.

**Scor (provizoriu, nu e probabilitate):** `0,4·text + 0,3·semne comune + 0,2·loc compatibil + 0,1·apropiere în timp`. Un duplicat cere scor ≥ 0,65, plus loc compatibil și semn comun (sau text ≥ 0,5), ori referință explicită, ori același expeditor care repetă în 2 minute. Fără loc nu se confirmă identitatea.

**Contradicții.** Dure (`NO_MATCH`): locuri diferite de același fel, evenimente din domenii diferite. Moi (blochează duplicatul): număr de persoane, gen, grupă de vârstă, culoare de haine, „încă unul/another”, categorii confirmate diferite, incident închis. O schimbare de stare (rezolvat, anulat, agravat, negație) dă `POSSIBLE_UPDATE` sau abținere.

**M2** păstrează starea incidentelor, asocierile confirmate, persistența și autorizarea; trimite candidații din același eveniment. **M4** afișează mesajele originale, propunerea, dovezile și confirmarea/anularea. Rapoartele critice rămân vizibile individual; SOS manual nu depinde de acest modul. Rămân deschise: contractul de deduplicare (G6), UUID-urile de zone (G2), unde se salvează o asociere confirmată și cum se anulează.

## Rezumat operațional intern (M3.7-B)

`sentra_ai.summary.summarize(snapshot, as_of, attention_limit=12)` produce un `OperationalSummary`. `render_briefing(summary, language="en")` sau `language="ro"` redă aceleași statistici ca text simplu. Interfața este locală, deterministă și disponibilă fără modulele crowd sau dedup. G6 rămâne deschis pentru un contract de integrare și un endpoint.

- `OperationalSnapshot` cere `event_id` și lista de incidente M2. Personalul, mesajele originale, observațiile crowd, predicțiile și sugestiile sunt opționale. O listă goală înseamnă că au fost furnizate zero înregistrări. `None` înseamnă indisponibil. Lipsa unui ID într-o listă furnizată nu confirmă absența din eveniment.
- Numără fiecare incident M2 o singură dată. Active sunt stările contractuale cu excepția `resolved` și `cancelled`. Prioritățile, categoriile și stările sunt cele din contract. Alocarea înseamnă `assignee_id` prezent în înregistrarea M2, fără a deduce acceptarea sarcinii din status sau din disponibilitate. Rezumatul raportează alocările înregistrate atât pentru incidentele active, cât și pentru toate fișele. Locația raportată și ID-ul mesajului sursă rămân pe fișa incidentului.
- Mesajele originale rămân intacte în `reported_messages`, ca date brute pentru un UI autorizat. Randarea ca text simplu folosește statistici și UUID-uri validate, fără a insera mesajele sau descrierile. M4 trebuie să afișeze mesajele brute ca text. Sugestiile `POSSIBLE_DUPLICATE` și `POSSIBLE_UPDATE` se numără pe perechea direcționată raport–candidat, pentru verificare umană. Sugestiile și textul raportat nu schimbă starea, alocarea sau numărul incidentelor.
- Observațiile se proiectează intern în `CrowdCount(event_id, zone_id, observed_at, people_count, capacity, source)`. Se folosește ultima observație furnizată per zonă, cu o limită provizorie de cinci minute față de `as_of`. Un număr sau o capacitate lipsă produce stare necunoscută. Datele vechi păstrează valoarea istorică și vechimea, iar depășirile sintetice și cele observate se numără separat. O zonă fără o observație furnizată nu poate fi identificată fără o listă de zone aprobată.
- O estimare sau evaluare de risc furnizează `PredictiveEvidence` pentru fiecare orizont disponibil, cu `kind="forecast"` sau `"risk"`, metoda sau politica, starea, steagul de simulare și timpii originali. Se păstrează `target_at = observed_at + horizon`, iar emiterea poate fi ulterioară observației. Pentru aceeași zonă, sursă de predicție, metodă și orizont, doar ultima emitere poate contribui. Țintele expirate și observațiile mai vechi de 90 s nu contribuie. Orizonturile semnalate la aceeași țintă și cu același statut de simulare se numără o singură dată per zonă. `NO_SIGNAL` nu confirmă siguranța. Ocuparea observată rămâne informația principală.
- Secțiunile opționale se validează per înregistrare la `summarize()`. `sections` indică `complete`, `partial`, `conflicting` sau `unavailable`. Cifrele parțiale sau cu conflicte acoperă doar înregistrările acceptate și sunt marcate explicit. Diagnoza păstrează dovezile respinse când evenimentul lor poate fi verificat. Un conflict sau o observație crowd invalidă cu zonă identificabilă exclude zona din calculele secțiunii. O prognoză invalidă, inclusiv când timpul sau orizontul depășește calendarul UTC, este respinsă individual. Secțiunea rămâne parțială, cu prognozele valide și incidentele critice vizibile. Fișele de incident invalide sau în conflict și dovezile identificabile din alt eveniment rămân erori explicite ale instantaneului. Apelantul furnizează timpul `as_of` cu fus orar. Timpii din viitor se resping fără toleranță de ceas, cu excepția țintelor de prognoză. [Remediere M3.11-B1](reports/m3_11_b1.md).
- UUID-urile urmează identitatea canonică, inclusiv diferențe de majuscule. ID-urile textuale de zone și de raport/candidat rămân opace. Variantele distincte doar prin majuscule sunt marcate ca ambigue și excluse din statisticile afectate. M2/M4 trebuie să stabilească o mapare aprobată înainte de reconcilierea lor.
- Limita descriptivă de cinci minute urmează densitatea. Limita predictivă de 90 s urmează prognoza și riscul. O observație poate descrie ocuparea curentă și să fie prea veche pentru predicție. Ultimele depășiri istorice rămân vizibile cu zona, valoarea și vechimea, separat de depășirile curente observate sau sintetice. Pentru date vechi, condițiile curente rămân necunoscute.
- Ordinea verificărilor este critice active, urgente nealocate, depășiri observate, observații vechi sau necunoscute, depășiri sintetice, semnale experimentale și sugestii neconfirmate. Egalitățile se ordonează după identificatorii dovezilor. Toate incidentele critice active rămân afișate chiar dacă depășesc limita. `all_attention` păstrează ordinea completă, iar elementele după `len(attention)` sunt cele omise. Briefingul arată totalurile și până la trei exemple pe tip pentru urgențe nealocate și depășiri, independent de limita listei.

Exemplu cu o fișă M2 activă, critică și nealocată și cu restul surselor indisponibile:

```text
total_incidents=1, active_incidents=1, active_by_priority.critical=1,
active_assigned=0, active_unassigned=1, staff_by_status=null
```

„Incident records 1, active 1 (1 critical, 0 urgent). Active assignments recorded for 0, with 1 unassigned. Staff: unavailable.” Briefingul complet enumeră și celelalte surse indisponibile și UUID-ul critic pentru verificare.

M2 rămâne responsabil pentru autorizare, starea operațională, persistență și asocieri confirmate. M4 deține afișarea, controlul verificării și vizibilitatea mesajului original. SOS manual rămâne independent de AI. G7 cere încă o schemă agreată pentru observații, proveniență și unitatea de incertitudine. Rezumatul este consultativ și nu declanșează alocări, rezolvări, comasări sau escaladări.

Fișele de incident sintetice sau simulate nu trebuie furnizate unui instantaneu operațional live. Contractul de incident nu conține un marcaj de simulare. M3.8 va necesita un context de simulare explicit separat, cu izolare controlată de apelant.

## Sandbox Digital Twin intern (M3.8-A)

`sentra_ai.simulation` rulează scenarii what-if deterministe într-un context separat. Este o fundație de demonstrație cu tranziții explicite, fără model fizic al mulțimii sau validare pentru un festival real.

- `SimulationContext` marchează proveniența `simulation` și conține un ID de simulare, UUID-ul evenimentului sursă și originea `fictional` sau `imported`. Un context importat cere o referință la instantaneul sursă. Referințele la instantanee sau înregistrări sursă sunt rezervate datelor importate. Ele sunt furnizate de apelant și nu certifică autenticitatea sau dreptul de acces. `SimulationSnapshot` conține ceasul virtual, graful imuabil și unitatea sa, maparea zone–nod, capacități, ocupare, incidente și disponibilitate simulată. Zonele, incidentele și personalul sunt tipuri dedicate, cu același context. `None` marchează informația necunoscută. Zero persoane este o valoare explicită. Identificatorii de personal rămân opaci și își păstrează scrierea. Unicitatea folosește comparația prin `lower()`, ca în dispatch.
- Un apelant poate proiecta explicit câmpuri de referință M2 în tipurile de simulare. Sandbox-ul primește valori imuabile, iar operațiile creează instantanee noi. Sursele live, persistența, alocările reale și notificările nu intră în execuție. Nu există convertor către rezumate live. Un incident simulat are alt tip decât `Incident`, iar lista de incidente din `OperationalSnapshot` nu îl acceptă direct. Izolarea depinde și de apelant. Un apelant poate reconstrui manual date live, deci M2/M4 trebuie să păstreze eticheta de simulare și să separe fluxurile.
- `Scenario(context, scenario_id, actions, baseline_revision=None)` furnizează acțiunile în ordinea aplicării. Fiecare are un timestamp explicit cu fus orar, normalizat în UTC. Conversiile în afara intervalului UTC reprezentabil sunt invalide. Acțiunile la aceeași oră se aplică în ordinea listei. Timpul poate avansa până la momentul unei acțiuni sau prin `AdvanceClock(at)`. Tranzițiile înapoi se resping. O ajustare cu zero sau avansarea ceasului păstrează timestampul și proveniența ocupării. O schimbare nenulă sau un `SetOccupancy` explicit, inclusiv la aceeași valoare, înscrie o valoare scriptată cu timpul acțiunii și proveniența `scenario`.
- `run_scenario(baseline, scenario)` întoarce contextul, referința imuabilă la baseline, instantaneul final, începutul și sfârșitul virtual și dovezi înainte/după pentru acțiuni. Prima acțiune invalidă respinge tot scenariul. Rezultatul are `final=None`, `applied=()`, ceas de sfârșit egal cu cel inițial și diagnosticul acțiunii respinse, inclusiv indexul. Un context diferit ori un instantaneu invalid produce o eroare explicită. Execuția nu citește ceasul sistemului.
- Un instantaneu inițial are `lineage=None`. Fiecare rezultat reușit are un instantaneu derivat, inclusiv un scenariu fără acțiuni. `final.lineage` păstrează revizia părinte, ID-ul scenariului și amprentele stării rezultate și ale jurnalului. `snapshot.revision` este o amprentă deterministă a conținutului și provenienței interne. O revizie declarată de scenariu trebuie să coincidă cu cea a instantaneului primit. Pentru a înlănțui scenarii, se transmite explicit `baseline_revision=previous.final.revision`. Aceste referințe verifică consistența internă. Autorizarea și verificarea sursei rămân la integrare. Păstrați starea modificată a grafului și a personalului împreună cu proveniența și jurnalul înainte/după din rezultat.

| Acțiune | Date și reguli |
|---|---|
| `SetEdgeClosed` | ID de muchie și boolean. Închide sau redeschide muchia doar în graful simulat. |
| `SetCongestion` | ID de muchie și penalizare finită nenegativă în unitatea explicită a grafului. |
| `SetOccupancy`, `AdjustOccupancy` | Număr întreg de persoane sau variație întreagă. Ajustarea cere un număr anterior cunoscut. Rezultatul trebuie să fie nenegativ și poate depăși capacitatea. |
| `IntroduceIncident` | ID nou, categorie și prioritate din vocabularul existent și zonă cunoscută opțională. Incidentul simulat pornește în starea `reported`. |
| `SetStaffAvailability` | ID existent și status de disponibilitate din vocabularul existent. |
| `AdvanceClock` | Timestamp virtual explicit, egal sau ulterior timpului curent. |

Ocuparea și capacitatea folosesc intervalul de întregi siguri pentru calculele binary64 ale motoarelor de densitate și impact. Maximul tehnic este `2**53 - 1` persoane. Ocuparea poate fi zero, iar capacitatea cunoscută trebuie să fie pozitivă. Se verifică inclusiv rezultatul unei ajustări, fără limitare la capacitate. Ocuparea nu schimbă automat costurile sau închiderile muchiilor. Graful și metadatele demo sunt fictive, iar unitatea de cost este arbitrară.

```python
from sentra_ai.simulation import run_scenario
from sentra_ai.simulation_demo import fictional_festival

baseline, scenarios = fictional_festival()
result = run_scenario(baseline, scenarios["combined"])
assert result.final.zones[1].occupancy_people == 330  # capacitate fictivă 300
```

Fixture-ul are trei zone, trei muchii, două persoane și un incident inițial fictiv. Scenariile sunt baseline fără schimbări, închiderea accesului, creșterea ocupării, introducerea unui incident medical, reducerea disponibilității și combinația acestora cu o penalizare explicită și avansarea ceasului.

Analiza de impact M3.8-B execută sandbox-ul și compară `baseline` cu `final`. Un rezumat simulat are o reprezentare separată de `OperationalSnapshot`. M2 verifică autorizarea și referințele importate și păstrează starea simulată în afara fluxurilor live. M4 păstrează eticheta de simulare, reviziile, jurnalul și distincția dintre valori scriptate și observații. G2 rămâne deschis pentru graful aprobat, ID-urile zonelor, unitățile și închiderile. G6 rămâne deschis pentru contractul și autorizarea simulării. G7 rămâne deschis pentru sursa, temporizarea și incertitudinea observațiilor, precum și orice regulă de conversie a ocupării în penalizări.

## Analiza impactului în simulare (M3.8-B)

`sentra_ai.impact` compară baseline-ul unui scenariu cu instantaneul său final. Totul este offline, determinist și fictiv sau simulat. Nu prezice rezultatele unui festival real.

```powershell
.\.venv\Scripts\python.exe -m sentra_ai.impact_demo            # toate scenariile demo, engleză
.\.venv\Scripts\python.exe -m sentra_ai.impact_demo ro combined
```

- `analyze_impact(baseline, scenario, request)` rulează singur sandbox-ul, deci nu primește un instantaneu final gata făcut. Un context diferit sau o cerere pentru altă simulare produce `ValueError`. Un scenariu respins produce `RejectedScenarioError`, fără analiză parțială.
- `ImpactRequest` conține datele pe care sandbox-ul nu le are: rutele cerute (ID-uri de noduri), profiluri de responderi (roluri, calificări, poziție opțională), poziții de incidente, arii de zone și istoric de observații. Fără ele rezultatul spune `unavailable` sau `undetermined`. Colecțiile sunt liste sau tupluri. Un dicționar nu este redus la chei.
- Profiluri: rolurile și calificările trebuie să fie liste sau tupluri cu aceleași tipuri de elemente ca în contractul `Staff`, iar pozițiile se revalidează după contractul `Location`. O intrare greșită produce `ValueError` și nu devine eligibilitate. ID-ul trebuie să existe exact în baseline. Disponibilitatea vine doar din `SimStaff`.
- Rutare: `dijkstra` existent. Costurile păstrează unitatea declarată a grafului. Nu sunt minute sau distanță. Procentul lipsește când costul inițial este zero.
- Aglomerație: motorul de densitate existent, la ceasul virtual al fiecărui instantaneu. `ZoneState.current` există numai pentru o numărătoare `known`. `ZoneState.last_known` păstrează dovada istorică. `exceedance` și diferențele curente sunt indisponibile când una dintre părți este veche sau fără oră. Câmpurile `last_known_*` nu descriu prezentul. Avansarea ceasului nu reîmprospătează observații.
- Prognoză și risc: numai pentru un `ZoneHistory` cu `HistoryProvenance`: același `SimulationContext` (eveniment, simulare, fictiv sau importat, referința sursă), `baseline.revision`, zona și sursa originală. Date fictive pot avea doar sursa `synthetic`. Punctele sunt cu fus orar, strict cronologice și se termină exact cu numărătoarea baseline. Altfel latura este `unavailable` cu `unbound_history`, `provenance_mismatch`, `unsupported_source` sau `invalid_history`. Un singur punct dă `persistence_fallback`, nu o prognoză de model. Rândurile interne rămân `synthetic`, ca rezultatul să fie marcat ca simulare. Sursa originală rămâne în `ForecastSide.history`. Pentru ocupare scriptată sau veche nu se prognozează. Declarația de proveniență nu dovedește autenticitatea. Autorizarea și verificarea sursei revin integrării (M2).
- `Provenance` păstrează reviziile baseline și finală și `lineage` din sandbox.
- Dispatch: filtrul de eligibilitate și ordonarea existente, aplicate pe o vedere internă doar cu câmpurile citite (funcțiile private `_exclusion_reasons` și `_rank_eligible`). Politica provizorie rămâne doar medicală. Nu se creează alocări și nu există optimizare între incidente. Un responder candidat la mai multe incidente este semnalat.
- `render_impact(analysis, language="en" | "ro")` produce un briefing de simulare. Nu folosește `OperationalSnapshot` și nu poate alimenta rezumatul live.

Serviciul rules-only nu importă aceste module. Rămân deschise: graful și ID-urile de zone aprobate, maparea zonă–nod, unitățile și proveniența închiderilor (G2), contractele de eligibilitate și încărcare (G1, G3, G5), contractul public, autorizarea și persistența simulării (G6), istoricul, temporizarea și incertitudinea observațiilor (G7), izolarea M2/M4 și un UI etichetat clar ca simulare.

## Explicații opționale pentru Digital Twin (M3.9-A)

`sentra_ai.explanation.explain_crowd(analysis, language="en" | "ro", provider=None)` întoarce briefingul determinist integral, proveniența și starea furnizorului. Poate adăuga până la trei evidențieri ale numărătorilor de persoane și capacităților dintr-o simulare cu bază fictivă. Fiecare evidențiere păstrează identificatorul local al zonei și distinge valorile recente, istorice, fără dată, scriptate și indisponibile. Briefingul complet păstrează incidentele, celelalte dovezi și limitările prognozelor experimentale. Rezumatele live și bazele importate nu sunt trimise furnizorului.

- `ExplanationProvider.propose(request: bytes) -> bytes | None` poate fi apelat o singură dată. Cererea este JSON UTF-8 de cel mult 4.096 de octeți și include până la opt fapte, un identificator opac de cerere și numai numărători fictive, capacități și stări din vocabularul fix. ID-urile reale sau locale ale sursei, descrierile, mesajele, datele personalului și credențialele rămân în afara cererii.
- Răspunsul JSON UTF-8 are cel mult 512 octeți și conține exclusiv `scope` și lista ordonată `fact_ids`, cu unu până la trei ID-uri unice din cererea curentă. Afirmațiile, textele libere și câmpurile suplimentare se resping. Motorul formatează faptele originale cu șabloane fixe. Peste opt zone în analiză, orice ID de zonă mai lung de 96 de caractere sau o cerere de peste 4.096 de octeți opresc întreaga selecție opțională cu starea `insufficient_evidence`. Briefingul și avertismentele rămân integrale.
- Configurația implicită și `DisabledProvider` folosesc numai briefingul determinist. Dovezile insuficiente, răspunsurile invalide, indisponibilitatea, expirarea termenului și erorile păstrează briefingul integral. Nu există reluări automate. Excepțiile furnizorului nu sunt afișate operatorului. Stratul opțional nu primește permisiuni de operare, iar SOS manual rămâne independent.
- Încercarea opțională are un termen monoton de 250 ms, de la pregătirea cererii până la validarea propunerii, inclusiv admiterea și așteptarea. Briefingul și avertismentele se construiesc înainte. Există cel mult două apeluri în curs în proces, în fire daemon, fără coadă. La ocuparea ambelor locuri se revine imediat cu `capacity_exhausted`. Expirarea eliberează apelantul, iar locul rămâne ocupat până la terminarea lucrului. Două apeluri blocate permanent țin selecția opțională indisponibilă până la terminarea lor sau până la repornirea procesului. Rezultatele târzii se ignoră. Oprirea aplicației nu așteaptă firele daemon.
- După trei încercări consecutive eșuate, procesul suspendă admiterea pentru 5 secunde (`cooldown`), apoi acceptă din nou următoarea cerere eligibilă. Un succes resetează seria. Numărăm indisponibilitatea, expirarea, răspunsul invalid și eroarea furnizorului o singură dată pe încercare. Apelurile refuzate la admitere nu prelungesc pauza. Jurnalul consemnează numai starea de revenire la briefing, cel mult o dată la 5 secunde per proces.
- `mandatory_warnings` enumeră determinist toate depășirile valide și curente la finalul scenariului, inclusiv pentru zonele nealese. Un avertisment identifică o valoare scriptată, o bază fictivă sau o observație dintr-o bază importată. Valorile istorice și necunoscute rămân vizibile în briefing cu calificările lor. M4 trebuie să afișeze briefingul integral și avertismentele obligatorii ca dovezi deterministe ale simulării și să le dea prioritate față de evidențierile opționale. O valoare sub capacitate sau absența unui semnal nu stabilește siguranța.

Verificarea folosește un furnizor de test. Mediul verificat are ONNX Runtime și Tokenizers pentru experimentul de embeddings, fără un runtime configurat și verificat pentru generare de text. M3.9-A nu include transport sau inferență LLM reală. Pentru activare rămân necesare aprobarea și instalarea explicită a unui runtime local și a unui model compatibil, verificarea licenței, configurarea unui adaptor fără acces extern și verificarea limitelor de timp și de răspuns ale adaptorului. Fundația nu întrerupe execuția codului arbitrar al unui furnizor Python. Adaptorul real trebuie să aplice termenele și limita de citire la transport.

Pentru M3.9-D se propune o comparație pe scenariile fictive existente `baseline`, `increased-occupancy`, `combined` și `stale-after-clock`. Se compară briefingul integral singur, briefingul cu maximum trei evidențieri ordonate determinist și briefingul cu maximum trei evidențieri propuse de un model local. Toate variantele păstrează aceleași avertismente obligatorii. Ordinea deterministă propusă pune schimbările recente de număr primele (diferența absolută descrescător), apoi valorile recente neschimbate și apoi datele vechi sau incomplete, cu ID-ul zonei pentru egalități. Întrebările se stabilesc înainte: care zonă s-a schimbat, cât și prin ce fel de dovadă, există o depășire curentă sau doar un număr istoric, ce informație lipsește? Comparați acuratețea, relevanța, vizibilitatea avertismentelor, valoarea adăugată față de ordinea deterministă, latența și revenirile la briefing. Selecția de ID-uri poate fi prea restrânsă pentru un avantaj măsurabil. Dacă ordinea deterministă este suficientă, ea rămâne opțiunea simplă; dacă este nevoie de o comparație mai relevantă, supuneți aprobării selectarea unor fapte pentru o întrebare prestabilită, cu aceeași validare și redare deterministă. Comparația nu a fost executată.

### Experimentele cu LLM local: închise, NO-GO (M3.9-E1)

Ambele încercări de inferență locală, cu Qwen3.5-2B și Qwen2.5-0.5B, s-au încheiat cu **NO-GO**. Furnizorul rămâne dezactivat, se folosește briefingul determinist, iar M3-21 rămâne **implementat parțial**. Nu există adaptor și comparația M3.9-D nu a fost executată. Cifrele de mai jos provin din raportul încercării; nu au fost reproduse aici.

Ultima încercare:

| Câmp | Valoare |
|---|---|
| Model | `qwen2.5:0.5b-instruct-q4_K_M`, Ollama v0.40.21 |
| Descărcare | 397.821.319 octeți |
| Digest manifest | `sha256:a8b0c51577010a279d933d14c2a8ab4b268079d44c5c8830c0a93900f1827c67` |
| Preîncărcare | reușită în 11,868 s, 100% pe GPU, vârf VRAM eșantionat 531 MiB |
| Generare de text obișnuit | expirată după 15,012 s: fără antete de răspuns, evenimente de streaming sau text |
| Erori de memorie / CUDA | nu s-au observat OOM sau erori de alocare |
| Curățare | reușită |

Cauza expirării nu a fost stabilită.

## Numărare opțională de persoane în imagini (M3.9-B2, M3-22)

`sentra_ai.vision` numără persoanele **detectate** într-o singură imagine statică, autorizată sau sintetică, offline și numai pe CPU. Rezultatul nu este ocuparea unei zone, nu are acuratețe evaluată și nu intră în densitate, prognoză, risc, dispatch, închideri de rute sau escaladări. Serviciul nu importă pachetul și nu are endpoint pentru el; regulile pornesc fără Pillow, ONNX Runtime sau model.

### Instalare (o singură dată, cu internet)

```powershell
Set-Location C:\SENTRA\ai-engine
.\.venv\Scripts\python.exe -m pip install -r requirements-vision.txt
New-Item -ItemType Directory -Force models\vision
curl.exe -L -o models\vision\yolox_tiny.onnx https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_tiny.onnx
(Get-FileHash models\vision\yolox_tiny.onnx -Algorithm SHA256).Hash.ToLower()
```

Ultima comandă trebuie să afișeze `427cc366d34e27ff7a03e2899b5e3671425c262ea2291f88bb942bc1cc70b0f7`. Codul verifică dimensiunea și acest rezumat înainte de încărcare și nu descarcă nimic singur. Dacă fișierul diferă, nu actualizați constanta: modelul rămâne indisponibil.

Versiuni folosite: `onnxruntime` 1.32.0, `Pillow` 13.0.0, `numpy` 2.5.5, `flatbuffers` 25.12.19, `protobuf` 7.37.0, `packaging` 26.4, Python 3.13.7. Fără PyTorch, OpenCV, CUDA sau Ultralytics.

### Model, proveniență și licență

| Câmp | Valoare |
|---|---|
| Artefact | `yolox_tiny.onnx`, release oficial `0.1.1rc0` (pre-release, 2021-08-18), Megvii-BaseDetection/YOLOX |
| Descărcat | 2026-12-10, de la adresa de mai sus |
| Dimensiune | 20.219.662 octeți (egală cu cea publicată de upstream) |
| SHA-256 | calculat local la descărcare; **upstream nu publică un checksum**, deci nu dovedește autenticitatea față de autor |
| Cod YOLOX | Apache-2.0 |
| Ponderi | **licență neconfirmată**: nici release-ul, nici README-ul upstream nu o declară. Nu presupuneți că Apache-2.0 acoperă ponderile |
| Date de antrenare | COCO: adnotări CC BY 4.0; imaginile rămân sub termenii Flickr ai autorilor lor |

Folosirea este experimentală și locală. Ponderile nu se redistribuie: `models/` este ignorat de Git. Pentru orice distribuire sau utilizare operațională trebuie clarificată licența ponderilor.

### Utilizare

```powershell
.\.venv\Scripts\python.exe -m sentra_ai.vision cale\imagine.jpg --provenance authorized_image `
  --event-id 00000000-0000-4000-8000-000000000001 --zone-id zona-test --camera-ref camera-test `
  --captured-at 2026-07-01T18:00:00+03:00
```

```python
from sentra_ai.vision import PersonCounter

counter = PersonCounter()  # modelul se încarcă la primul apel și se refolosește
result = counter.count(path_or_bytes, event_id=..., zone_id=..., camera_ref=...,
                       captured_at=..., provenance="authorized_image")
```

Apelantul declară proveniența (`synthetic` sau `authorized_image`) și răspunde de autorizare; codul nu o poate verifica. `captured_at` trebuie să aibă fus orar, iar `camera_ref` este o etichetă (adresele de tip URL sunt respinse).

| `status` | `visible_person_count` | Sens |
|---|---|---|
| `ok` | 0–30 | numărare efectuată; 0 înseamnă „nicio persoană detectată”, nu „zonă goală” |
| `outside_experimental_range` | peste 30 | în afara domeniului experimentului; un număr sub 30 **nu** dovedește o scenă rară sau moderată |
| `model_unavailable` | `None` | fișier lipsă sau modificat, dependență lipsă, sesiune sau semnătură incompatibilă |
| `invalid_input` | `None` | imagine refuzată; motivul este în `reason` |
| `inference_failed` | `None` | eroare de rulare sau ieșire nevalidă |

Un eșec nu devine niciodată zero. Fiecare rezultat păstrează modelul, rezumatul, pragurile, proveniența, `coverage="unverified"` și limitările.

### Intrare și ieșire reale ale modelului

- Intrare `images`: float32 `[1, 3, 416, 416]`. Ieșire `output`: float32 `[1, 3549, 85]`, unde 3549 = 52² + 26² + 13² (pași 8, 16, 32).
- Pe rând: 4 valori brute de cutie, obiectualitate și 80 de scoruri COCO. **Decodarea grilei nu este în graf** și se face o singură dată în `postprocess.py`: `centru = (brut + celulă) · pas`, `latură = exp(brut) · pas`. **Sigmoida este deja aplicată** pe obiectualitate și clase.
- Sesiunea folosește exclusiv `CPUExecutionProvider`; altă semnătură sau alt furnizor face modelul indisponibil.

### Preprocesare și postprocesare

- JPEG sau PNG, cel mult 20 MiB codat și 20 de megapixeli (verificați din antet, înainte de decodare). Căile UNC, PNG-urile animate și modurile 1-bit, 16 biți sau CMYK sunt respinse. Orientarea EXIF se aplică; cutiile sunt în coordonatele imaginii orientate corect.
- Gri → RGB prin replicare. Transparența se compune peste gri 114; demo-ul upstream (OpenCV) ignoră canalul alfa.
- Redimensionare cu păstrarea proporțiilor (`r = min(416/h, 416/w)`), imaginea sus-stânga pe fundal 114, apoi BGR, CHW, float32, valori 0–255, fără normalizare. Interpolarea biliniară Pillow filtrează la micșorare, spre deosebire de `INTER_LINEAR` din OpenCV, deci rezultatele pot diferi ușor de upstream.
- Se păstrează ancorele la care „persoană” este clasa cea mai puternică și `obiectualitate × scor ≥ 0,3`; apoi NMS 0,45 numai între persoane (filtrarea înaintea NMS împiedică o cutie de alt tip să suprime o persoană); cutiile se limitează la imagine. Ordinea este deterministă.
- Pragurile 0,3 și 0,45 sunt **provizorii**, preluate din demo-ul upstream, neajustate pe datele SENTRA. Sunt configurabile în `PersonCounter`. Scorurile individuale nu sunt o încredere calibrată a numărului.

### Limitări de numărare

Persoanele ocluzate, mici, îndepărtate, întunecate sau înghesuite pot fi omise; afișele, ecranele, reflexiile sau manechinele pot fi numărate. Cadrul arată doar ce vede camera: nu se estimează acoperirea, ocuparea sau incertitudinea. Modelul poate greși cu încredere mare (în verificarea locală a decodării, o pagodă a ieșit „barcă” și o floare „gogoașă”).

### Intimitate și funcționare offline

Fără recunoaștere facială, biometrie, reidentificare, urmărire, decupaje de persoane sau acces la camere. Nu se încarcă imagini nicăieri și nu se scriu pe disc; cutiile se întorc doar la cerere (`include_boxes` / `--boxes`) și nu sunt identități. La rulare nu se descarcă nimic, iar telemetria ONNX Runtime este dezactivată prin apel explicit.

### Verificare smoke versus evaluare

`tests/test_vision.py` folosește inferență simulată (nu cere modelul). Separat, modelul real a fost rulat pe 10 decembrie 2026 pe patru intrări: două generate (gri uniform, forme geometrice) și `flower.jpg`, `china.jpg` din scikit-learn (CC BY 2.0, vezi `README.txt` de lângă ele). Toate au dat **0 persoane**. Pe această mașină (Intel Core 7 240H): inițializare circa 0,65 s, inferență repetată 22–27 ms, memorie de proces circa 101 MiB după încărcare și 132 MiB după inferență (vârf 152 MiB).

Verificarea smoke B2.1 a confirmat detecții de persoane pe două dintre cele trei imagini locale, cu o ratare completă pe imaginea cu iluminare din spate. Aceste imagini nu oferă dovezi de acuratețe și pot fi folosite doar pentru dezvoltare, după verificarea autorizării. [Protocolul B3.1](vision-evaluation.md) fixează planul pentru 20 de imagini de dezvoltare și 30 FINAL. Colectarea cu autorizare documentată și rularea formală rămân separate.

### Cerințe pentru integrare (G7)

Înainte ca un număr să ajungă în produs sunt necesare: sursă de imagini autorizată, cu bază legală și informare (M2/M4); schemă proprie pentru observații vizuale (`crowd.schema.json` nu are sursă de tip cameră și nu a fost modificat); mapare cameră–zonă și acoperire verificată; momentul capturii și regula de învechire; unitatea pentru incertitudine; licența ponderilor; evaluare pe imagini reprezentative; confirmare umană. `VisionCount` nu se convertește automat în `Observation`; un adaptor viitor trebuie să facă explicit această decizie.

### Demonstrație (M3.9-E1)

Scop: să arătăm că numărarea rulează offline și cum arată rezultatele și eșecurile. **Nu** măsoară acuratețea și nu se generalizează din câteva imagini.

**Condiții.** `.venv` cu `requirements-vision.txt` instalat și `models\vision\yolox_tiny.onnx` prezent (secțiunea de instalare). Demonstrația nu are nevoie de internet, de serviciul pornit sau de port.

**Imagini.** 5–8 imagini **noi**, într-un dosar în afara depozitului. Fie fotografii făcute pentru demonstrație, cu acordul informat al persoanelor care apar (fără minori și fără trecători neanunțați), fie imagini sintetice. Nu folosiți imagini din colecțiile existente, iar imaginile demonstrației nu devin apoi set de evaluare. JPEG sau PNG, cel mult 20 MiB și 20 de megapixeli (o fotografie de 50 MP este refuzată; HEIC nu este acceptat).

| Fișier | Situație | Ce se observă |
|---|---|---|
| `01_gol.jpg` | scenă fără persoane | 0 înseamnă „nimic detectat”, nu „zonă goală” |
| `02_unu.jpg` | o persoană, vizibilă complet | caz simplu |
| `03_mai_multe.jpg` | 3–8 persoane | comparație cu numărul uman |
| `04_ocluzie.jpg` | persoane parțial acoperite | pot fi omise |
| `05_lumina.jpg` | contralumină sau lumină slabă | pot fi omise; o ratare completă a mai apărut |
| `06_capcana.jpg` (opțional) | afiș sau manechin | poate fi numărat |
| `07_invalid.jpg` | fișier text redenumit în `.jpg` | `invalid_input`, fără număr |

**Înainte de rulare**, notați pentru fiecare imagine câte persoane vede un om. Apoi rulați o singură dată, cu pragurile implicite, și arătați toate rezultatele, inclusiv greșelile.

```powershell
Set-Location C:\SENTRA\ai-engine
$folder = "C:\SENTRA-demo"          # în afara depozitului
$provenance = "authorized_image"     # sau "synthetic"
Set-Content "$folder\07_invalid.jpg" "not an image"

Get-ChildItem $folder -File | Where-Object Extension -in ".jpg", ".jpeg", ".png" |
  Sort-Object Name | ForEach-Object {
    $r = & .\.venv\Scripts\python.exe -m sentra_ai.vision $_.FullName `
        --provenance $provenance --event-id 00000000-0000-4000-8000-000000000001 `
        --zone-id demo-zone --camera-ref demo-camera `
        --captured-at (Get-Date -Format "yyyy-MM-ddTHH:mm:sszzz") | ConvertFrom-Json
    [pscustomobject]@{ Imagine = $_.Name; Status = $r.status; Detectate = $r.visible_person_count; Motiv = $r.reason }
  } | Format-Table -AutoSize
```

Pentru o singură imagine, cu cutiile de detecție în JSON, folosiți comanda din „Utilizare” și adăugați `--boxes`. Codul de ieșire este 0 când există un număr, 1 când nu există și 2 pentru argumente greșite.

**Interpretare.** `ok` arată că inferența a rulat, nu că numărul este corect. Numărul reprezintă persoane detectate în acel cadru, nu ocuparea zonei. `coverage` rămâne `unverified`, iar scorurile cutiilor nu sunt încrederea numărului. Dacă modelul lipsește sau diferă, rezultatul este `model_unavailable` fără număr, niciodată 0.

**Ce trebuie să afișeze M2/M4** (în plus față de G7; neimplementat și neverificat):

- eticheta „persoane detectate într-o imagine”, niciodată „ocupare” sau „persoane în zonă”;
- `model_unavailable`, `invalid_input` și `inference_failed` ca „indisponibil”, nu ca 0;
- momentul capturii, vechimea, camera și „acoperire neverificată”;
- „acuratețe neevaluată” lângă număr și confirmare umană înainte de orice acțiune;
- niciun număr nu declanșează singur alerte, dispatch sau închideri și nu stabilește că o zonă e sigură.

### Rezultatul demonstrației (M3.9-E3)

Utilizatorul a rulat manual CLI-ul existent, cu modelul și pragurile neschimbate: `yolox_tiny` 0.1.1rc0, SHA-256 `427cc366d34e27ff7a03e2899b5e3671425c262ea2291f88bb942bc1cc70b0f7`, încredere 0,30, NMS IoU 0,45. Toate cele cinci imagini finale au dat `status=ok`.

| Scenariu | Număr uman | Detectat |
|---|---:|---:|
| Scenă goală | 0 | 0 |
| O persoană | 1 | 1 |
| Grup | 6 | 6 |
| Ocluzie | 6 | 5 |
| Lumină slabă | 1 | 1 |

Descriptiv: 4/5 imagini cu număr exact; total uman 14, detectat 13; MAE 0,20; RMSE aproximativ 0,447; eroare medie cu semn −0,20. Un fișier corupt, creat intenționat, a dat `invalid_input`, `visible_person_count=null`, `reason=decode_failed`: eșecul a fost tratat corect, fără număr.

**Ce înseamnă și ce nu.** Este o demonstrație funcțională mică, **nu** o evaluare: cinci imagini nu susțin nicio concluzie statistică despre acuratețe. Nu este un set înghețat, orb sau independent.

- Imaginea inițială de ocluzie, cu 13 persoane, nu s-a putut decoda. O înlocuire intermediară (11 detecții) a fost exclusă, fiindcă autorizarea nu era verificată.
- Imaginea finală de ocluzie a fost declarată licențiată de utilizator și are șase persoane vizibile. Numărul uman a fost stabilit prin inspecție vizuală **după** inferență.
- Autorizarea imaginilor este declarată de utilizator, nu verificată independent.
- Momentul capturii și datele evenimentului au fost valori fictive. Durata inferenței nu a fost măsurată.
- Licența ponderilor (redistribuire și utilizare operațională) rămâne neconfirmată.
- Evaluarea extinsă ([protocolul B3.1](vision-evaluation.md)) rămâne amânată. [Închidere M3.9](reports/m3_9_closure.md).

## Decizii de integrare deschise

| ID | De stabilit | Cu |
|---|---|---|
| G1 | Contractele nu au număr verificat de alocări active sau vechimea informației de încărcare | M2 |
| G2 | Coordonatele permit distanță geometrică; rămân deschise geometria zonelor, graful de deplasare, UUID-urile comune și aprobarea limitelor de precizie/vechime | M2, M4 |
| G3 | Aprobați rolurile, vocabularul calificărilor și cerințele per categorie, inclusiv politica medicală provizorie | echipa |
| G4 | Conveniți valorile `recommended_department` și `missing_fields` în analiza mesajelor; dispatch explică informațiile lipsă prin `reasons` | M2, M4 |
| G5 | Contractul propune persoane prin `staff_id`; modelarea echipelor rămâne deschisă | M2, M4 |
| G6 | Endpoint-uri pentru deduplicare, crowd, rutare, simulare, rezumate | M2, M4 |
| G7 | Schemă pentru observații crowd; unitatea pentru `uncertainty` | M2, M4 |
| G8 | Contractul nu transmite refuzuri sau excluderi per incident; M2 filtrează personalul înainte de apel și gestionează realocarea | M2 |
| SOS | Cum se reprezintă un SOS explicit | M1, M2 |

Contractele din `shared/` nu au fost modificate.

## Limitări

- Calea ML, dezactivată, păstrează extragerea veche a zonelor. Calea activă pe reguli recunoaște și porți și repere. Diferența rămâne datorie tehnică.

- Testele verifică respectarea contractelor și regulile; **nu măsoară acuratețea** pe mesaje reale.
- Datele de antrenare și evaluare sunt sintetice, de la un singur autor; nu există încă un set independent scris de oameni (vezi [ghidul](data/challenge/INDEPENDENT_GUIDE.md), țintă circa 150 de mesaje).
- Reguli bazate pe indicii locale: un mesaj scurt, o negație la distanță, un reper necunoscut sau un context mixt pot produce omisiuni și alarme false. Regulile sunt consultative.
- Datorie tehnică M3.2: criterii ML neîndeplinite, selecție clasică dezechilibrată la egalitate și TF-IDF comun în fold-urile interne de calibrare. Encoderul poate produce rezultate dependente de lot și are măsurători de latență divergente. Artefactele sunt păstrate ca dovezi istorice.
- `httpx2` instalat în mediul de dezvoltare poate schimba backend-ul Starlette TestClient. Pentru verificări reproductibile, porniți dintr-un mediu curat cu `requirements-dev.txt`. Serviciul rules-only folosește `requirements.txt` și nu are nevoie de encoder.
- Testul offline blochează conexiunile externe la nivel de serviciu. Nu înlocuiește testul offline complet SENTRA (BLE, gateway, backend, dashboard).
- Instalarea pe o mașină fără internet nu este încă pregătită.
