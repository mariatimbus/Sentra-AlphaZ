"""Deployment configuration from environment variables."""
import os
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_POLICY_PATH = Path(__file__).resolve().parents[1] / "config" / "dispatch_policy.json"
# Not configurable from the environment: loading a model file executes code,
# and the evidence that authorises a model must come from fixed locations.
DEFAULT_MODEL_DIR = Path(__file__).resolve().parents[1] / "models"
DEFAULT_DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "v2"
# Written only after a documented M2/M4 integration approval; absent until then.
DEFAULT_ACTIVATION_PATH = Path(__file__).resolve().parents[1] / "config" / "ml_activation.json"
MODES = ("auto", "rules")
DEFAULT_PORT = 8010
DEFAULT_MAX_BODY_BYTES = 128 * 1024
DEFAULT_MAX_RESPONDERS = 128
DEFAULT_MAX_IN_FLIGHT = 4
DEFAULT_BODY_TIMEOUT_S = 5


def _env_int(env: Mapping[str, str], name: str, default: int) -> int:
    raw = env.get(name)
    if raw is None:
        return default
    if not raw.isascii() or not raw.isdecimal() or len(raw) > 10:
        raise ConfigError(f"{name} must be an integer")
    return int(raw)


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Settings:
    token: str = field(repr=False)
    host: str = "127.0.0.1"
    port: int = DEFAULT_PORT
    event_ids: frozenset[str] | None = None  # None: no event restriction
    policy_path: Path = DEFAULT_POLICY_PATH
    # rules (default): never load a model. auto: load one only with complete
    # acceptance evidence and an activation record; otherwise rules.
    mode: str = "rules"
    model_dir: Path = DEFAULT_MODEL_DIR
    data_dir: Path = DEFAULT_DATA_DIR
    activation_path: Path = DEFAULT_ACTIVATION_PATH
    pilot: bool = False
    max_body_bytes: int = DEFAULT_MAX_BODY_BYTES
    max_responders: int = DEFAULT_MAX_RESPONDERS
    max_in_flight: int = DEFAULT_MAX_IN_FLIGHT
    body_timeout_s: int = DEFAULT_BODY_TIMEOUT_S

    def __post_init__(self):
        if self.mode not in MODES:
            raise ConfigError("SENTRA_AI_MODE must be auto or rules")
        if not self.token or not all("!" <= c <= "~" for c in self.token):
            raise ConfigError(
                "SENTRA_AI_TOKEN must be set to a non-empty visible ASCII value without spaces"
            )
        for name, value, minimum, maximum in (
            ("SENTRA_AI_PORT", self.port, 1, 65535),
            ("SENTRA_AI_MAX_BODY_BYTES", self.max_body_bytes, 1024, 1024 * 1024),
            ("SENTRA_AI_MAX_RESPONDERS", self.max_responders, 1, 512),
            ("SENTRA_AI_MAX_IN_FLIGHT", self.max_in_flight, 1, 16),
            ("SENTRA_AI_BODY_TIMEOUT_S", self.body_timeout_s, 1, 30),
        ):
            if type(value) is not int or not minimum <= value <= maximum:
                raise ConfigError(f"{name} must be an integer from {minimum} to {maximum}")
        if self.event_ids is not None:
            if not self.event_ids:
                raise ConfigError("SENTRA_AI_EVENT_IDS contains no UUID")
            try:
                event_ids = frozenset(str(uuid.UUID(event_id)) for event_id in self.event_ids)
            except (ValueError, AttributeError) as error:
                raise ConfigError("SENTRA_AI_EVENT_IDS must contain UUIDs") from error
            object.__setattr__(self, "event_ids", event_ids)
        if self.pilot:
            if self.host != "127.0.0.1" or self.port != DEFAULT_PORT or self.mode != "rules":
                raise ConfigError("The pilot requires 127.0.0.1:8010 and rules mode")
            if not self.event_ids:
                raise ConfigError("The pilot requires approved SENTRA_AI_EVENT_IDS")

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        env = os.environ if env is None else env

        pilot = env.get("SENTRA_AI_PILOT", "0")
        if pilot not in ("0", "1"):
            raise ConfigError("SENTRA_AI_PILOT must be 0 or 1")
        if pilot == "1" and (not env.get("SENTRA_AI_HOST") or not env.get("SENTRA_AI_PORT")):
            raise ConfigError("The pilot requires explicit SENTRA_AI_HOST and SENTRA_AI_PORT")
        raw = env.get("SENTRA_AI_EVENT_IDS")
        event_ids = None if raw is None else frozenset(
            part.strip() for part in raw.split(",") if part.strip())

        return cls(
            token=env.get("SENTRA_AI_TOKEN", ""),
            host=env.get("SENTRA_AI_HOST") or "127.0.0.1",
            port=_env_int(env, "SENTRA_AI_PORT", DEFAULT_PORT),
            event_ids=event_ids,
            mode=env.get("SENTRA_AI_MODE") or "rules",
            pilot=pilot == "1",
            max_body_bytes=_env_int(env, "SENTRA_AI_MAX_BODY_BYTES", DEFAULT_MAX_BODY_BYTES),
            max_responders=_env_int(env, "SENTRA_AI_MAX_RESPONDERS", DEFAULT_MAX_RESPONDERS),
            max_in_flight=_env_int(env, "SENTRA_AI_MAX_IN_FLIGHT", DEFAULT_MAX_IN_FLIGHT),
            body_timeout_s=_env_int(env, "SENTRA_AI_BODY_TIMEOUT_S", DEFAULT_BODY_TIMEOUT_S),
        )
