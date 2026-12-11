"""JSON Schema validation against the contracts in the repository's spec/ folder."""

from __future__ import annotations

import functools
import json
import os
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator


class SchemaError(ValueError):
    """A document does not match its schema."""


def spec_dir() -> Path:
    override = os.environ.get("ICS_SPEC_DIR")
    if override:
        return Path(override)
    # core/src/ics_core/schemas.py -> repository root is three levels above the package.
    return Path(__file__).resolve().parents[3] / "spec"


@functools.cache
def _validator(name: str) -> Draft202012Validator:
    path = spec_dir() / f"{name}.schema.json"
    schema = json.loads(path.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def validate(doc: Any, name: str) -> None:
    """Raise SchemaError listing every violation of spec/<name>.schema.json."""
    errors = sorted(_validator(name).iter_errors(doc), key=lambda e: list(map(str, e.path)))
    if errors:
        details = "; ".join(
            f"{'/'.join(map(str, e.path)) or '<root>'}: {e.message}" for e in errors
        )
        raise SchemaError(f"{name}: {details}")
