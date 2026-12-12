"""Offline multilingual sentence encoder (quantized ONNX) and the classifier on it.

Evaluation only in M3.2-E: the service refuses to serve embedding candidates.
onnxruntime and tokenizers are imported lazily, so the rules service never
needs them. Nothing here downloads anything; the assets are verified against
the pinned hashes before they are loaded.
"""
import hashlib
from pathlib import Path

from sentra_ai.nlp.fusion import FusionOptions, Prediction, Thresholds

ENCODER_REPO = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
ENCODER_REVISION = "e8f8c211226b894fcb81acc59f3b34ba3efd5f42"
ENCODER_LICENSE = "apache-2.0"
# local name -> (path in the repository, sha256, bytes)
ENCODER_FILES = {
    "model.onnx": (
        "onnx/model_quint8_avx2.onnx",
        "98a01d88b7de996cdea58c32ca71208c09968d143798814b2ea09d3439dc334f", 118453870),
    "tokenizer.json": (
        "tokenizer.json",
        "2c3387be76557bd40970cec13153b3bbf80407865484b209e655e5e4729076b8", 9081518),
}
POOLING = "mean+l2"
MAX_LENGTH = 128
DIMENSIONS = 384
BATCH_SIZE = 32


def encoder_identity() -> dict:
    import onnxruntime
    import tokenizers

    return {
        "repo": ENCODER_REPO, "revision": ENCODER_REVISION,
        "files": {name: spec[1] for name, spec in ENCODER_FILES.items()},
        "pooling": POOLING, "max_length": MAX_LENGTH,
        "onnxruntime": onnxruntime.__version__, "tokenizers": tokenizers.__version__,
    }


def verified_bytes(asset_dir: Path, name: str) -> bytes:
    _, sha256, size = ENCODER_FILES[name]
    data = (asset_dir / name).read_bytes()
    if len(data) != size or hashlib.sha256(data).hexdigest() != sha256:
        raise ValueError(f"encoder asset {name} does not match its pinned hash")
    return data


class Encoder:
    def __init__(self, asset_dir: Path):
        import onnxruntime
        from tokenizers import Tokenizer

        self.tokenizer = Tokenizer.from_str(
            verified_bytes(asset_dir, "tokenizer.json").decode("utf-8"))
        self.tokenizer.enable_truncation(max_length=MAX_LENGTH)
        pad = self.tokenizer.token_to_id("<pad>")
        self.tokenizer.enable_padding(pad_id=pad if pad is not None else 1, pad_token="<pad>")
        self.session = onnxruntime.InferenceSession(
            verified_bytes(asset_dir, "model.onnx"), providers=["CPUExecutionProvider"])
        self.inputs = {item.name for item in self.session.get_inputs()}

    def encode(self, texts: list[str]):
        """(n, 384) L2-normalised mean-pooled embeddings."""
        import numpy

        out = numpy.zeros((len(texts), DIMENSIONS), dtype=numpy.float32)
        for start in range(0, len(texts), BATCH_SIZE):
            encodings = self.tokenizer.encode_batch(texts[start : start + BATCH_SIZE])
            feed = {
                "input_ids": numpy.array([e.ids for e in encodings], dtype=numpy.int64),
                "attention_mask": numpy.array([e.attention_mask for e in encodings],
                                              dtype=numpy.int64),
                "token_type_ids": numpy.array([e.type_ids for e in encodings],
                                              dtype=numpy.int64),
            }
            hidden = self.session.run(
                None, {k: v for k, v in feed.items() if k in self.inputs})[0]
            mask = feed["attention_mask"][:, :, None].astype(numpy.float32)
            pooled = (hidden * mask).sum(axis=1) / numpy.maximum(mask.sum(axis=1), 1e-9)
            pooled /= numpy.maximum(numpy.linalg.norm(pooled, axis=1, keepdims=True), 1e-12)
            out[start : start + len(encodings)] = pooled
        return out


def has_content(text: str) -> bool:
    """A text with no letters or digits is unknown to the model (abstain)."""
    return any(c.isalnum() for c in text)


def predictions_from_embeddings(texts, matrix, intent, category) -> list[Prediction]:
    """`intent` and `category` are fitted heads with predict_proba; the category
    classes may include fusion.NONE_CLASS."""
    from sentra_ai.nlp.classifier import check_probabilities

    intent_probabilities = intent.predict_proba(matrix)
    category_probabilities = category.predict_proba(matrix)
    check_probabilities(intent_probabilities)
    check_probabilities(category_probabilities)
    positive = list(intent.classes_).index(True)
    names = [str(n) for n in category.classes_]
    result = []
    for row, text in enumerate(texts):
        if not has_content(text):
            result.append(Prediction(None, {}))
            continue
        result.append(Prediction(
            float(intent_probabilities[row][positive]),
            {n: float(v) for n, v in zip(names, category_probabilities[row], strict=True)}))
    return result


class EmbeddingClassifier:
    """Same interface as classifier.Classifier."""

    def __init__(self, encoder: Encoder, bundle: dict, thresholds: Thresholds,
                 model_version: str, options: FusionOptions = FusionOptions()):
        self.encoder = encoder
        self.bundle = bundle
        self.thresholds = thresholds
        self.model_version = model_version
        self.options = options

    def predict(self, texts: list[str]) -> list[Prediction]:
        return predictions_from_embeddings(
            texts, self.encoder.encode(texts), self.bundle["intent"], self.bundle["category"])
