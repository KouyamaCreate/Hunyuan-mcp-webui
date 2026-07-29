"""MCP-owned v1 contract loading and validation.

The MCP repository is the source of truth. A checked-in copy under
``schemas/v1`` is used for standalone operation; ``HUNYUAN_MCP_SCHEMA_DIR``
can point at the MCP checkout to validate against its live schema files.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "1.0.0"
SCHEMA_DIR_ENV = "HUNYUAN_MCP_SCHEMA_DIR"
SCHEMA_FILES = {
    "job_request": "job_request.schema.json",
    "job_result": "job_result.schema.json",
    "asset_manifest": "asset_manifest.schema.json",
}


def schema_directory() -> Path:
    configured = os.environ.get(SCHEMA_DIR_ENV)
    if configured:
        directory = Path(configured).expanduser()
        if directory.is_dir():
            return directory
    return Path(__file__).resolve().parent.parent / "schemas" / "v1"


def load_schema(name: str) -> dict[str, Any]:
    try:
        filename = SCHEMA_FILES[name]
    except KeyError as exc:
        raise ValueError(f"unknown canonical schema: {name}") from exc
    path = schema_directory() / filename
    return json.loads(path.read_text(encoding="utf-8"))


def validate_payload(name: str, payload: dict[str, Any]) -> list[str]:
    """Return canonical schema errors without loading model dependencies."""

    schema = load_schema(name)
    try:
        from jsonschema import Draft202012Validator
    except ImportError:
        return _fallback_validate(name, payload)
    errors = sorted(Draft202012Validator(schema).iter_errors(payload), key=lambda error: list(error.absolute_path))
    return [
        f"{'/'.join(str(part) for part in error.absolute_path) or '<root>'}: {error.message}"
        for error in errors
    ]


def _fallback_validate(name: str, payload: dict[str, Any]) -> list[str]:
    """Minimal fallback for environments that have not installed jsonschema."""

    errors: list[str] = []
    if payload.get("schema_version") != SCHEMA_VERSION:
        errors.append("schema_version must be '1.0.0'")
    if name == "job_request":
        for key in ("job_id", "worker", "operation", "input"):
            if key not in payload:
                errors.append(f"<root>: '{key}' is a required property")
        if payload.get("worker") != "texture":
            errors.append("worker must be 'texture'")
        if payload.get("operation") != "generate_texture":
            errors.append("operation must be 'generate_texture'")
    elif name == "job_result":
        for key in ("job_id", "worker", "operation", "status", "artifacts", "warnings", "errors"):
            if key not in payload:
                errors.append(f"<root>: '{key}' is a required property")
        if payload.get("worker") != "texture":
            errors.append("worker must be 'texture'")
        if payload.get("operation") != "generate_texture":
            errors.append("operation must be 'generate_texture'")
        if payload.get("status") not in {"succeeded", "failed"}:
            errors.append("status must be 'succeeded' or 'failed'")
    return errors
