# SignalR — propunere v0.1

Hub propus: `/hubs/operations`. Autentificare și abonare la grupuri de eveniment/departament validate de server; clientul nu decide singur autorizarea.

| Eveniment server → client | Payload |
|---|---|
| IncidentCreated | Obiect conform incident.schema.json |
| IncidentUpdated | Snapshot complet conform incident.schema.json, cu version crescător |
| StaffUpdated | Obiect conform staff.schema.json |
| MessageReceived | Obiect conform message.schema.json |
| AiAnalysisSuggested | Obiect conform ai-analysis.schema.json |
| CrowdForecastUpdated | Obiect conform crowd.schema.json |

Scrierile P0 trec prin REST și politicile backend. Nu există metode SignalR care ocolesc autorizarea sau confirmarea umană.

Clientul ignoră snapshoturi cu version mai mic sau egal pentru aceeași entitate. După reconectare reîncarcă lista REST; nu presupune că a primit toate evenimentele. Timestampul și starea conexiunii rămân vizibile. Aceste mesaje nu reprezintă ACK BLE sau acceptare umană.

Evenimente pentru telemetrie, escaladări dedicate și replay incremental se vor specifica în comun. Numele de mai sus nu sunt încă implementate.
