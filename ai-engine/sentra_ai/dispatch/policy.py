"""Loads the provisional qualification and department policy."""
from pathlib import Path
from typing import Literal

from pydantic import Field, ValidationError

from sentra_ai.config import ConfigError
from sentra_ai.schemas import Category, Contract, Role, Text


class Requirement(Contract):
    # Empty lists are rejected: they would make everyone eligible.
    any_of_roles: list[Role] = Field(min_length=1)
    all_of_qualifications: list[Text] = Field(min_length=1)


class Policy(Contract):
    status: Literal["provisional"]
    note: Text
    categories: dict[Category, Requirement]
    departments: dict[Category, Text]


def load_policy(path: Path) -> Policy:
    try:
        return Policy.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValidationError) as error:
        raise ConfigError(f"Cannot load dispatch policy {path}: {error}") from None
