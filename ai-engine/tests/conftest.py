import copy
import json
import socket
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sentra_ai.api.app import create_app
from sentra_ai.config import Settings

SHARED = Path(__file__).resolve().parents[2] / "shared"
TOKEN = "test-token"
NOW = datetime(2026, 12, 9, 12, 0, 30, tzinfo=timezone.utc)
_LOOPBACK = {"127.0.0.1", "::1", "localhost"}


def load_shared(relative: str):
    return json.loads((SHARED / relative).read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def block_external_network(monkeypatch):
    """Fail any test that tries to reach a non-loopback host."""
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex
    real_getaddrinfo = socket.getaddrinfo

    def check(host):
        if host is not None and host not in _LOOPBACK:
            raise RuntimeError(f"external network access attempted: {host}")

    def connect(sock, address):
        if isinstance(address, tuple):
            check(address[0])
        return real_connect(sock, address)

    def connect_ex(sock, address):
        if isinstance(address, tuple):
            check(address[0])
        return real_connect_ex(sock, address)

    def getaddrinfo(host, *args, **kwargs):
        check(host)
        return real_getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)


def make_client(classifier=None, **settings) -> TestClient:
    settings.setdefault("mode", "rules")
    app = create_app(Settings(token=TOKEN, **settings), clock=lambda: NOW, classifier=classifier)
    client = TestClient(app, raise_server_exceptions=False)
    client.headers["Authorization"] = f"Bearer {TOKEN}"
    return client


SMALL_GRID = (("logreg", {"C": 1.0, "balanced": True}),)
SMALL_FEATURES = ("word_char_neg",)


def write_small_v2(data_dir: Path, groups_per_category: int = 8) -> Path:
    """A prepared V2-shaped dataset from a few V1 groups: enough to train in seconds.

    DEV comes from V1 train, TUNE from V1 validation, ACCEPT from V1 test. The
    integrity manifest is written directly; support minimums are not met, so a
    model trained here can never pass the gates."""
    from sentra_ai.training.generate import V1_DIR, read_jsonl, sha256_file, to_jsonl

    data_dir.mkdir(parents=True)
    sources = {"dev": "train", "tune": "validation", "acceptance": "test",
               "acceptance_unseen": "test"}
    hashes, described = {}, {}
    for name, source in sources.items():
        rows = read_jsonl(V1_DIR / "synthetic" / f"{source}.jsonl")
        kept: dict[str, set] = {}
        for row in rows:
            bucket = row["category"] or str(row["is_incident"])
            groups = kept.setdefault(bucket, set())
            limit = groups_per_category if name != "acceptance_unseen" else 1
            if len(groups) < limit:
                groups.add(row["group_id"])
        wanted = set().union(*kept.values())
        chosen = [{**r, "subtype": "v1"} for r in rows if r["group_id"] in wanted]
        path = data_dir / f"{name}.jsonl"
        path.write_text(to_jsonl(chosen), encoding="utf-8", newline="\n")
        hashes[name] = sha256_file(path)
        described[name] = {"rows": len(chosen), "families": len({r["family_id"] for r in chosen}),
                           "groups": len({r["group_id"] for r in chosen})}
    integrity = {
        "dataset_version": "v2-test", "all_passed": True, "checks": {"labels": "passed"},
        "partitions": {
            **{name: {"file": f"{name}.jsonl", "sha256": hashes[name], **described[name]}
               for name in ("dev", "tune")},
            **{name: {"file": f"{name}.jsonl", "sha256": hashes[name]}
               for name in ("acceptance", "acceptance_unseen")}},
    }
    (data_dir / "integrity.json").write_text(json.dumps(integrity), encoding="utf-8",
                                             newline="\n")
    state = {"state": "frozen", "sha256": {k: hashes[k] for k in ("acceptance",
                                                                    "acceptance_unseen")},
             "integrity_sha256": sha256_file(data_dir / "integrity.json")}
    (data_dir / "acceptance_state.json").write_text(json.dumps(state), encoding="utf-8",
                                                    newline="\n")
    return data_dir


def fast_search(monkeypatch) -> None:
    """Fewer folds and curve points: tests check mechanics, not quality."""
    from sentra_ai.training import search

    monkeypatch.setattr(search, "N_JOBS", 1)
    monkeypatch.setattr(search, "OUTER_FOLDS", 3)
    monkeypatch.setattr(search, "LEARNING_FRACTIONS", (0.5, 1.0))


def train_small_model(base: Path, monkeypatch) -> Path:
    from sentra_ai.training import train

    fast_search(monkeypatch)
    data_dir = write_small_v2(base / "data")
    train.train_model(data_dir=data_dir, model_dir=base / "models", grid=SMALL_GRID,
                      feature_sets=SMALL_FEATURES)
    return base / "models"


@pytest.fixture(scope="session")
def small_model_dir(tmp_path_factory):
    with pytest.MonkeyPatch.context() as monkeypatch:
        model_dir = train_small_model(tmp_path_factory.mktemp("small"), monkeypatch)
    return model_dir  # the reduced search settings must not leak into other tests


@pytest.fixture
def client():
    with make_client() as test_client:
        yield test_client


@pytest.fixture
def message():
    return copy.deepcopy(load_shared("mocks/messages.json")[0])


@pytest.fixture
def incident():
    return copy.deepcopy(load_shared("mocks/incidents.json")[0])


@pytest.fixture
def responder():
    return copy.deepcopy(load_shared("mocks/staff.json")[0])
