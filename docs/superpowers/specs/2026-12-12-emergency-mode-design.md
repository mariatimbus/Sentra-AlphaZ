# Emergency mode and Living QR (approved 2026-12-12)

**Why:** reporting in the dark, in a crowd, under stress, with one hand; and a position when GPS is missing or wrong.

**Built (web):** `apps/web/src/emergency/`. Red button at the top of the function list (`#emergency`): SOS by 2 s hold, four quick reports with 3 s undo, last scanned zone and its age, honest sending state (Waiting, Sent, Confirmed, Expired, Refused). Reports are kept on the phone and retried; SOS expires after 1 h, others after 2 h, as on Android. Printable codes at `#zone-codes`.

**Zone code:** `SENTRA:Z:<short name>`, readable offline; the short name can be typed. New location source `qr` (web, contract, backend).

**Approaches:** web first (chosen: can be shown now); Android (needed for Bluetooth to the gateway and background sending; later, with its owner).

**Limits:** no service worker, so the app must already be open when the network drops; the camera needs HTTPS; a photographed code can be scanned from elsewhere.

**Next, not built:** Silence Protocol (needs periodic signals from phones, which a web page cannot send when locked).
