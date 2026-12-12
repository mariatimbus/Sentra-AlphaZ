"""Optional vision counting. Inference is mocked: no model file and no photos.

The real model is exercised only by the separate smoke run described in the
README; nothing here says anything about counting accuracy.
"""
import hashlib
import io
import json
import socket
import struct
import subprocess
import sys
import zlib
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("PIL")
from PIL import Image  # noqa: E402

from sentra_ai.crowd.density import Observation  # noqa: E402
from sentra_ai.vision import PersonCounter, VisionCount, counter, image, postprocess  # noqa: E402
from sentra_ai.vision.__main__ import main  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
META = dict(
    event_id="6f1b2c3d-4e5f-4a6b-8c9d-0e1f2a3b4c5d",
    zone_id="zone-synthetic-1",
    camera_ref="cam-synthetic-1",
    captured_at=datetime(2026, 7, 1, 18, 0, tzinfo=timezone.utc),
    provenance="synthetic",
)


# --- helpers -----------------------------------------------------------------

def encoded(size=(416, 416), mode="RGB", colour=0, fmt="PNG", **save):
    buffer = io.BytesIO()
    Image.new(mode, size, colour).save(buffer, format=fmt, **save)
    return buffer.getvalue()


def empty_output():
    return np.zeros(postprocess.OUTPUT_SHAPE, dtype=np.float32)


def put(output, cx, cy, w, h, objectness=0.9, score=0.8, cls=0, stride=8):
    """Write one raw anchor that decodes to the given box in input pixels."""
    size = 416 // stride
    gx, gy = int(cx // stride), int(cy // stride)
    offset = sum((416 // s) ** 2 for s in postprocess.STRIDES if s < stride)
    row = output[0, offset + gy * size + gx]
    row[:4] = cx / stride - gx, cy / stride - gy, np.log(w / stride), np.log(h / stride)
    row[4] = objectness
    row[5 + cls] = score
    return output


class FakeSession:
    def __init__(self, output=None, error=None, providers=None, input_shape=None):
        self.output = empty_output() if output is None else output
        self.error = error
        self.providers = providers or ["CPUExecutionProvider"]
        self.input_shape = input_shape or [1, 3, 416, 416]
        self.feeds = []

    def get_providers(self):
        return self.providers

    def get_inputs(self):
        return [SimpleNamespace(name="images", shape=self.input_shape, type="tensor(float)")]

    def get_outputs(self):
        return [SimpleNamespace(name="output", shape=[1, 3549, 85], type="tensor(float)")]

    def run(self, names, feeds):
        if self.error:
            raise self.error
        self.feeds.append(feeds["images"])
        return [self.output]


@pytest.fixture
def artifact(tmp_path, monkeypatch):
    """A stand-in model file whose size and digest are the expected ones."""
    content = b"stand-in model bytes"
    path = tmp_path / "model.onnx"
    path.write_bytes(content)
    monkeypatch.setattr(counter, "EXPECTED_BYTES", len(content))
    monkeypatch.setattr(counter, "EXPECTED_SHA256", hashlib.sha256(content).hexdigest())
    return path


@pytest.fixture
def make(artifact, monkeypatch):
    """A counter whose session returns the given output."""
    def build(output=None, **options):
        session = FakeSession(output, **options)
        loads = []
        monkeypatch.setattr(
            counter, "_new_session", lambda model: loads.append(model) or session)
        built = PersonCounter(artifact)
        built.session, built.loads = session, loads
        return built
    return build


def run(subject, source=None, **changes):
    return subject.count(encoded() if source is None else source, **{**META, **changes})


# --- preprocessing -----------------------------------------------------------

def test_tensor_is_bgr_float32_in_0_255():
    tensor, ratio = image.letterbox(image.load_image(encoded(colour=(255, 10, 0))))
    assert tensor.shape == (1, 3, 416, 416) and tensor.dtype == np.float32
    assert ratio == 1.0
    assert tensor[0, :, 0, 0].tolist() == [0.0, 10.0, 255.0]


def test_aspect_ratio_is_kept_and_padding_is_bottom_right():
    tensor, ratio = image.letterbox(image.load_image(encoded((832, 416), colour=(0, 0, 0))))
    assert ratio == 0.5
    assert (tensor[0, :, :208, :] == 0).all() and (tensor[0, :, 208:, :] == 114).all()
    tensor, ratio = image.letterbox(image.load_image(encoded((104, 208), colour=(0, 0, 0))))
    assert ratio == 2.0
    assert (tensor[0, :, :, :208] == 0).all() and (tensor[0, :, :, 208:] == 114).all()


@pytest.mark.parametrize("mode, colour, expected", [
    ("L", 77, [77, 77, 77]),
    ("RGBA", (200, 100, 50, 0), [114, 114, 114]),
    ("RGBA", (200, 100, 50, 255), [200, 100, 50]),
    ("LA", (30, 255), [30, 30, 30]),
])
def test_grayscale_and_alpha_become_rgb(mode, colour, expected):
    rgb = image.load_image(encoded((8, 8), mode, colour))
    assert rgb.shape == (8, 8, 3) and rgb[0, 0].tolist() == expected


def test_transparent_palette_colour_is_composited_on_grey():
    rgb = image.load_image(encoded((8, 8), "P", 0, transparency=0))
    assert rgb[0, 0].tolist() == [114, 114, 114]


def test_exif_orientation_is_applied_before_boxes_are_computed():
    exif = Image.Exif()
    exif[0x0112] = 6  # rotate 90 degrees
    rgb = image.load_image(encoded((40, 20), fmt="JPEG", exif=exif))
    assert rgb.shape == (40, 20, 3)


def test_input_boxes_are_mapped_back_to_the_original_image(make):
    output = put(empty_output(), 100, 100, 40, 80)
    result = run(make(output), encoded((832, 416)), include_boxes=True)
    assert result.boxes[0][:4] == pytest.approx((160, 120, 240, 280), abs=1e-3)


# --- invalid input -----------------------------------------------------------

def animated_png():
    buffer = io.BytesIO()
    first = Image.new("RGB", (8, 8), (0, 0, 0))
    first.save(buffer, format="PNG", save_all=True,
               append_images=[Image.new("RGB", (8, 8), (255, 255, 255))])
    return buffer.getvalue()


def png_header_only(width, height):
    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data)))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"")) + chunk(b"IEND", b""))


@pytest.mark.parametrize("source, code", [
    (b"", "empty_input"),
    (b"not an image", "decode_failed"),
    (encoded()[:60], "decode_failed"),
    (encoded(fmt="BMP"), "decode_failed"),
    (encoded(fmt="GIF"), "decode_failed"),
    (encoded(mode="CMYK", fmt="JPEG"), "unsupported_mode"),
    (encoded(mode="1"), "unsupported_mode"),
    (encoded(mode="I;16"), "unsupported_mode"),
    (animated_png(), "animated_image"),
    (png_header_only(6000, 4000), "too_many_pixels"),
    (png_header_only(30000, 30000), "too_many_pixels"),
    (encoded((2000, 2)), "aspect_too_extreme"),
    (r"\\server\share\photo.jpg", "network_path"),
    ("//server/share/photo.jpg", "network_path"),
    ("no-such-file.jpg", "not_a_file"),
    (".", "not_a_file"),
    (123, "unsupported_source"),
])
def test_refused_input_has_a_reason_and_no_count(make, source, code):
    subject = make()
    result = run(subject, source)
    assert (result.status, result.reason) == ("invalid_input", code)
    assert result.visible_person_count is None and not subject.session.feeds


def test_encoded_size_limit(make, tmp_path, monkeypatch):
    assert image.MAX_PIXELS == 20_000_000
    path = tmp_path / "large.png"
    path.write_bytes(encoded())
    monkeypatch.setattr(image, "MAX_ENCODED_BYTES", 100)
    for source in (path, path.read_bytes()):
        assert run(make(), source).reason == "encoded_too_large"


def test_a_local_file_path_is_accepted(make, tmp_path):
    path = tmp_path / "photo.png"
    path.write_bytes(encoded())
    assert run(make(), path).status == "ok"
    assert run(make(), str(path)).status == "ok"


# --- model output ------------------------------------------------------------

def test_grid_decoding_for_each_stride():
    boxes = postprocess.decode_boxes(np.zeros((3549, 85)))
    # With zero offsets the centre is cell * stride and the side is the stride.
    assert boxes[0].tolist() == [-4, -4, 4, 4]
    assert boxes[53].tolist() == [4, 4, 12, 12]  # cell (1, 1) of stride 8
    assert boxes[2704].tolist() == [-8, -8, 8, 8]
    assert boxes[-1].tolist() == [368, 368, 400, 400]  # cell (12, 12) of stride 32


def test_score_is_objectness_times_person_score_without_another_sigmoid(make):
    output = put(empty_output(), 100, 100, 40, 80, objectness=0.9, score=0.8)
    result = run(make(output), include_boxes=True)
    assert result.boxes[0][4] == pytest.approx(0.72, abs=1e-6)


@pytest.mark.parametrize("objectness, score, count", [
    (0.9, 0.34, 1), (0.9, 0.33, 0), (0.2, 0.99, 0)])
def test_confidence_threshold_applies_to_the_product(make, objectness, score, count):
    output = put(empty_output(), 100, 100, 40, 80, objectness=objectness, score=score)
    assert run(make(output)).visible_person_count == count


def test_only_anchors_whose_strongest_class_is_person_count(make):
    output = put(empty_output(), 100, 100, 40, 80, score=0.4)
    put(output, 100, 100, 40, 80, score=0.8, cls=2)  # same anchor, now mostly "car"
    put(output, 300, 300, 40, 80, cls=2)
    assert run(make(output)).visible_person_count == 0


def test_duplicates_are_suppressed_and_separate_people_are_kept(make):
    output = put(empty_output(), 100, 100, 40, 80, score=0.9)
    put(output, 108, 100, 40, 80, score=0.7)
    put(output, 300, 100, 40, 80, score=0.6)
    result = run(make(output), include_boxes=True)
    assert result.visible_person_count == 2
    assert [box[4] for box in result.boxes] == pytest.approx([0.81, 0.54], abs=1e-6)


def test_a_box_of_another_class_does_not_suppress_a_person(make):
    output = put(empty_output(), 100, 100, 40, 80, score=0.5)
    put(output, 108, 100, 40, 80, score=0.99, cls=2)
    assert run(make(output)).visible_person_count == 1


def test_boxes_are_clipped_and_padding_only_boxes_dropped(make):
    output = put(empty_output(), 10, 20, 60, 60)
    put(output, 100, 300, 40, 40)  # below a 208-row image: in the padding
    result = run(make(output), encoded((416, 208)), include_boxes=True)
    assert result.visible_person_count == 1
    assert result.boxes[0][:4] == pytest.approx((0, 0, 40, 50), abs=1e-3)


@pytest.mark.parametrize("transpose", [False, True], ids=["bottom", "right"])
def test_padding_cannot_suppress_a_boundary_detection(transpose):
    width, height = (208, 416) if transpose else (416, 208)

    def tensor(*boxes):
        output = np.zeros(postprocess.OUTPUT_SHAPE, dtype=np.float64)
        for index, (left, top, right, bottom, score) in enumerate(boxes):
            if transpose:
                left, top, right, bottom = top, left, bottom, right
            # First stride-8 row: anchors 0 and 1 have grid cells (0, 0) and (1, 0).
            output[0, index, :6] = ((left + right) / 16 - index, (top + bottom) / 16,
                                    np.log((right - left) / 8), np.log((bottom - top) / 8),
                                    score, 1)
        return output

    def detect(*boxes):
        return postprocess.person_detections(tensor(*boxes), 1.0, width, height, 0.30, 0.45)

    padding = (40, 215, 80, 255, 0.90)
    touching = (40, 208, 80, 248, 0.95)
    partial = (40, 195, 80, 250, 0.80)
    expected = (195, 40, 208, 80, 0.80) if transpose else (40, 195, 80, 208, 0.80)
    assert detect(padding) == []
    assert detect(touching) == []
    assert detect(padding, partial)[0] == pytest.approx(expected)
    assert detect(padding, partial) == detect(partial)
    assert detect(touching, partial) == detect(partial)
    assert detect(partial, (*partial[:4], 0.70)) == detect(partial)


def test_padding_boundary_uses_actual_integer_resize():
    output = np.zeros(postprocess.OUTPUT_SHAPE, dtype=np.float64)
    # Box [40, 104, 80, 112] on stride 8. The image ends at floor(201 * .52) = 104.
    output[0, 0, :6] = (7.5, 13.5, np.log(5), 0, 0.9, 1)
    assert postprocess.person_detections(output, 0.52, 800, 201, 0.30, 0.45) == []


def test_equal_scores_are_ordered_by_position_not_by_anchor():
    boxes = np.array([[50.0, 0, 60, 10], [0, 0, 10, 10], [100, 0, 110, 10]])
    scores = np.array([0.5, 0.5, 0.5])
    assert postprocess.nms(boxes, scores, 0.45) == [1, 0, 2]
    assert postprocess.nms(boxes[::-1], scores, 0.45) == [1, 2, 0]


def test_the_same_image_gives_the_same_result(make):
    output = put(empty_output(), 100, 100, 40, 80)
    put(output, 300, 300, 40, 80)
    subject = make(output)
    assert run(subject, include_boxes=True) == run(subject, include_boxes=True)
    assert len(subject.loads) == 1  # the model is loaded once


def test_no_detections_is_a_successful_zero(make):
    result = run(make(), include_boxes=True)
    assert (result.status, result.visible_person_count) == ("ok", 0)
    assert result.boxes == () and result.reason is None


def broken(change):
    output = empty_output()
    change(output)
    return output


@pytest.mark.parametrize("output", [
    broken(lambda o: o.__setitem__((0, 0, 0), np.nan)),
    broken(lambda o: o.__setitem__((0, 7, 4), np.inf)),
    broken(lambda o: o.__setitem__((0, 0, 2), 1000.0)),  # overflows when decoded
    broken(lambda o: o.__setitem__((0, 0, 5), 3.2)),  # a logit, not a probability
    broken(lambda o: o.__setitem__((0, 0, 4), -0.5)),
    np.zeros((1, 100, 85), dtype=np.float32),
    np.zeros(postprocess.OUTPUT_SHAPE, dtype=np.int64),
])
def test_malformed_predictions_fail_without_a_count(make, output):
    result = run(make(output))
    assert (result.status, result.reason) == ("inference_failed", "output_invalid")
    assert result.visible_person_count is None


def test_runtime_error_is_a_failure_not_zero(make):
    result = run(make(error=RuntimeError("private detail")))
    assert (result.status, result.reason) == ("inference_failed", "runtime_error")
    assert result.visible_person_count is None and "private" not in repr(result)


def test_more_than_thirty_detections_are_flagged(make):
    output = empty_output()
    for index in range(31):
        put(output, 12 + 52 * (index % 8), 12 + 52 * (index // 8), 20, 20)
    result = run(make(output))
    assert (result.status, result.visible_person_count) == ("outside_experimental_range", 31)


# --- artifact and availability ----------------------------------------------

def unavailable(subject, reason):
    result = run(subject)
    assert (result.status, result.reason) == ("model_unavailable", reason)
    assert result.visible_person_count is None and result.model_sha256 is None
    assert subject.load() == reason


def test_missing_artifact(tmp_path):
    unavailable(PersonCounter(tmp_path / "absent.onnx"), "artifact_missing")


@pytest.mark.parametrize("content, reason", [
    (b"stand-in model byteX", "artifact_digest_mismatch"),
    (b"short", "artifact_size_mismatch"),
])
def test_changed_artifact_is_never_loaded(make, artifact, content, reason):
    subject = make()
    expected = counter.EXPECTED_SHA256
    artifact.write_bytes(content)
    unavailable(subject, reason)
    assert not subject.loads and counter.EXPECTED_SHA256 == expected


@pytest.mark.parametrize("options, reason", [
    ({"providers": ["AzureExecutionProvider", "CPUExecutionProvider"]},
     "unexpected_provider"),
    ({"input_shape": [1, 3, 640, 640]}, "model_signature_mismatch"),
])
def test_incompatible_session(make, options, reason):
    unavailable(make(**options), reason)


@pytest.mark.parametrize("error, reason", [
    (ImportError("onnxruntime"), "dependency_missing"),
    (RuntimeError("bad protobuf"), "session_failed"),
])
def test_session_that_cannot_be_created(artifact, monkeypatch, error, reason):
    def fail(model):
        raise error
    monkeypatch.setattr(counter, "_new_session", fail)
    unavailable(PersonCounter(artifact), reason)


def test_the_pinned_digest_cannot_be_passed_in():
    with pytest.raises(TypeError):
        PersonCounter(expected_sha256="0" * 64)
    assert len(counter.EXPECTED_SHA256) == 64 and counter.EXPECTED_BYTES == 20_219_662


@pytest.mark.parametrize("value", [0, 1, -0.1, float("nan"), "0.3", True])
def test_threshold_validation(value):
    with pytest.raises(ValueError):
        PersonCounter(confidence_threshold=value)
    with pytest.raises(ValueError):
        PersonCounter(nms_iou_threshold=value)


# --- the result and its limits ----------------------------------------------

@pytest.mark.parametrize("provenance", ["synthetic", "authorized_image"])
def test_caller_metadata_and_provenance_are_preserved(make, provenance):
    result = run(make(), provenance=provenance)
    assert {name: getattr(result, name) for name in META} == {
        **META, "provenance": provenance}
    assert result.coverage == "unverified"
    assert "people_detected_in_one_image_not_zone_occupancy" in result.limitations
    assert (result.model_name, result.model_version) == ("yolox_tiny", "0.1.1rc0")
    assert result.model_sha256 == counter.EXPECTED_SHA256
    assert result.boxes is None


@pytest.mark.parametrize("change", [
    {"event_id": "festival"}, {"zone_id": " "}, {"camera_ref": ""},
    {"camera_ref": "rtsp://user:secret@10.0.0.1/stream"},
    {"captured_at": datetime(2026, 7, 1)}, {"provenance": "internet"},
])
def test_bad_metadata_is_rejected_before_anything_is_read(make, change):
    subject = make()
    with pytest.raises(ValueError):
        run(subject, "no-such-file.jpg", **change)
    assert not subject.loads


@pytest.mark.parametrize("fields", [
    {"status": "model_unavailable", "visible_person_count": 0, "reason": "x"},
    {"status": "inference_failed", "visible_person_count": None},
    {"status": "ok", "visible_person_count": None},
    {"status": "ok", "visible_person_count": 31},
    {"status": "ok", "visible_person_count": 1, "coverage": "full"},
    {"status": "estimated", "visible_person_count": 1},
])
def test_inconsistent_results_cannot_be_built(fields):
    with pytest.raises(ValueError):
        VisionCount(**META, confidence_threshold=0.3, nms_iou_threshold=0.45,
                    model_sha256=None, **fields)


def test_counting_works_with_the_network_blocked(make, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("network access")
    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    assert run(make()).status == "ok"


def test_a_count_is_not_a_zone_observation(make):
    result = run(make())
    assert not isinstance(result, Observation)
    for name in ("people_count", "capacity", "area_m2", "density_per_m2", "occupancy"):
        assert not hasattr(result, name)


def test_no_other_module_uses_the_vision_package():
    users = [
        path.relative_to(ROOT).as_posix()
        for path in (ROOT / "sentra_ai").rglob("*.py")
        if "vision" not in path.parts
        and any(word in path.read_text(encoding="utf-8")
                for word in ("sentra_ai.vision", "from .vision", "from ..vision",
                             "import vision", "VisionCount"))
    ]
    assert users == []


def isolated(code):
    done = subprocess.run(
        [sys.executable, "-B", "-c", code], cwd=ROOT, capture_output=True,
        text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    return done.stdout


def test_rules_only_startup_loads_no_vision_dependency():
    loaded = isolated(
        "import sys\n"
        "sys.modules['PIL'] = sys.modules['onnxruntime'] = None\n"
        "from sentra_ai.api.app import create_app\n"
        "from sentra_ai.config import Settings\n"
        "create_app(Settings(token='t'))\n"
        "print([n for n in sys.modules if n.startswith('sentra_ai.vision')])\n")
    assert loaded.strip() == "[]"


def test_importing_the_package_loads_neither_pillow_nor_onnx_runtime():
    printed = isolated(
        "import sys\n"
        "import sentra_ai.vision\n"
        "print('PIL' in sys.modules, 'onnxruntime' in sys.modules)\n"
        "sys.modules['PIL'] = None\n"
        "print(sentra_ai.vision.PersonCounter().load())\n")
    assert printed.split() == ["False", "False", "dependency_missing"]


# --- command line ------------------------------------------------------------

def arguments(path):
    return [str(path), "--provenance", "synthetic", "--event-id", META["event_id"],
            "--zone-id", "z1", "--camera-ref", "c1",
            "--captured-at", "2026-07-01T18:00:00+03:00"]


def test_command_line_prints_the_result(make, tmp_path, monkeypatch, capsys):
    subject = make()
    monkeypatch.setattr("sentra_ai.vision.__main__.PersonCounter", lambda: subject)
    path = tmp_path / "photo.png"
    path.write_bytes(encoded())
    assert main(arguments(path)) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["status"] == "ok" and printed["visible_person_count"] == 0
    assert printed["captured_at"] == "2026-07-01T18:00:00+03:00"
    assert main(arguments(tmp_path / "absent.png")) == 1
    assert json.loads(capsys.readouterr().out)["visible_person_count"] is None
    with pytest.raises(SystemExit):
        main(arguments(path)[:-2])  # the capture time is never invented
