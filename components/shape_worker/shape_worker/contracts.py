"""Canonical v1 and legacy-compatible job contract handling."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any, Mapping


CANONICAL_SCHEMA_VERSION = "1.0.0"
LEGACY_SCHEMA_VERSION = "1.0"
# Public alias retained for callers that used the first Worker contract.
SCHEMA_VERSION = CANONICAL_SCHEMA_VERSION

ALLOWED_MODES = {"single_image", "multiview"}
ALLOWED_OPERATIONS = {"generate_shape_single", "generate_shape_multiview"}
ALLOWED_VIEWS = {"front", "left", "back", "right"}
_JOB_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_CANONICAL_REQUEST_KEYS = {
    "schema_version",
    "job_id",
    "worker",
    "operation",
    "input",
    "options",
    "output",
    "metadata",
}


class JobContractError(ValueError):
    """Raised when a job request does not satisfy the Worker contract."""


def load_request(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise JobContractError(f"job request was not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise JobContractError(f"job request is not valid JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise JobContractError("job request root must be a JSON object")
    return value


def _required_string(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise JobContractError(f"{label} must be a non-empty string")
    return value.strip()


def _object(value: Any, label: str) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise JobContractError(f"{label} must be a JSON object")
    return value


def _path_from_request(value: str, request_dir: Path) -> str:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = request_dir / path
    path = path.resolve()
    if not path.is_file():
        raise JobContractError(f"input image was not found: {path}")
    return str(path)


def _canonical_job_id(value: Any) -> str:
    job_id = _required_string(value, "job_id")
    if not _JOB_ID_PATTERN.fullmatch(job_id):
        raise JobContractError("job_id must match the v1 alphanumeric/dot/underscore/dash pattern")
    return job_id


def _operation_for_mode(mode: str) -> str:
    if mode not in ALLOWED_MODES:
        raise JobContractError(f"mode must be one of: {', '.join(sorted(ALLOWED_MODES))}")
    return "generate_shape_single" if mode == "single_image" else "generate_shape_multiview"


def _mode_for_operation(operation: str) -> str:
    if operation not in ALLOWED_OPERATIONS:
        raise JobContractError(
            f"operation must be one of: {', '.join(sorted(ALLOWED_OPERATIONS))}"
        )
    return "single_image" if operation == "generate_shape_single" else "multiview"


def _normalize_input(mode: str, request: Mapping[str, Any], request_dir: Path) -> dict[str, Any]:
    input_config = _object(request.get("input"), "input")
    if mode == "single_image":
        image_path = input_config.get("image_path", request.get("image_path"))
        return {
            "image_path": _path_from_request(
                _required_string(image_path, "input.image_path"), request_dir
            )
        }

    views = input_config.get("views", request.get("views"))
    views = _object(views, "input.views")
    if not views:
        raise JobContractError("input.views must contain at least one view")
    unknown = set(views) - ALLOWED_VIEWS
    if unknown:
        raise JobContractError(f"unsupported view names: {sorted(unknown)}")
    return {
        "views": {
            view: _path_from_request(
                _required_string(value, f"input.views.{view}"), request_dir
            )
            for view, value in views.items()
        }
    }


def _normalize_output(request: Mapping[str, Any], request_path: Path, job_id: str) -> dict[str, str]:
    output = _object(request.get("output"), "output")
    output_dir_value = output.get("directory", output.get("output_dir", request.get("output_dir")))
    if output_dir_value is None:
        output_dir = request_path.parent / "outputs" / job_id
    else:
        output_dir = Path(_required_string(output_dir_value, "output.directory")).expanduser()
        if not output_dir.is_absolute():
            output_dir = request_path.parent / output_dir
    output_dir = output_dir.resolve()

    glb_value = output.get("glb_path", request.get("glb_path"))
    glb_path = Path(glb_value).expanduser() if glb_value else output_dir / "model.glb"
    if not glb_path.is_absolute():
        glb_path = request_path.parent / glb_path
    glb_path = glb_path.resolve()

    result_value = output.get("result_path", request.get("result_path"))
    result_path = Path(result_value).expanduser() if result_value else output_dir / "job_result.json"
    if not result_path.is_absolute():
        result_path = request_path.parent / result_path
    result_path = result_path.resolve()
    if glb_path == result_path:
        raise JobContractError("output.glb_path and output.result_path must be different")
    return {
        "directory": str(output_dir),
        "glb_path": str(glb_path),
        "result_path": str(result_path),
    }


def _validate_canonical_envelope(request: Mapping[str, Any]) -> tuple[str, str]:
    unknown = set(request) - _CANONICAL_REQUEST_KEYS
    if unknown:
        raise JobContractError(f"unsupported v1 request fields: {sorted(unknown)}")
    if request.get("schema_version") != CANONICAL_SCHEMA_VERSION:
        raise JobContractError(
            f"unsupported schema_version: {request.get('schema_version')!r}; expected {CANONICAL_SCHEMA_VERSION!r}"
        )
    if request.get("worker") != "shape":
        raise JobContractError("worker must be 'shape'")
    job_id = _canonical_job_id(request.get("job_id"))
    operation = _required_string(request.get("operation"), "operation")
    _mode_for_operation(operation)
    return job_id, operation


def normalize_request(request: Mapping[str, Any], request_path: Path) -> dict[str, Any]:
    """Normalize canonical v1 or the original mode/profile request.

    The returned mapping is an internal shape-engine request. It always has
    ``mode`` and ``operation`` so the execution layer does not branch on the
    input contract version. Results are emitted only in canonical v1 form.
    """

    normalized = copy.deepcopy(dict(request))
    request_path = request_path.expanduser().resolve()
    is_legacy = "mode" in normalized or normalized.get("schema_version") in {
        None,
        LEGACY_SCHEMA_VERSION,
    }

    if is_legacy:
        version = normalized.get("schema_version", LEGACY_SCHEMA_VERSION)
        if version not in {LEGACY_SCHEMA_VERSION, CANONICAL_SCHEMA_VERSION}:
            raise JobContractError(
                f"unsupported legacy schema_version: {version!r}; expected {LEGACY_SCHEMA_VERSION!r}"
            )
        mode = _required_string(normalized.get("mode"), "mode")
        operation = _operation_for_mode(mode)
        raw_job_id = normalized.get("job_id") or request_path.stem
        job_id = _canonical_job_id(raw_job_id)
    else:
        job_id, operation = _validate_canonical_envelope(normalized)
        mode = _mode_for_operation(operation)

    normalized["schema_version"] = CANONICAL_SCHEMA_VERSION
    normalized["job_id"] = job_id
    normalized["worker"] = "shape"
    normalized["operation"] = operation
    normalized["mode"] = mode
    normalized["input"] = _normalize_input(mode, normalized, request_path.parent)
    normalized["output"] = _normalize_output(normalized, request_path, job_id)
    return normalized


def write_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
