# Fotografie → incident

În **Report incident → Photo → incident**, staff-ul poate face o poză cu camera
telefonului sau alege o imagine. Funcția este în clientul React și în clientul
iOS Capacitor, nu în aplicația Kotlin separată din `apps/mobile`.

## Flux

1. Fotografia este decodată local și redimensionată la maximum 1280 px.
2. MediaPipe BlazeFace detectează fețe în imagine și în tile-uri suprapuse.
   Zonele detectate, extinse în jurul feței, sunt pixelate puternic și estompate.
   Dacă detectorul nu poate porni, întreaga imagine este mascată.
3. Imaginea protejată este analizată într-un Web Worker prin Transformers.js /
   ONNX Runtime WASM. Modelul CLIP cuantizat compară cinci descrieri:
   foc/fum, bătaie, persoană căzută, scurgere și scenă fără urgență vizibilă.
4. O sugestie suficient de separată de alternative completează categoria,
   prioritatea și descrierea. Rezultatele ambigue cer completare manuală.
5. Staff-ul verifică previzualizarea și raportul, maschează manual zone omise
   prin atingere sau maschează întreaga fotografie, apoi confirmă revizuirea.
   Abia după aceasta se poate apăsa **Create**.

| Sugestie | Categoria din raport | Prioritate inițială |
|---|---|---|
| Foc / fum | fire_safety | critical |
| Bătaie | security | urgent |
| Persoană căzută | medical | critical |
| Scurgere | infrastructure | urgent |

Aceste priorități sunt reguli ale aplicației, nu concluzii medicale sau o evaluare
certificată a pericolului. Toate câmpurile pot fi corectate înainte de trimitere.
O scurgere suspectă de combustibil, de exemplu, trebuie escaladată de staff.
Scorul CLIP este relativ la etichetele comparate, nu probabilitate calibrată.
Un singur cadru poate confunda o bătaie cu sportul sau o persoană căzută cu cineva
care se odihnește. Nu există validare de acuratețe pe incidente de festival.

## Date și protecție

- Nu se trimite fotografia către hub, Supabase sau un API de inferență.
  **Create** folosește ruta existentă și trimite doar raportul text confirmat.
- Originalul nu este afișat sau persistat de aplicație. Previzualizarea JPEG
  este recodată prin canvas, fără metadatele EXIF/GPS ale fișierului original.
- O copie protejată poate fi salvată explicit după revizuire. Nu este atașament
  al incidentului. Originalul deja existent în galeria telefonului nu este șters.
- Detectorul poate rata fețe, mai ales mici sau ascunse. Există mascări manuale
  și opțiunea de mascare a întregii imagini; nici acestea nu elimină automat
  toate indiciile de identificare dintr-o scenă.
- Estomparea fețelor nu garantează singură conformitatea GDPR. Organizatorul
  trebuie să stabilească temeiul prelucrării, accesul, informarea și retenția.
  Vezi [Comisia Europeană despre date identificabile și anonimizare](https://commission.europa.eu/law/law-topic/data-protection/information-business-and-organisations/application-gdpr_en).

## Modele și runtime

- [Transformers.js](https://huggingface.co/docs/transformers.js/index),
  `onnx-community/TinyCLIP-ViT-8M-16-Text-3M-YFCC15M-ONNX`, q8, revizia fixată
  `9463a9c508a344c837ffefe9d724f3827bf2dc79`.
  Greutățile q8 au aproximativ 24,3 MB, plus fișierele tokenizer/config.
  Greutățile se descarcă prin HTTPS de pe Hugging Face la prima utilizare și
  sunt cache-uite de bibliotecă acolo unde browserul permite. Necesită memorie
  disponibilă; ștergerea/evacuarea cache-ului impune o nouă descărcare.
- [MediaPipe Face Detector](https://developers.google.com/edge/mediapipe/solutions/vision/face_detector),
  BlazeFace short range float16 v1, inclus în `public/vision/blaze-face.tflite`.
- `predev` și `prebuild` copiază runtime-urile WASM/JS instalate din npm în
  `public/vision/`. Aceste fișiere generate sunt ignorate de Git și sunt incluse
  în build și în pachetul iOS. Nu se încarcă scripturi runtime de pe un CDN.

```sh
cd apps/web
npm ci
npm test
npm run build
npm run test:e2e
npm run ios:sync
```

Verificare cu modele reale (necesită conturile demo locale și două fotografii):

```sh
FACE_FIXTURE=/cale/portret.jpg FIRE_FIXTURE=/cale/foc.jpg node scripts/verify-photo.mjs
```

Fixture-urile folosite la verificare nu sunt fotografii ale staff-ului:
[portretul de test MediaPipe](https://storage.googleapis.com/mediapipe-assets/portrait.jpg)
și [Bonfire Flames.JPG](https://commons.wikimedia.org/wiki/File:Bonfire_Flames.JPG),
He Who Laughs Last, public domain. Două imagini sunt un smoke test al fluxului,
nu un benchmark de recunoaștere a incidentelor.

## Verificare — 12 decembrie 2026

- 32 de teste unitare și 4 teste în browser trecute în checkout-ul izolat.
- Modelele reale au mascat fețele portretului de test; clasificatorul a cerut
  completare manuală pentru portret și a propus fire_safety / critical pentru
  fotografia cu foc. Raportul astfel completat a fost creat în simulare.
- Testele verifică blocarea înainte de revizuire, mascarea completă la eroare,
  resetarea revizuirii după o nouă mascare și absența fotografiei din cererile trimise.
- Build web reușit; build iOS Debug/arm64 fără semnare reușit.
- Interfața foto a fost verificată în Chromium la 390 × 844. Camera, performanța
  și inferența pe un iPhone fizic rămân de verificat. Nu s-a măsurat acuratețea
  pentru bătăi, persoane căzute sau scurgeri.
