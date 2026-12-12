"""Offline evaluation runner and descriptive metrics for the vision protocol."""
import ctypes
import io
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from math import ceil, sqrt
from statistics import fmean
from time import perf_counter

from .counter import (CONFIDENCE_THRESHOLD, COUNTED, EXPECTED_SHA256, FAILED, MODEL_VERSION,
                      NMS_IOU_THRESHOLD, PersonCounter)
from .evaluation_manifest import CONDITION_TAGS, FINAL_QUOTAS, PROTOCOL, Dataset, ImageLabel, read_image

CONFIDENCE_GRID = (0.20, 0.25, CONFIDENCE_THRESHOLD, 0.35)
_EVAL_CLOCK = datetime(2000, 1, 1, tzinfo=timezone.utc)  # Test context, not capture metadata.


@dataclass(frozen=True)
class EvaluationRow:
    label: ImageLabel
    status: str
    detected: int | None
    elapsed_ms: float | None = None

    def __post_init__(self):
        if self.status in COUNTED:
            if type(self.detected) is not int or self.detected < 0:
                raise ValueError("successful inference requires a nonnegative count")
        elif self.status not in FAILED or self.detected is not None:
            raise ValueError("failed inference must carry no count")


def _rate(numerator, denominator):
    return numerator / denominator if denominator else None


def _mean(values):
    return fmean(values) if values else None


def _percentile(samples, fraction):
    return samples[ceil(len(samples) * fraction) - 1] if samples else None


def _metrics(rows: tuple[EvaluationRow, ...]) -> dict:
    verified = [row for row in rows if row.label.uncertainty is None]
    verified_ok = [row for row in verified if row.detected is not None]
    uncertain = [row for row in rows if row.label.uncertainty is not None]
    uncertain_ok = [row for row in uncertain if row.detected is not None]
    ok = len(verified_ok) + len(uncertain_ok)
    errors = [row.detected - row.label.expected_count for row in verified_ok]
    empty = [row for row in verified_ok if row.label.expected_count == 0]
    nonempty = [row for row in verified_ok if row.label.expected_count > 0]
    verified_empty = sum(row.label.expected_count == 0 for row in verified)
    latencies = sorted(row.elapsed_ms for row in rows
                       if row.detected is not None and row.elapsed_ms is not None)
    return {
        "total": len(rows),
        "available": ok,
        "failed": len(rows) - ok,
        "availability_rate": _rate(ok, len(rows)),
        "failure_rate": _rate(len(rows) - ok, len(rows)),
        "statuses": dict(sorted(Counter(row.status for row in rows).items())),
        "verified_total": len(verified),
        "verified_scored": len(errors),
        "uncertain_total": len(uncertain),
        "uncertain_available": len(uncertain_ok),
        "uncertain_within_label_range": sum(row.label.uncertainty.minimum <= row.detected
                                            <= row.label.uncertainty.maximum for row in uncertain_ok),
        "mae": _mean([abs(error) for error in errors]),
        "mean_signed_error": _mean(errors),
        "rmse": sqrt(fmean(error**2 for error in errors)) if errors else None,
        "exact_count_accuracy": _rate(sum(error == 0 for error in errors), len(errors)),
        "within_one_accuracy": _rate(sum(abs(error) <= 1 for error in errors), len(errors)),
        "under_count_rate": _rate(sum(error < 0 for error in errors), len(errors)),
        "over_count_rate": _rate(sum(error > 0 for error in errors), len(errors)),
        "positive_mean_relative_absolute_error": _mean([
            abs(row.detected - row.label.expected_count) / row.label.expected_count for row in nonempty
        ]),
        "verified_empty_total": verified_empty,
        "verified_nonempty_total": len(verified) - verified_empty,
        "empty_false_positives": sum(row.detected != 0 for row in empty),
        "empty_scored": len(empty),
        "empty_false_positive_rate": _rate(sum(row.detected != 0 for row in empty), len(empty)),
        "nonempty_complete_misses": sum(row.detected == 0 for row in nonempty),
        "nonempty_scored": len(nonempty),
        "nonempty_complete_miss_rate": _rate(sum(row.detected == 0 for row in nonempty), len(nonempty)),
        "warm_latency_samples": len(latencies),
        "warm_e2e_p50_ms": _percentile(latencies, 0.50),
        "warm_e2e_p95_ms": _percentile(latencies, 0.95),
    }


def summarize_rows(rows) -> dict:
    """Keep availability denominators across all attempted images and groups."""
    rows = tuple(rows)
    ids = {row.label.image_id.lower() for row in rows}
    if len(ids) != len(rows) or len({row.label.partition for row in rows}) > 1:
        raise ValueError("summarize one partition with unique image IDs")
    return {
        "overall": _metrics(rows),
        "primary_strata": {key: _metrics(tuple(row for row in rows if row.label.primary_stratum == key))
                           for key in FINAL_QUOTAS},
        "condition_tags": {tag: _metrics(tuple(row for row in rows if tag in row.label.condition_tags))
                           for tag in sorted(CONDITION_TAGS)},
    }


def _windows_peak_working_set() -> int | None:
    if sys.platform != "win32":
        return None
    from ctypes import wintypes

    class ProcessMemory(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("faults", wintypes.DWORD),
                    ("peak", ctypes.c_size_t), ("other", ctypes.c_size_t * 7)]

    kernel = ctypes.windll.kernel32
    current = kernel.GetCurrentProcess
    current.restype = wintypes.HANDLE
    measure = kernel.K32GetProcessMemoryInfo
    measure.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessMemory), wintypes.DWORD]
    measure.restype = wintypes.BOOL
    stats = ProcessMemory()
    stats.size = ctypes.sizeof(stats)
    return stats.peak if measure(current(), ctypes.byref(stats), stats.size) else None


def _count(counter: PersonCounter, content: bytes, provenance: str):
    return counter.count(content, event_id="00000000-0000-0000-0000-000000000000",
                         zone_id="evaluation", camera_ref="evaluation", captured_at=_EVAL_CLOCK,
                         provenance=provenance)


def evaluate(dataset: Dataset, partition: str, *, confidence: float = CONFIDENCE_THRESHOLD,
             approved_final_digest: str | None = None) -> dict:
    """Future explicit execution. No inference or model loading at import."""
    if partition not in ("development", "final") or confidence not in CONFIDENCE_GRID:
        raise ValueError("invalid evaluation partition or confidence")
    if partition == "final" and (approved_final_digest is None or not dataset.ready_for_final()
                                 or approved_final_digest != dataset.final_digest):
        raise ValueError("FINAL requires the full quotas and the previously approved frozen digest")
    cases = sorted((row for row in dataset.images if row.label.partition == partition),
                   key=lambda row: row.label.image_id)
    if not cases:
        raise ValueError("evaluation partition has no validated images")

    counter = PersonCounter(confidence_threshold=confidence, nms_iou_threshold=NMS_IOU_THRESHOLD)
    start = perf_counter()
    model_unavailable = counter.load()
    initialization_ms = (perf_counter() - start) * 1000
    warmup_status = None
    if model_unavailable is None:
        from PIL import Image

        with io.BytesIO() as buffer:
            Image.new("RGB", (416, 416)).save(buffer, format="PNG")
            warmup_status = _count(counter, buffer.getvalue(), "synthetic").status

    rows = []
    for case in cases:
        label = case.label
        if model_unavailable is not None:
            rows.append(EvaluationRow(label, "model_unavailable", None))
            continue
        start = perf_counter()
        try:
            content = read_image(label.path)
            if sha256(content).hexdigest() != case.sha256:
                raise ValueError("image changed since validation")
        except (OSError, ValueError):
            rows.append(EvaluationRow(label, "invalid_input", None))
            continue
        result = _count(counter, content, label.provenance)
        elapsed = (perf_counter() - start) * 1000
        rows.append(EvaluationRow(label, result.status, result.visible_person_count,
                                  elapsed if warmup_status in COUNTED else None))

    return {
        "protocol": PROTOCOL, "partition": partition, "confidence_threshold": confidence,
        "nms_threshold": NMS_IOU_THRESHOLD, "model_version": MODEL_VERSION,
        "pinned_model_sha256": EXPECTED_SHA256,
        "final_digest": dataset.final_digest if partition == "final" else None,
        "initialization_ms": initialization_ms, "model_unavailable": model_unavailable,
        "warmup_status": warmup_status, "peak_process_working_set_bytes": _windows_peak_working_set(),
        # Per-image output omits paths, provenance notes and authorization references.
        "images": [{"image_id": row.label.image_id, "status": row.status,
                    "detected": row.detected, "warm_e2e_ms": row.elapsed_ms} for row in rows],
        **summarize_rows(rows),
    }
