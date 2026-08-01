"""Canonical cross-project contracts owned by the Hunyuan MCP server."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator


SCHEMA_VERSION = "1.0.0"
SCHEMA_DIR = Path(__file__).resolve().parent / "schemas" / "v1"
SCHEMA_FILES = {
    "job_request": "job_request.schema.json",
    "job_result": "job_result.schema.json",
    "asset_manifest": "asset_manifest.schema.json",
    "world_spec": "world_spec.schema.json",
    "asset_pack": "asset_pack.schema.json",
    "handoff_manifest": "handoff_manifest.schema.json",
}


def contract_info() -> dict[str, Any]:
    """Return stable contract discovery information without loading AI models."""

    return {
        "schema_version": SCHEMA_VERSION,
        "schema_directory": str(SCHEMA_DIR),
        "schemas": {
            name: str((SCHEMA_DIR / filename).resolve())
            for name, filename in SCHEMA_FILES.items()
        },
    }


def load_schema(name: str) -> dict[str, Any]:
    """Load one canonical schema by its public name."""

    try:
        filename = SCHEMA_FILES[name]
    except KeyError as exc:
        supported = ", ".join(sorted(SCHEMA_FILES))
        raise ValueError(f"unknown schema {name!r}; expected one of: {supported}") from exc
    return json.loads((SCHEMA_DIR / filename).read_text(encoding="utf-8"))


def validate_payload(name: str, payload: dict[str, Any]) -> list[str]:
    """Return sorted human-readable validation errors; an empty list is valid."""

    validator = Draft202012Validator(load_schema(name))
    errors = sorted(validator.iter_errors(payload), key=lambda item: list(item.absolute_path))
    return [
        f"{'/'.join(str(part) for part in error.absolute_path) or '<root>'}: {error.message}"
        for error in errors
    ]
