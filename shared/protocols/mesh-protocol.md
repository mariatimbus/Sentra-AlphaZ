# Mesh — semantică propusă v0.1

Overlay BLE la nivelul aplicației; nu presupune Bluetooth Mesh standard. Schema Message descrie obiectul aplicației, nu pachetul BLE.

Envelope de negociat R + M: protocol_version, message_id, event_id, sender_id, recipient/channel, type, priority, created_at, expires_at, hop_limit, payload, key_id, authentication_tag. ID-ul mesajului este stabil pe toate hop-urile. Event_id delimitează evenimentul; autentificarea trebuie verificată înainte de procesare.

- Persistă înainte de trimitere; deduplicare după event_id + message_id.
- Fiecare retransmitere consumă un hop; expirarea și limita de hop-uri opresc propagarea. Nu deduce livrarea din retransmitere.
- Stări aplicație: queued → relayed → delivered → read (opțional); separat expired/failed. Store-and-forward și retry controlat păstrează mesajele în lipsa unei căi.
- ACK tehnic referă message_id, recipient_id și timestamp; numai ACK-ul destinației confirmă livrarea către acel destinatar. ACK pentru broadcast/canale necesită politică comună.
- Acceptarea umană a unui incident este o comandă distinctă, autorizată și auditată.
- Gateway-ul validează, autentifică și sincronizează idempotent către hub. Nu transformă BLE-only în acces implicit la internet.
- Cheile sunt gestionate cu biblioteci standard și Android Keystore; nu se inventează criptografie. Anti-replay trebuie să includă ID-uri, expirare și politica de ceasuri decalate.

Limite, fragmentare, wire encoding și autentificare sunt de stabilit și testat fizic înainte ca protocolul să fie considerat implementabil. Fără cale de rețea, livrarea nu este garantată.
