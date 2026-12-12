# Local face detector

`blaze-face.tflite`: MediaPipe BlazeFace short-range, float16, version 1.

Source: https://storage.googleapis.com/mediapipe-models/face_detector/blaze_face_short_range/float16/1/blaze_face_short_range.tflite

Documentation and model details: https://developers.google.com/edge/mediapipe/solutions/vision/face_detector

SHA-256: `b4578f35940bf5a1a655214a1cce5cab13eba73c1297cd78e1a04c2380b0152f`.
The build checks this digest before packaging the model.

The `face/` and `ort/` runtime directories are generated from the pinned npm
dependencies by `scripts/prepare-vision.mjs`; do not commit generated runtimes.
The scene classifier's pinned TinyCLIP model downloads separately on first use.
