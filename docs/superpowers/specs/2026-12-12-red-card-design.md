# Digital red card (approved 2026-12-12)

**Why:** stopping a show today means people running between stage, desk and security. One press must reach all of them, and the stop decision must be gathered in seconds, with exact times.

**Flow:** a long press (2 s) raises a card for a stage. Stage manager, sound, lights, screens, safety officer, security chief, commander and the security responders in that area get a full-screen alarm with sound, vibration and a notification, and each confirms receipt. The stop is definitive when 3 people in 3 different roles among commander, safety officer, stage manager and security chief have voted; raising the card is the first vote. Every step is stored with the hub's time.

**Approaches:** hub-side records and quorum (chosen: one source of truth, works on the venue network); quorum on the phones over the mesh (no hub needed, but conflicting views of who voted); a chat channel (nothing enforces the quorum).

**My choices, open to change:** only the four voting roles may raise; one open card per stage; the person who raised it, or the commander, may stand it down with a reason before the quorum; no "resume" step.

**Limits:** alarms reach a console only while it is open (also in the background); a locked phone or a closed tab gets nothing. Nothing goes over the BLE gateway yet. The written Showstop plan of the event names who may stop; this software does not replace it.

**Demo:** without a hub the console simulates the roles; "Acting as" switches between them.
