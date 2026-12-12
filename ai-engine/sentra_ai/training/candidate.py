"""One digest that identifies a candidate: everything that decides its output.

Covers the model artifact, the encoder (if any), exact thresholds, fusion
options, runtime identity (code and library versions) and the hashes of all
frozen partitions. Acceptance evidence and activation approval must carry it,
so evidence measured for one policy cannot authorise another.

Hashes show that something is unchanged; they are not signatures. Someone with
write access to every local file could forge a consistent set.
"""
import hashlib
import json
from pathlib import Path

from sentra_ai.training import gate

_PACKAGE = Path(__file__).resolve().parents[1]
# gate.RUNTIME_CODE_FILES is left as it was when Dataset V2 was frozen.
CODE_FILES = (*gate.RUNTIME_CODE_FILES, "training/candidate.py", "nlp/embedding.py")
PARTITIONS = ("dev", "tune", "acceptance", "acceptance_unseen")


def code_hash(package: Path = _PACKAGE) -> str:
    digest = hashlib.sha256()
    for name in CODE_FILES:
        digest.update(name.encode() + b"\0")
        digest.update((package / name).read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()


def canonical_sha256(value) -> str:
    """SHA-256 of canonical JSON; NaN and infinity are rejected."""
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False,
                      ensure_ascii=True)
    return hashlib.sha256(text.encode()).hexdigest()


def candidate_digest(manifest: dict, artifact_sha256: str) -> str:
    """`artifact_sha256` is the hash of the bytes actually loaded."""
    partitions = manifest["partitions"]
    return canonical_sha256({
        "model_version": manifest["model_version"],
        "artifact_sha256": artifact_sha256,
        "encoder": manifest.get("encoder"),
        "thresholds": manifest["thresholds"],
        "options": manifest["options"],
        "identity": manifest["identity"],
        "partitions": {name: partitions[name] for name in PARTITIONS},
    })


def evidence_sha256(acceptance: dict) -> str:
    return canonical_sha256({k: acceptance[k] for k in ("entries", "support")})
