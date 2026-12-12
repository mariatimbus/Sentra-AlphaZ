# YOLOX-Tiny visible-person evaluation protocol

Protocol `sentra-vision-b3-v1` is frozen for B3.1. M3-22 asks for a demo on authorized or synthetic data without facial identification. This protocol prepares descriptive research evidence. It does not set an official acceptance gate.

## Local dataset and custody

Keep all images, populated manifests, annotation notes, consent or license records, and per-image outputs private. Keep images in `data/vision/smoke/`, `data/vision/development/` or `data/vision/final/`. Git ignores the parent directory. Leave the existing three smoke photos in place. If authorization is independently established, use them only as development material. Treat any earlier informal smoke counts as preliminary visual checks, not ground truth.

Collect 20 development and 30 FINAL images from authorized or synthetic sources. One primary stratum per image applies in either split. FINAL quotas are fixed.

| Primary stratum | Verified count or entire uncertainty range | FINAL |
|---|---|---:|
| Empty | 0 | 5 |
| Sparse | 1–10 | 8 |
| Moderate | 11–30 | 8 |
| Dense | More than 30 | 4 |
| Challenging lighting | Any count with backlight, silhouette, night or stage lighting | 5 |

Lighting-primary images count once toward these quotas. Any image may also carry secondary tags `backlight`, `silhouette`, `night`, `stage_lighting`, `occlusion`, `distant_people`, `elevated_view`, `low_resolution`, `motion_blur`, `reflections`, or `depicted_people`. Tag groups overlap, and small groups are descriptive only.

For each image, an authorized custodian records permission or reuse terms, source provenance and scene family before partitioning. Public availability alone does not establish permission. Use permission covering this specific local evaluation or a suitably licensed or synthetic source and record the evidence. Keep consent records and any identifying details in separate local storage. Do not scrape, automatically download or upload photos to external services. Use no facial recognition, biometric identification or tracking. A reference in the manifest is a declaration, and the custodian verifies the underlying authorization.

Assign related captures, adjacent video frames, crops, recompressions and other near-duplicates to the same scene family before splitting. A reviewer checks the authorized images and scene records locally for these relationships, including the three smoke scenes. Choose independent scenes within each split where practical. The validator rejects cross-partition families, repeated paths, repeated byte hashes and FINAL copies of the three smoke files. SHA-256 cannot detect resized, re-encoded or visually similar images. Manual review remains required.

The custodian keeps FINAL labels and files out of threshold tuning. The development operator receives only development images and labels. Before comparing thresholds, the custodian freezes the private combined manifest and records the validated `Dataset.final_digest` separately. The digest covers FINAL labels, metadata, paths, protocol identifier and image bytes. It is an integrity reference. Authorization and access control remain with the custodian. Revalidate the combined manifest after threshold selection and verify it against the earlier digest before the one approved FINAL run. Freeze the chosen threshold and pinned model alongside that approval. A changed FINAL corpus requires a documented new evaluation, without choosing changes based on results.

## Annotation rules

Count each distinct real person visible directly in the frame once. Use visible heads, torsos or partial bodies when the available evidence identifies one person clearly. A distant figure counts if discernibly human. For severe occlusion or edge truncation, count clearly identifiable people and record any unresolved figure in the uncertainty range. Avoid counting disconnected body parts twice. Exclude reflections, posters, screens and statues. If someone appears directly and in a reflection, count the direct view once. Exclude reflection-only figures under this protocol.

Two reviewers independently label each image before inference and keep disagreements in a private annotation log. They reconcile disagreements by reviewing the image together or asking a third reviewer. Record the initial counts, reason and adjudication outcome locally. Use `verified` with `uncertainty: null` for adjudicated exact counts. Unresolved plausible alternatives require `uncertain` with inclusive minimum and maximum, a reason, and a best-supported expected count within that range. Unfinished annotation stays outside the validated evaluation manifest. Model detections never establish or resolve ground truth.

## Manifest and harness

Start with [the empty template](config/vision-manifest.template.json) and save populated copies under the ignored `data/vision/` directory. The following illustrates a schema row only.

```json
{
  "image_id": "img-001",
  "path": "development/img-001.jpg",
  "partition": "development",
  "scene_family_id": "scene-001",
  "provenance": "synthetic",
  "authorization_ref": "local:provenance-record-id",
  "expected_count": 1,
  "uncertainty": null,
  "primary_stratum": "sparse",
  "condition_tags": [],
  "annotation_status": "verified"
}
```

For an uncertain row, use the object `{"minimum": 1, "maximum": 2, "note": "reason"}`. IDs are opaque and ASCII. Use `authorized_image` for approved real photos. Paths are forward-slash relative to the vision root, with one simple filename and JPEG or PNG bytes. The validator checks required fields, authorization presence, partitions, count/stratum consistency, encoded file type and size, exact image digests, and regular unlinked paths. It opens only manifest-listed images and the fixed smoke allowlist. Use a private, stable local directory under the caller’s control.

`validate_manifest(json.loads(...))` checks the supplied manifest and returns a `Dataset`. No model runs during validation. Later, `evaluate(dataset, "development")` uses the pinned YOLOX-Tiny, confidence 0.30 and NMS 0.45. A future `evaluate(dataset, "final", confidence=..., approved_final_digest=...)` requires all quotas and the previously recorded digest. There is no automatic evaluation or threshold loop. The evaluator checks the image digest again on the bytes it passes to `PersonCounter`. Reports contain opaque IDs, statuses and measurements, without paths, images, boxes or authorization references.

## Frozen metrics and provisional targets

- Every image in the partition is in the availability denominator. Report status counts and available/total and failed/total overall and per group. `outside_experimental_range` is an available count and is separately tallied. Failure has no predicted count.
- With verified labels and available inference, signed error is detected minus expected. Report mean absolute error, mean signed error, root mean squared error, exact count rate, within-one rate, under-count rate and over-count rate. Mean relative absolute error is the mean of absolute error divided by each positive expected count.
- Empty false-positive rate is available verified empty images with a positive detection count divided by all available verified empty images. The nonempty complete-miss rate is available verified nonempty images with zero detections divided by all available verified nonempty images. Report verified totals and scored denominators. A zero denominator is unavailable.
- Uncertain labels do not contribute point-error or miss rates. Report uncertain total, available and within the inclusive label range separately. Report overall, primary-stratum and condition-tag metrics. A subset with successful inference never substitutes for the full-partition availability assessment.
- Time one model initialization and one separate in-memory synthetic warm-up. Warm end-to-end p50 and p95 use nearest rank over successful timed cases after a successful warm-up. The timed interval includes local read, hash check, decode, preprocessing, CPU inference and postprocessing. It is not model-only latency. Run in a fresh process and record host, Python/ONNX/Pillow versions and CPU configuration. On Windows the harness reports lifetime peak working set in bytes. Unavailable memory data remains unavailable.

The proposed targets are at least four of the five empty-primary FINAL scenes returning zero detections, sparse-primary MAE at most 1.5 people, moderate-primary mean relative absolute error at most 25%, warm CPU end-to-end p95 at most 300 ms, and peak process working set approximately 500 MB (decimal). Failures never count as a successful empty result. If unverified labels or failures leave incomplete coverage, show the measured subset and mark the affected target inconclusive unless a fixed-denominator target is demonstrably met or missed. Dense and difficult-light results are descriptive. This sample does not establish real-world crowd-monitoring reliability.

## Development-only threshold policy

Keep confidence **0.30** and NMS **0.45** as the baseline. The later development-only candidate grid is **0.20, 0.25, 0.30, 0.35** with NMS fixed. Run each candidate on the same 20 development images. Require verified empty and nonempty scenes with at least four verified empty images for threshold selection. Disqualify candidates with inference failures or empty-scene false-positive rate above 25%. Minimize `verified MAE + 2 × empty false-positive rate`. Break ties by lower nonempty complete-miss rate, then lower over-count rate, then proximity to 0.30, then higher confidence. Report under- and over-count rates and signed error for all candidates. MAE penalizes errors in both directions. If minimum evidence or candidate constraints are unmet, retain 0.30 and report why. Do not tune against the backlit smoke failure alone or use FINAL in selection. No threshold trials are run in B3.1.

## Interpretation and integration

Successful inference means the detector returned a count, including zero. It does not establish the number of people actually in the image. Actual visible people in an image do not establish total zone occupancy. `VisionCount` remains separate from Crowd `Observation` and is not an input to density, forecasting, risk alerts, dispatch, routing or escalation. M4 must show coverage as unverified. G7, authorized camera coverage, observation provenance, retention and any camera-to-zone mapping remain unresolved.
