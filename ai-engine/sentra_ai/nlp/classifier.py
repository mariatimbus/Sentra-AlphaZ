"""Loading and running the trained classifiers.

scikit-learn is imported lazily, so the service still starts in rules mode when
it is missing. joblib files are pickles: a matching hash shows the file is
unchanged, not that it is safe. Only load what our training pipeline wrote,
from the fixed model directory.

Two entry points:
- `load_classifier`: the only loader the service uses. It recomputes every
  E1-E8 result from the stored evidence, checks the frozen-data identities and
  requires a documented integration approval (the activation record).
- `load_for_evaluation`: integrity checks only, for in-process evaluation and
  tests. The service never calls it.
"""
import hashlib
import json
import math
import platform
from pathlib import Path

from sentra_ai.config import DEFAULT_ACTIVATION_PATH, DEFAULT_DATA_DIR, DEFAULT_MODEL_DIR
from sentra_ai.nlp.features import FEATURES_VERSION, known_features
from sentra_ai.nlp.fusion import FUSION_VERSION, NONE_CLASS, FusionOptions, Prediction, Thresholds
from sentra_ai.nlp.rules import MODEL_VERSION as RULES_VERSION
from sentra_ai.training import gate
from sentra_ai.training.candidate import PARTITIONS, candidate_digest, code_hash, evidence_sha256

MANIFEST_SCHEMA = 2
ARTIFACT_NAME = "model.joblib"
MANIFEST_NAME = "manifest.json"
INTEGRITY_NAME = "integrity.json"
STATE_NAME = "acceptance_state.json"
_PROBABILITY_TOLERANCE = 1e-6


class ModelUnavailable(Exception):
    pass


def runtime_versions() -> dict[str, str]:
    import numpy
    import sklearn

    return {
        "python": ".".join(platform.python_version_tuple()[:2]),
        "scikit-learn": sklearn.__version__,
        "numpy": numpy.__version__,
    }


def runtime_identity() -> dict:
    return {
        "features_version": FEATURES_VERSION,
        "fusion_version": FUSION_VERSION,
        "rules_version": RULES_VERSION,
        "gate_version": gate.GATE_VERSION,
        "code_sha256": code_hash(),
        "versions": runtime_versions(),
    }


def check_probabilities(matrix) -> None:
    """Finite, within [0, 1], rows summing to 1."""
    import numpy

    values = numpy.asarray(matrix, dtype=float)
    if values.ndim != 2 or not numpy.isfinite(values).all():
        raise ValueError("probabilities are not finite")
    if (values < -_PROBABILITY_TOLERANCE).any() or (values > 1 + _PROBABILITY_TOLERANCE).any():
        raise ValueError("probabilities are outside [0, 1]")
    if (numpy.abs(values.sum(axis=1) - 1) > _PROBABILITY_TOLERANCE).any():
        raise ValueError("probabilities do not sum to 1")


class Classifier:
    """bundle: {"features": {kind: fitted FeatureUnion},
                "intent" | "category" | "categorisable": {"features": kind, "model": estimator}}
    "categorisable" exists only for the two-stage category approach."""

    def __init__(self, bundle: dict, thresholds: Thresholds, model_version: str,
                 options: FusionOptions = FusionOptions()):
        self.bundle = bundle
        self.thresholds = thresholds
        self.model_version = model_version
        self.options = options

    def _scores(self, task: str, texts: list[str]):
        part = self.bundle[task]
        union = self.bundle["features"][part["features"]]
        matrix = union.transform(texts)
        probabilities = part["model"].predict_proba(matrix)
        check_probabilities(probabilities)
        # Unknown text is judged in the task's own fitted feature space.
        return probabilities, known_features(union, texts), list(part["model"].classes_)

    def predict(self, texts: list[str]) -> list[Prediction]:
        intent, intent_known, intent_classes = self._scores("intent", texts)
        positive = intent_classes.index(True)
        category, category_known, names = self._scores("category", texts)
        names = [str(n) for n in names]
        stage = None
        if "categorisable" in self.bundle:
            stage, _, stage_classes = self._scores("categorisable", texts)
            stage_positive = stage_classes.index(True)
        predictions = []
        for row in range(len(texts)):
            scores = {}
            if category_known[row]:
                scores = {n: float(v) for n, v in zip(names, category[row], strict=True)}
                if stage is not None:
                    keep = float(stage[row][stage_positive])
                    scores = {n: v * keep for n, v in scores.items()}
                    scores[NONE_CLASS] = 1.0 - keep
            predictions.append(Prediction(
                float(intent[row][positive]) if intent_known[row] else None, scores))
        return predictions


def _read_json(path: Path, what: str):
    def no_duplicates(pairs):
        keys = [k for k, _ in pairs]
        if len(keys) != len(set(keys)):
            raise ValueError(f"duplicate key in {what}")
        return dict(pairs)

    try:
        return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=no_duplicates)
    except FileNotFoundError:
        raise ModelUnavailable(f"{what} not found") from None
    except (OSError, ValueError):
        raise ModelUnavailable(f"{what} cannot be read") from None


def _sha256_text_file(path: Path) -> str:
    # Line endings are normalized so a Git checkout does not change the hash.
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _check_integrity(manifest: dict, model_dir: Path) -> tuple[bytes, Thresholds]:
    if not isinstance(manifest, dict) or manifest.get("schema_version") != MANIFEST_SCHEMA:
        raise ModelUnavailable("unsupported manifest version")
    identity = manifest.get("identity")
    expected = runtime_identity()
    if not isinstance(identity, dict):
        raise ModelUnavailable("manifest has no identity")
    for key in ("features_version", "fusion_version", "rules_version", "gate_version"):
        if identity.get(key) != expected[key]:
            raise ModelUnavailable(f"model was built for another {key.replace('_', ' ')}")
    if identity.get("code_sha256") != expected["code_sha256"]:
        raise ModelUnavailable("model was built with different decision code")
    if identity.get("versions") != expected["versions"]:
        raise ModelUnavailable("model was built with different library versions")
    problems = gate.validate_thresholds(manifest.get("thresholds"))
    if problems:
        raise ModelUnavailable(f"invalid thresholds: {problems[0]}")
    options = manifest.get("options")
    if not isinstance(options, dict) or set(options) != set(FusionOptions().as_dict()) \
            or not all(isinstance(v, bool) for v in options.values()):
        raise ModelUnavailable("invalid fusion options")
    try:
        data = (model_dir / ARTIFACT_NAME).read_bytes()
    except OSError:
        raise ModelUnavailable("model artifact not found") from None
    artifact_sha256 = hashlib.sha256(data).hexdigest()
    if artifact_sha256 != manifest.get("artifact_sha256") or \
            len(data) != manifest.get("artifact_bytes"):
        raise ModelUnavailable("artifact does not match the manifest")
    # Thresholds, options, encoder, runtime and data hashes are one identity.
    if candidate_digest(manifest, artifact_sha256) != manifest.get("candidate_digest"):
        raise ModelUnavailable("candidate digest does not match the manifest")
    return data, Thresholds(**manifest["thresholds"])


def _check_evidence(manifest: dict, data_dir: Path) -> None:
    """Gate evidence and frozen-data identities; `gate_passed` is never read."""
    identity = manifest["identity"]
    integrity_path = data_dir / INTEGRITY_NAME
    integrity = _read_json(integrity_path, "dataset integrity manifest")
    if _sha256_text_file(integrity_path) != identity.get("integrity_sha256"):
        raise ModelUnavailable("model was trained on other data")
    if integrity.get("all_passed") is not True:
        raise ModelUnavailable("dataset integrity checks did not pass")
    partitions = integrity.get("partitions", {})
    digest = manifest["candidate_digest"]
    if any(manifest["partitions"][name] != partitions.get(name, {}).get("sha256")
           for name in PARTITIONS):
        raise ModelUnavailable("candidate was built for other frozen partitions")
    data = manifest.get("data", {})
    for name in ("dev", "tune"):
        if data.get(name) != partitions.get(name, {}).get("sha256"):
            raise ModelUnavailable(f"model {name} data does not match the integrity manifest")

    problems = gate.validate_development(manifest.get("gates", {}).get("development", {}))
    if problems:
        raise ModelUnavailable(problems[0])
    tuning = manifest.get("gates", {}).get("tuning", {})
    tune_dataset = {"name": "tune", "sha256": partitions["tune"]["sha256"]}
    problems = gate.validate_gate(tuning.get("entries"), tune_dataset)
    problems += gate.support_failures(tuning.get("support", {}), "tune")
    if problems:
        raise ModelUnavailable(f"tuning gate: {problems[0]}")

    state = _read_json(data_dir / STATE_NAME, "acceptance state")
    accept_hash = partitions.get("acceptance", {}).get("sha256")
    if state.get("state") != "consumed" or state.get("sha256", {}).get("acceptance") != accept_hash:
        raise ModelUnavailable("no acceptance evidence for the frozen acceptance data")
    if (state.get("model_version"), state.get("artifact_sha256"),
            state.get("candidate_digest")) != (
            manifest.get("model_version"), manifest.get("artifact_sha256"), digest):
        raise ModelUnavailable("the acceptance data was used for another candidate")
    acceptance = manifest.get("acceptance") or {}
    if acceptance.get("candidate_digest") != digest:
        raise ModelUnavailable("acceptance evidence is for another candidate")
    if state.get("evidence_sha256") != evidence_sha256(acceptance):
        raise ModelUnavailable("acceptance evidence changed after scoring")
    problems = gate.validate_gate(
        acceptance.get("entries"), {"name": "acceptance", "sha256": accept_hash})
    problems += gate.support_failures(acceptance.get("support", {}), "acceptance")
    if problems:
        raise ModelUnavailable(f"acceptance gate: {problems[0]}")


def _check_activation(manifest: dict, activation_path: Path) -> None:
    record = _read_json(activation_path, "activation record (M2/M4 integration approval)")
    if not isinstance(record, dict) or (
            record.get("model_version"), record.get("artifact_sha256"),
            record.get("candidate_digest")) != (
            manifest["model_version"], manifest["artifact_sha256"], manifest["candidate_digest"]):
        raise ModelUnavailable("activation record is for another candidate")
    for key in ("approval_reference", "approved_on"):
        if not isinstance(record.get(key), str) or not record[key].strip():
            raise ModelUnavailable(f"activation record has no {key}")


def _load(manifest: dict, data: bytes, thresholds: Thresholds,
          model_dir: Path) -> Classifier:
    import io

    import joblib

    bundle = joblib.load(io.BytesIO(data))
    options = FusionOptions(**manifest["options"])
    if manifest.get("encoder") is None:
        classifier = Classifier(bundle, thresholds, manifest["model_version"], options)
    else:
        from sentra_ai.nlp.embedding import EmbeddingClassifier, Encoder, encoder_identity

        if manifest["encoder"] != encoder_identity():
            raise ModelUnavailable("model was built with another encoder")
        classifier = EmbeddingClassifier(Encoder(model_dir / "encoder"), bundle, thresholds,
                                         manifest["model_version"], options)
    classifier.manifest = manifest
    classifier.candidate_digest = manifest["candidate_digest"]
    smoke = classifier.predict(["test", "a lesinat cineva la poarta 2"])  # fail at startup
    for prediction in smoke:
        values = [prediction.incident or 0.0, *prediction.categories.values()]
        if not all(math.isfinite(v) and -1e-6 <= v <= 1 + 1e-6 for v in values):
            raise ValueError("smoke prediction is out of range")
    return classifier


def load_classifier(
    model_dir: Path = DEFAULT_MODEL_DIR,
    data_dir: Path = DEFAULT_DATA_DIR,
    activation_path: Path = DEFAULT_ACTIVATION_PATH,
) -> Classifier:
    """Load a model for serving. Raises ModelUnavailable with the first reason."""
    manifest = _read_json(model_dir / MANIFEST_NAME, "model manifest")
    try:
        if isinstance(manifest, dict) and manifest.get("encoder") is not None:
            raise ModelUnavailable("embedding candidates are evaluation-only, not servable")
        data, thresholds = _check_integrity(manifest, model_dir)
        _check_evidence(manifest, data_dir)
        _check_activation(manifest, activation_path)
        return _load(manifest, data, thresholds, model_dir)
    except ModelUnavailable:
        raise
    except Exception as error:
        raise ModelUnavailable(f"model cannot be loaded ({type(error).__name__})") from None


def load_for_evaluation(model_dir: Path = DEFAULT_MODEL_DIR) -> Classifier:
    """Integrity checks only. For in-process evaluation and tests; never served."""
    manifest = _read_json(model_dir / MANIFEST_NAME, "model manifest")
    try:
        data, thresholds = _check_integrity(manifest, model_dir)
        return _load(manifest, data, thresholds, model_dir)
    except ModelUnavailable:
        raise
    except Exception as error:
        raise ModelUnavailable(f"model cannot be loaded ({type(error).__name__})") from None
