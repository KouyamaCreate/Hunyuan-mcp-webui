"""Read, execute, and persist the canonical v1 Worker job contract."""

from __future__ import annotations

import hashlib
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import options_from_request
from .contracts import (
    CANONICAL_SCHEMA_VERSION,
    JobContractError,
    load_request,
    normalize_request,
    write_json,
)
from .inference import ShapeEngine
from .mock import MockShapeEngine
from .preprocess import background_removal_enabled


def _utc_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _error_payload(exc: Exception) -> dict[str, Any]:
    if isinstance(exc, JobContractError):
        code = "invalid_request"
    elif isinstance(exc, (ValueError, TypeError)):
        code = "invalid_options"
    else:
        code = "shape_inference_failed"
    return {
        "code": code,
        "message": str(exc) or type(exc).__name__,
        "retryable": code == "shape_inference_failed",
        "details": {"exception_type": type(exc).__name__},
    }


def _mesh_artifact(path: Path, metrics: dict[str, Any], mode: str) -> dict[str, Any]:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    metadata: dict[str, Any] = {
        "mode": mode,
        "vertices": metrics.get("vertices", 0),
        "faces": metrics.get("faces", 0),
    }
    if mode == "multiview":
        metadata["source_views"] = metrics.get("source_views", [])
    return {
        "id": "shape-glb",
        "kind": "mesh",
        "role": "primary",
        "path": str(path),
        "media_type": "model/gltf-binary",
        "sha256": digest,
        "metadata": metadata,
    }


def _base_result(request: dict[str, Any], started_at: str, finished_at: str, status: str) -> dict[str, Any]:
    return {
        "schema_version": CANONICAL_SCHEMA_VERSION,
        "job_id": request["job_id"],
        "worker": "shape",
        "operation": request["operation"],
        "status": status,
        "started_at": started_at,
        "finished_at": finished_at,
        "artifacts": [],
        "warnings": [],
        "errors": [],
    }


def run_job(request_path: Path, mock: bool = False, engine: Any | None = None) -> dict[str, Any]:
    """Execute a canonical or legacy-compatible request.

    The request adapter accepts the old ``mode``/``profile`` shape, while the
    persisted result always follows v1 with ``succeeded``/``failed`` and an
    ``artifacts`` array.
    """

    request_path = request_path.expanduser().resolve()
    raw_request = load_request(request_path)
    options_value = raw_request.get("options", {})
    requested_backend = options_value.get("backend") if isinstance(options_value, dict) else None
    if requested_backend not in {None, "real", "mock"}:
        raise JobContractError("options.backend must be one of: real, mock")
    raw_request.setdefault("job_id", str(uuid.uuid4()))
    request = normalize_request(raw_request, request_path)
    output = request["output"]
    glb_path = Path(output["glb_path"])
    result_path = Path(output["result_path"])
    Path(output["directory"]).mkdir(parents=True, exist_ok=True)

    started = time.perf_counter()
    started_at = _utc_timestamp()
    warnings: list[str] = []
    if request["mode"] == "multiview" and len(request["input"]["views"]) < 4:
        warnings.append("Only a subset of front/left/back/right views was supplied.")
    if not background_removal_enabled():
        warnings.append("Background removal is disabled by HY3D_REMOVE_BACKGROUND.")

    try:
        options = options_from_request(request)
        selected_engine = engine or (
            MockShapeEngine() if mock or requested_backend == "mock" else ShapeEngine()
        )
        metrics = dict(selected_engine.generate(request, glb_path, options))
        if not glb_path.is_file():
            raise RuntimeError(f"engine did not create the requested GLB: {glb_path}")
        metrics["duration_seconds"] = round(time.perf_counter() - started, 2)
        metrics["source_views"] = (
            sorted(request["input"]["views"])
            if request["mode"] == "multiview"
            else ["single"]
        )
        result = _base_result(request, started_at, _utc_timestamp(), "succeeded")
        result["artifacts"] = [_mesh_artifact(glb_path, metrics, request["mode"])]
        result["metrics"] = metrics
        result["warnings"] = warnings
    except Exception as exc:
        result = _base_result(request, started_at, _utc_timestamp(), "failed")
        result["metrics"] = {"duration_seconds": round(time.perf_counter() - started, 2)}
        result["warnings"] = warnings
        result["errors"] = [_error_payload(exc)]

    write_json(result_path, result)
    return result
