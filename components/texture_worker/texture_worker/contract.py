"""Canonical MCP v1 contract and the legacy request compatibility adapter."""

from __future__ import annotations

from copy import deepcopy
import os
import re
from pathlib import Path
from typing import Any

from . import LEGACY_SCHEMA_VERSION, SCHEMA_VERSION
from .canonical import validate_payload


class ContractError(ValueError):
    """Raised when a job request/result does not follow its contract."""


_BACKENDS = {"auto", "mock", "paint21"}
_DEVICES = {"auto", "cpu", "mps", "cuda"}
_JOB_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def _require(mapping: dict[str, Any], key: str, expected: type | tuple[type, ...], where: str) -> Any:
    if key not in mapping:
        raise ContractError(f"{where}.{key} is required")
    value = mapping[key]
    if not isinstance(value, expected):
        names = ", ".join(t.__name__ for t in expected) if isinstance(expected, tuple) else expected.__name__
        raise ContractError(f"{where}.{key} must be {names}")
    return value


def _as_path(value: str, where: str) -> str:
    if not value.strip():
        raise ContractError(f"{where} must not be empty")
    return value


def migrate_legacy_request(raw: dict[str, Any]) -> dict[str, Any]:
    """Map the pre-MCP ``texture-worker/v1`` request to canonical MCP v1."""

    if raw.get("schema_version") != LEGACY_SCHEMA_VERSION:
        raise ContractError(f"legacy request must use {LEGACY_SCHEMA_VERSION!r}")
    migrated = deepcopy(raw)
    migrated["schema_version"] = SCHEMA_VERSION
    migrated["worker"] = "texture"
    migrated["operation"] = "generate_texture"
    metadata = migrated.setdefault("metadata", {})
    if not isinstance(metadata, dict):
        metadata = {}
        migrated["metadata"] = metadata
    compatibility = metadata.setdefault("compatibility", {})
    if not isinstance(compatibility, dict):
        compatibility = {}
        metadata["compatibility"] = compatibility
    compatibility.update(
        {
            "source_schema_version": LEGACY_SCHEMA_VERSION,
            "adapter": "texture-worker-legacy-request-v1",
        }
    )
    return migrated


def _normalize_input(inputs: dict[str, Any]) -> dict[str, Any]:
    normalized = deepcopy(inputs)
    # Keep the canonical names explicit while accepting names used by older
    # Shape/Web UI integrations during the migration window.
    if "mesh_glb" not in normalized and "shape_glb" in normalized:
        normalized["mesh_glb"] = normalized["shape_glb"]
    if "mesh_glb" not in normalized and "mesh_path" in normalized:
        normalized["mesh_glb"] = normalized["mesh_path"]
    if "reference_image" not in normalized and "reference_image_path" in normalized:
        normalized["reference_image"] = normalized["reference_image_path"]
    return normalized


def validate_request(raw: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize either canonical v1 or the legacy request."""

    if not isinstance(raw, dict):
        raise ContractError("job request must be a JSON object")
    if raw.get("schema_version") == LEGACY_SCHEMA_VERSION:
        request = migrate_legacy_request(raw)
    elif raw.get("schema_version") == SCHEMA_VERSION:
        request = deepcopy(raw)
    else:
        raise ContractError(f"schema_version must be {SCHEMA_VERSION!r} (legacy {LEGACY_SCHEMA_VERSION!r} is accepted for migration)")

    job_id = _require(request, "job_id", str, "request")
    if not _JOB_ID.fullmatch(job_id):
        raise ContractError("job_id must match the canonical v1 path-safe pattern")
    if request.get("worker") != "texture":
        raise ContractError("worker must be 'texture'")
    if request.get("operation") != "generate_texture":
        raise ContractError("operation must be 'generate_texture'")

    inputs = _normalize_input(_require(request, "input", dict, "request"))
    _as_path(_require(inputs, "mesh_glb", str, "request.input"), "request.input.mesh_glb")
    _as_path(_require(inputs, "reference_image", str, "request.input"), "request.input.reference_image")
    request["input"] = inputs

    output = request.setdefault("output", {})
    if not isinstance(output, dict):
        raise ContractError("request.output must be an object")
    if "directory" not in output:
        configured_output = os.environ.get("HY3D_TEXTURE_OUTPUT_DIR")
        if configured_output:
            output["directory"] = configured_output
    _as_path(_require(output, "directory", str, "request.output"), "request.output.directory")
    output.setdefault("glb_name", "textured_mesh.glb")
    if not isinstance(output["glb_name"], str) or Path(output["glb_name"]).name != output["glb_name"]:
        raise ContractError("request.output.glb_name must be a file name")
    if not output["glb_name"].lower().endswith(".glb"):
        raise ContractError("request.output.glb_name must end with .glb")

    options = request.setdefault("options", {})
    if not isinstance(options, dict):
        raise ContractError("request.options must be an object")
    options.setdefault("backend", "mock")
    options.setdefault("device", "auto")
    options.setdefault("render_device", "auto")
    options.setdefault("low_memory", True)
    options.setdefault("max_num_view", 6)
    options.setdefault("resolution", 512)
    options.setdefault("remesh", True)
    options.setdefault("allow_model_download", False)
    options.setdefault("mock_texture_resolution", 4)

    if options["backend"] not in _BACKENDS:
        raise ContractError(f"request.options.backend must be one of {sorted(_BACKENDS)}")
    if options["device"] not in _DEVICES or options["render_device"] not in _DEVICES:
        raise ContractError("request.options.device/render_device must be auto, cpu, mps, or cuda")
    if not isinstance(options["low_memory"], bool):
        raise ContractError("request.options.low_memory must be boolean")
    if not isinstance(options["remesh"], bool):
        raise ContractError("request.options.remesh must be boolean")
    if not isinstance(options["allow_model_download"], bool):
        raise ContractError("request.options.allow_model_download must be boolean")
    if not isinstance(options["max_num_view"], int) or not 6 <= options["max_num_view"] <= 12:
        raise ContractError("request.options.max_num_view must be an integer from 6 to 12")
    if options["resolution"] not in {512, 768}:
        raise ContractError("request.options.resolution must be 512 or 768")
    if "multiview_resolution" in options and options["multiview_resolution"] not in {256, 320, 384, 512}:
        raise ContractError("request.options.multiview_resolution must be 256, 320, 384, or 512")
    if not isinstance(options["mock_texture_resolution"], int) or not 1 <= options["mock_texture_resolution"] <= 2048:
        raise ContractError("request.options.mock_texture_resolution must be from 1 to 2048")

    for key in ("paint_source", "realesrgan_ckpt", "model_id", "dino_model_id"):
        if key in options and options[key] is not None and not isinstance(options[key], str):
            raise ContractError(f"request.options.{key} must be a string or null")

    errors = validate_payload("job_request", request)
    if errors:
        raise ContractError("canonical v1 job request validation failed: " + "; ".join(errors))
    return request


def validate_result(result: dict[str, Any]) -> dict[str, Any]:
    """Validate a canonical terminal result emitted by this Worker."""

    if not isinstance(result, dict):
        raise ContractError("job result must be a JSON object")
    if result.get("status") not in {"succeeded", "failed"}:
        raise ContractError("Texture Worker emits only succeeded or failed results")
    errors = validate_payload("job_result", result)
    if errors:
        raise ContractError("canonical v1 job result validation failed: " + "; ".join(errors))
    return result


def migrate_legacy_result(raw: dict[str, Any]) -> dict[str, Any]:
    """Convert the previous local result shape for consumers during migration."""

    if raw.get("schema_version") != LEGACY_SCHEMA_VERSION:
        raise ContractError(f"legacy result must use {LEGACY_SCHEMA_VERSION!r}")
    status = raw.get("status") if raw.get("status") in {"succeeded", "failed"} else "failed"
    artifacts: list[dict[str, Any]] = []
    for index, artifact in enumerate(raw.get("artifacts", [])):
        path = artifact.get("path")
        if not isinstance(path, str):
            continue
        kind = artifact.get("kind", "other")
        if kind == "textured_glb":
            kind = "mesh"
        elif kind not in {"image", "mesh", "texture", "manifest", "qa_report", "collider", "animation", "log", "other"}:
            kind = "other"
        artifacts.append(
            {
                "id": artifact.get("id") or f"legacy-artifact-{index + 1}",
                "kind": kind,
                "role": artifact.get("role") or artifact.get("kind") or "legacy",
                "path": path,
                **({"media_type": artifact["media_type"]} if artifact.get("media_type") else {}),
                **({"sha256": artifact["sha256"]} if artifact.get("sha256") else {}),
                "metadata": {key: value for key, value in artifact.items() if key not in {"id", "kind", "role", "path", "media_type", "sha256"}},
            }
        )
    metrics: dict[str, Any] = {}
    metrics.update(raw.get("timing") if isinstance(raw.get("timing"), dict) else {})
    metrics.update(raw.get("execution") if isinstance(raw.get("execution"), dict) else {})
    metrics.update(raw.get("mesh") if isinstance(raw.get("mesh"), dict) else {})
    warnings = [str(item) for item in raw.get("warnings", [])]
    warnings.append(f"legacy result adapted from {LEGACY_SCHEMA_VERSION}")
    converted = {
        "schema_version": SCHEMA_VERSION,
        "job_id": raw.get("job_id", "legacy-result"),
        "worker": "texture",
        "operation": "generate_texture",
        "status": status,
        "started_at": raw.get("started_at"),
        "finished_at": raw.get("finished_at"),
        "artifacts": artifacts,
        "metrics": metrics,
        "warnings": warnings,
        "errors": [],
    }
    for index, error in enumerate(raw.get("errors", [])):
        if isinstance(error, dict):
            converted["errors"].append(
                {
                    "code": error.get("code") or error.get("type") or f"legacy_error_{index + 1}",
                    "message": error.get("message") or str(error),
                    "retryable": bool(error.get("retryable", False)),
                    **({"details": error["details"]} if isinstance(error.get("details"), dict) else {}),
                }
            )
    return validate_result(converted)


def load_request(path: str | Path) -> dict[str, Any]:
    import json

    request_path = Path(path).expanduser().resolve()
    try:
        raw = json.loads(request_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ContractError(f"request file not found: {request_path}") from exc
    except json.JSONDecodeError as exc:
        raise ContractError(f"request is not valid JSON: {request_path}: {exc}") from exc
    request = validate_request(raw)
    base = request_path.parent
    for key in ("mesh_glb", "reference_image"):
        value = Path(request["input"][key]).expanduser()
        if not value.is_absolute():
            value = base / value
        request["input"][key] = str(value.resolve())
    output_dir = Path(request["output"]["directory"]).expanduser()
    if not output_dir.is_absolute():
        output_dir = base / output_dir
    request["output"]["directory"] = str(output_dir.resolve())
    return request
