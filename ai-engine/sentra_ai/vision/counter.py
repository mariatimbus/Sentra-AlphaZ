"""Count the people detected in one still image, offline and on the CPU.

A VisionCount is what a detector saw in one picture. It is not zone occupancy,
has no identities and is not an input to any other engine. A failure carries
no count: it is never reported as zero people.
"""
import hashlib
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from uuid import UUID

from .image import INPUT_SIZE, InvalidImage, letterbox, load_image
from .postprocess import OUTPUT_SHAPE, InvalidOutput, person_detections

MODEL_NAME = "yolox_tiny"
MODEL_VERSION = "0.1.1rc0"
# Recorded locally from the official release download; upstream publishes no
# checksum. Never recompute this to make a failing file load.
EXPECTED_SHA256 = "427cc366d34e27ff7a03e2899b5e3671425c262ea2291f88bb942bc1cc70b0f7"
EXPECTED_BYTES = 20_219_662
DEFAULT_MODEL_PATH = (Path(__file__).resolve().parents[2]
                      / "models" / "vision" / "yolox_tiny.onnx")

CONFIDENCE_THRESHOLD = 0.3  # provisional: upstream demo visualisation default
NMS_IOU_THRESHOLD = 0.45  # provisional: upstream demo value
# Above this the image is outside what this experiment is meant for. Staying
# below it says nothing about accuracy or about how dense the scene is.
EXPERIMENTAL_MAX_COUNT = 30

PROVENANCES = ("synthetic", "authorized_image")
COUNTED = ("ok", "outside_experimental_range")
FAILED = ("model_unavailable", "invalid_input", "inference_failed")
LIMITATIONS = (
    "people_detected_in_one_image_not_zone_occupancy",
    "camera_coverage_unverified",
    "occluded_small_distant_or_densely_packed_people_can_be_missed",
    "false_detections_possible",
    "detection_scores_are_not_count_confidence",
    "counting_accuracy_not_evaluated",
)


@dataclass(frozen=True)
class VisionCount:
    status: str
    event_id: str
    zone_id: str
    camera_ref: str  # an opaque label, never a stream address
    captured_at: datetime  # supplied by the caller, timezone-aware
    provenance: str
    visible_person_count: int | None  # None unless a count was produced
    confidence_threshold: float
    nms_iou_threshold: float
    model_sha256: str | None  # None when no verified model was loaded
    reason: str | None = None  # fixed code for a failure
    model_name: str = MODEL_NAME
    model_version: str = MODEL_VERSION
    coverage: str = "unverified"  # nothing here can verify it
    limitations: tuple[str, ...] = LIMITATIONS
    # (x1, y1, x2, y2, score) in the upright image; only on request, not stored.
    boxes: tuple[tuple[float, ...], ...] | None = None

    def __post_init__(self):
        _check_metadata(self.event_id, self.zone_id, self.camera_ref,
                        self.captured_at, self.provenance)
        if self.coverage != "unverified":
            raise ValueError("coverage cannot be verified by this component")
        count = self.visible_person_count
        if self.status in FAILED:
            if count is not None or self.boxes is not None or not self.reason:
                raise ValueError("a failure carries a reason and no count")
        elif self.status in COUNTED:
            if type(count) is not int or count < 0:
                raise ValueError("count must be a non-negative integer")
            outside = count > EXPERIMENTAL_MAX_COUNT
            if outside != (self.status == "outside_experimental_range"):
                raise ValueError("status does not match the count")
        else:
            raise ValueError("unknown status")


def _check_metadata(event_id, zone_id, camera_ref, captured_at, provenance):
    try:
        UUID(event_id)
    except (TypeError, ValueError, AttributeError):
        raise ValueError("event_id must be a UUID string") from None
    for value in (zone_id, camera_ref):
        if not isinstance(value, str) or not value.strip() or len(value) > 128:
            raise ValueError("zone_id and camera_ref must be short non-empty strings")
    if "://" in camera_ref or "@" in camera_ref:
        raise ValueError("camera_ref must be a label, not an address")
    if not isinstance(captured_at, datetime) or captured_at.utcoffset() is None:
        raise ValueError("captured_at must be a timezone-aware datetime")
    if provenance not in PROVENANCES:
        raise ValueError("provenance must be synthetic or authorized_image")


class _Unavailable(Exception):
    pass


def _new_session(model: bytes):
    import onnxruntime

    onnxruntime.disable_telemetry_events()
    return onnxruntime.InferenceSession(model, providers=["CPUExecutionProvider"])


def _signature(nodes) -> list[tuple]:
    return [(node.name, list(node.shape), node.type) for node in nodes]


class PersonCounter:
    """Loads the pinned model on first use and keeps it. Nothing is downloaded."""

    def __init__(self, model_path: Path | str = DEFAULT_MODEL_PATH, *,
                 confidence_threshold: float = CONFIDENCE_THRESHOLD,
                 nms_iou_threshold: float = NMS_IOU_THRESHOLD):
        for value in (confidence_threshold, nms_iou_threshold):
            if type(value) not in (int, float) or not 0 < value < 1:
                raise ValueError("thresholds must be between 0 and 1")
        self._model_path = Path(model_path)
        self._confidence = float(confidence_threshold)
        self._iou = float(nms_iou_threshold)
        self._session = None
        self._lock = threading.Lock()

    def load(self) -> str | None:
        """Load the model if needed; return None, or why it is unavailable."""
        try:
            self._load()
        except _Unavailable as error:
            return str(error)
        return None

    def _load(self):
        with self._lock:
            if self._session is None:
                self._session = self._open_session()
            return self._session

    def _open_session(self):
        try:
            import PIL.Image  # noqa: F401  (fail here rather than on first image)
        except ImportError:
            raise _Unavailable("dependency_missing") from None
        try:
            with self._model_path.open("rb") as handle:
                model = handle.read(EXPECTED_BYTES + 1)
        except FileNotFoundError:
            raise _Unavailable("artifact_missing") from None
        except OSError:
            raise _Unavailable("artifact_unreadable") from None
        if len(model) != EXPECTED_BYTES:
            raise _Unavailable("artifact_size_mismatch")
        if hashlib.sha256(model).hexdigest() != EXPECTED_SHA256:
            raise _Unavailable("artifact_digest_mismatch")
        try:
            # The verified bytes are what gets loaded, not the path again.
            session = _new_session(model)
            providers = session.get_providers()
            inputs = _signature(session.get_inputs())
            outputs = _signature(session.get_outputs())
        except ImportError:
            raise _Unavailable("dependency_missing") from None
        except Exception:
            raise _Unavailable("session_failed") from None
        if providers != ["CPUExecutionProvider"]:
            raise _Unavailable("unexpected_provider")
        if (inputs != [("images", [1, 3, INPUT_SIZE, INPUT_SIZE], "tensor(float)")]
                or outputs != [("output", list(OUTPUT_SHAPE), "tensor(float)")]):
            raise _Unavailable("model_signature_mismatch")
        return session

    def count(self, image, *, event_id: str, zone_id: str, camera_ref: str,
              captured_at: datetime, provenance: str,
              include_boxes: bool = False) -> VisionCount:
        """Count detected people in `image` (a local file path or encoded bytes).

        The caller must be authorized to process the image and states its
        provenance. Bad metadata raises ValueError before anything is read.
        """
        _check_metadata(event_id, zone_id, camera_ref, captured_at, provenance)
        digest = None

        def result(status, count=None, reason=None, boxes=None):
            return VisionCount(
                status=status, event_id=event_id, zone_id=zone_id,
                camera_ref=camera_ref, captured_at=captured_at,
                provenance=provenance, visible_person_count=count,
                confidence_threshold=self._confidence,
                nms_iou_threshold=self._iou, model_sha256=digest,
                reason=reason, boxes=boxes)

        try:
            session = self._load()
        except _Unavailable as error:
            return result("model_unavailable", reason=str(error))
        digest = EXPECTED_SHA256
        try:
            rgb = load_image(image)
            tensor, ratio = letterbox(rgb)
        except InvalidImage as error:
            return result("invalid_input", reason=error.code)
        height, width = rgb.shape[:2]
        try:
            output = session.run(["output"], {"images": tensor})[0]
            detections = person_detections(
                output, ratio, width, height, self._confidence, self._iou)
        except InvalidOutput:
            return result("inference_failed", reason="output_invalid")
        except Exception:
            return result("inference_failed", reason="runtime_error")
        count = len(detections)
        status = "ok" if count <= EXPERIMENTAL_MAX_COUNT else "outside_experimental_range"
        return result(status, count=count,
                      boxes=tuple(detections) if include_boxes else None)
