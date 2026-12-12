# Demo SENTRA cu două telefoane

`sentra-two-phones.mp4` este o prezentare 1920 × 1080 cu două interfețe mobile
ale aplicației reale: harta și detaliile incidentelor pe primul ecran, chatul pe al doilea.
Sunt capturi în browser în rame de telefon, cu date simulate, acces guest doar
pentru citire. Nu reprezintă un test Bluetooth, o conversație transmisă între
două dispozitive sau o captură din simulatorul iOS.

Reînregistrare:

```sh
cd apps/web
npm ci
npx playwright install chromium
npm run build
npm run preview -- --host 127.0.0.1 --port 4173
# În alt terminal, din apps/web (necesită ffmpeg în PATH):
npm run demo:record
```

`DEMO_URL` poate selecta alt server. Scena se află în `scripts/demo/two-phones.html`,
iar înregistrarea și exportul MP4 în `apps/web/scripts/record-demo.mjs`.
