import os
from dataclasses import replace
from types import SimpleNamespace

import pytest

from sentra_ai.vision import evaluation as runner
from sentra_ai.vision import evaluation_manifest as manifest


@pytest.fixture
def vision_dir(tmp_path, monkeypatch):
    root = tmp_path / "data" / "vision"
    for folder in ("smoke", "development", "final"):
        (root / folder).mkdir(parents=True)
    monkeypatch.setattr(manifest, "VISION_ROOT", root)
    return root


def row(**overrides):
    return {
        "image_id": "img-01", "scene_family_id": "scene-01", "path": "development/a.jpg",
        "partition": "development", "provenance": "synthetic", "authorization_ref": "local:fixture",
        "expected_count": 1, "uncertainty": None, "primary_stratum": "sparse", "condition_tags": [],
        "annotation_status": "verified", **overrides,
    }


def book(*rows):
    return {"protocol": manifest.PROTOCOL, "images": list(rows)}


def write_jpeg(root, path, token):
    # Tiny byte placeholders for manifest hashing only. They are never decoded.
    (root / path).write_bytes(b"\xff\xd8\xff" + token)


def final_row(**overrides):
    return row(**{"partition": "final", "path": "final/b.jpg", "image_id": "img-02",
                  "scene_family_id": "scene-02", **overrides})


def mock_smoke(root):
    for index, name in enumerate(manifest.SMOKE_NAMES):
        write_jpeg(root, f"smoke/{name}", f"reserved-{index}".encode())


def test_manifest_validates_in_any_order_and_final_digest_detects_changes(vision_dir):
    mock_smoke(vision_dir)
    write_jpeg(vision_dir, "development/a.jpg", b"dev")
    write_jpeg(vision_dir, "final/b.jpg", b"final")
    dev, final = row(), final_row()
    result = manifest.validate_manifest(book(dev, final))
    assert result == manifest.validate_manifest(book(final, dev))
    assert not result.ready_for_final()
    revised = manifest.validate_manifest(book(dev, {**final, "expected_count": 2}))
    assert result.final_digest != revised.final_digest
    write_jpeg(vision_dir, "final/b.jpg", b"modified")
    assert result.final_digest != manifest.validate_manifest(book(dev, final)).final_digest


@pytest.mark.parametrize("changes,reason", [
    ({"authorization_ref": " "}, "authorization"),
    ({"expected_count": True}, "expected count"),
    ({"expected_count": 11}, "primary stratum"),
    ({"partition": "holdout"}, "partition"),
    ({"partition": "final"}, "partition"),
    ({"path": "../accept/example.jpg"}, "unsafe vision"),
    ({"path": "development/../smoke/one_person.jpg"}, "unsafe vision"),
    ({"path": "C:/images/private.jpg"}, "unsafe vision"),
    ({"path": "\\\\host\\share\\a.jpg"}, "unsafe vision"),
    ({"path": "development/a.jpg:stream"}, "unsafe vision"),
    ({"path": "development/a.webp"}, "unsupported file"),
    ({"path": "development/CON.jpg"}, "unsafe vision"),
    ({"annotation_status": "pending"}, "annotation"),
    ({"annotation_status": "uncertain"}, "annotation"),
    ({"uncertainty": {"minimum": 1, "maximum": 2, "note": "draft"}}, "annotation"),
    ({"primary_stratum": "challenging_lighting", "condition_tags": ["occlusion"]}, "lighting tag"),
    ({"condition_tags": ["occlusion", "occlusion"]}, "condition tags"),
    ({"path": "smoke/5_person.jpg", "expected_count": 5}, "5–6 uncertainty"),
])
def test_rejects_bad_metadata_before_any_file_read(monkeypatch, changes, reason):
    monkeypatch.setattr(manifest, "read_image", lambda *a, **k: pytest.fail("unexpected file read"))
    with pytest.raises(ValueError, match=reason):
        manifest.validate_manifest(book(row(**changes)))


def test_missing_field_scene_overlap_and_duplicate_path_fail_before_reads(monkeypatch):
    monkeypatch.setattr(manifest, "read_image", lambda *a, **k: pytest.fail("unexpected file read"))
    missing = row()
    del missing["authorization_ref"]
    for rows, message in (
        ((missing,), "manifest fields"),
        ((row(), final_row(scene_family_id="SCENE-01")), "family crosses"),
        ((row(), row(image_id="img-02", path="development/A.jpg")), "duplicate"),
        ((row(), final_row(image_id="IMG-01")), "duplicate"),
    ):
        with pytest.raises(ValueError, match=message):
            manifest.validate_manifest(book(*rows))


def test_no_smoke_paths_names_or_renamed_bytes_in_final(vision_dir):
    mock_smoke(vision_dir)
    for path in ("smoke/one_person.jpg", "final/one_person.jpg"):
        with pytest.raises(ValueError, match="development only"):
            manifest.validate_manifest(book(final_row(path=path)))
    write_jpeg(vision_dir, "final/b.jpg", b"reserved-0")
    with pytest.raises(ValueError, match="duplicates reserved smoke"):
        manifest.validate_manifest(book(final_row()))
    (vision_dir / "smoke/three_person.jpg").unlink()
    with pytest.raises(ValueError, match="reserved smoke image missing"):
        manifest.validate_manifest(book(final_row()))


def test_duplicate_bytes_wrong_type_and_hard_link_are_rejected(vision_dir):
    write_jpeg(vision_dir, "development/a.jpg", b"same")
    write_jpeg(vision_dir, "development/b.jpg", b"same")
    with pytest.raises(ValueError, match="duplicate image bytes"):
        manifest.validate_manifest(book(row(), row(image_id="img-02", path="development/b.jpg")))
    (vision_dir / "development/a.jpg").write_bytes(b"not an image")
    with pytest.raises(ValueError, match="unexpected vision image type"):
        manifest.validate_manifest(book(row()))
    (vision_dir / "development/a.jpg").unlink()
    os.link(vision_dir / "development/b.jpg", vision_dir / "development/a.jpg")
    with pytest.raises(ValueError, match="unlinked regular file"):
        manifest.validate_manifest(book(row()))


def test_uncertain_smoke_label_and_lighting_exclusive_stratum(vision_dir):
    write_jpeg(vision_dir, "smoke/5_person.jpg", b"uncertain")
    ambiguous = row(path="smoke/5_person.jpg", expected_count=5, annotation_status="uncertain",
                    uncertainty={"minimum": 5, "maximum": 6, "note": "ambiguous distant figure"},
                    primary_stratum="challenging_lighting", condition_tags=["silhouette", "backlight"])
    result = manifest.validate_manifest(book(ambiguous)).images[0].label
    assert result.uncertainty.maximum == 6 and result.primary_stratum == "challenging_lighting"
    assert result.condition_tags == ("backlight", "silhouette")


def test_metrics_preserve_failures_and_keep_uncertain_separate(vision_dir):
    labels = []
    for index, (expected, stratum) in enumerate([(0, "empty"), (0, "empty"), (2, "sparse"),
                                                (3, "sparse"), (4, "sparse"), (5, "sparse")]):
        path = f"development/{index}.jpg"
        write_jpeg(vision_dir, path, str(index).encode())
        labels.append(row(image_id=f"id-{index}", path=path, expected_count=expected,
                          primary_stratum=stratum, condition_tags=["occlusion"] if index == 2 else []))
    labels[-1].update(annotation_status="uncertain",
                      uncertainty={"minimum": 5, "maximum": 6, "note": "uncertain edge"})
    dataset = manifest.validate_manifest(book(*labels))
    predictions = zip(dataset.images, (0, 1, 0, 4, None, 6), strict=True)
    rows = [runner.EvaluationRow(item.label, "inference_failed" if count is None else "ok",
                                 count, float(index))
            for index, (item, count) in enumerate(predictions, 1)]
    report = runner.summarize_rows(rows)
    summary = report["overall"]
    assert (summary["total"], summary["available"], summary["failed"]) == (6, 5, 1)
    assert summary["availability_rate"] == pytest.approx(5 / 6)
    assert (summary["verified_total"], summary["verified_scored"]) == (5, 4)
    assert summary["mae"] == 1 and summary["mean_signed_error"] == 0
    assert summary["rmse"] == pytest.approx(1.5**0.5)
    assert summary["exact_count_accuracy"] == 0.25 and summary["within_one_accuracy"] == 0.75
    assert summary["under_count_rate"] == 0.25 and summary["over_count_rate"] == 0.50
    assert summary["empty_false_positive_rate"] == 0.5
    assert summary["nonempty_complete_miss_rate"] == 0.5
    assert summary["positive_mean_relative_absolute_error"] == pytest.approx(2 / 3)
    assert summary["uncertain_total"] == summary["uncertain_within_label_range"] == 1
    assert (summary["warm_e2e_p50_ms"], summary["warm_e2e_p95_ms"]) == (3, 6)
    assert report["condition_tags"]["occlusion"]["nonempty_complete_miss_rate"] == 1
    assert report["primary_strata"]["dense"]["availability_rate"] is None
    failed_only = runner.summarize_rows([rows[-2]])["overall"]
    assert failed_only["failure_rate"] == 1 and failed_only["mae"] is None
    with pytest.raises(ValueError, match="failed inference"):
        replace(rows[-2], detected=0)


def test_final_guard_precedes_counter_creation(monkeypatch):
    monkeypatch.setattr(runner, "PersonCounter", lambda **kwargs: pytest.fail("opened model"))
    dataset = manifest.validate_manifest(book())
    with pytest.raises(ValueError, match="previously approved frozen digest"):
        runner.evaluate(dataset, "final")
    with pytest.raises(ValueError, match="full quotas"):
        runner.evaluate(dataset, "final", approved_final_digest=dataset.final_digest)


def test_runner_reuses_counter_without_inferencing_a_changed_file(vision_dir, monkeypatch):
    pytest.importorskip("PIL")
    write_jpeg(vision_dir, "development/a.jpg", b"original")
    dataset = manifest.validate_manifest(book(row()))
    write_jpeg(vision_dir, "development/a.jpg", b"changed")
    calls = []

    class FakeCounter:
        def __init__(self, **options):
            assert options == {"confidence_threshold": 0.30, "nms_iou_threshold": 0.45}

        def load(self):
            calls.append("load")

        def count(self, content, **metadata):
            assert content.startswith(b"\x89PNG")
            assert metadata["provenance"] == "synthetic"
            calls.append("warmup")
            return SimpleNamespace(status="ok", visible_person_count=0)

    monkeypatch.setattr(runner, "PersonCounter", FakeCounter)
    result = runner.evaluate(dataset, "development")
    assert calls == ["load", "warmup"]
    assert result["warmup_status"] == "ok" and result["overall"]["available"] == 0
    assert result["images"] == [{"image_id": "img-01", "status": "invalid_input",
                                 "detected": None, "warm_e2e_ms": None}]
