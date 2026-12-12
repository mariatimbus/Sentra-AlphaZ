# Line-up risk estimate (approved 2026-12-12)

**Why:** plan medics and security per stage and half hour before the night starts.

**Built (web only):** `apps/web/src/risk/` (timetable with sources, genre assignments, model and rule tables) and Admin → Line-up risk.

**Model:** stage size × fill by hour × late-night factor × genre profile (energy, mosh pit, alcohol), = load. Medics and security are load divided by a visible ratio (with a minimum); the level compares each half hour with the same stage’s median.

**Approaches:** (1) rules in the web app, chosen: works offline, every number readable; (2) in the AI engine: not merged yet; (3) a trained model: there is no incident history to train on.

**Not claimed:** nothing is calibrated; no audience age or streaming data; stage sizes, genres and staffing numbers are our assumptions and need the organiser's plan.

**Later:** calibrate against real incident history; organiser-editable rule table; live comparison with what actually happens.
