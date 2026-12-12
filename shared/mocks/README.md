# Mock-uri sintetice

Toate fișierele din acest director sunt fixture-uri fictive pentru dezvoltare independentă. UUID-urile sunt stabile și referințele sunt comune între fișiere. Data fixă nu reprezintă date live; interfața trebuie să poată arăta date stale.

`incidents`, `staff`, `messages`, `predictions`, `ai-analysis` sunt liste. `dispatch` este un singur răspuns conform schemei `Dispatch` din `../api/ai.openapi.yaml`. Restul folosesc schemele din `../contracts/`. Coordonatele lipsă rămân null; zona este cunoscută. Confidence null înseamnă nevalidat.

Nu importați automat fixture-urile în mediul live. Folosiți un mod demo distinct. Nu reprezintă rezultate AI sau măsurători BLE.
