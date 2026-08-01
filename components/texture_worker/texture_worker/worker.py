"""Canonical MCP v1 job execution and artifact accounting."""

from __future__ import annotations

import hashlib
import mimetypes
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import SCHEMA_VERSION
from .backends import BackendError, BackendOutput, backend_for
from .config import ConfigError, resolve_device
from .contract import ContractError, validate_request, validate_result
from .glb import GlbError, geometry_signature, pbr_summary, read_glb
from .reference import prepare_reference


_JOB_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def _timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _image_dimensions(path: Path) -> tuple[int, int] | None:
    data = path.read_bytes()
    if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24:
        import struct

        return struct.unpack_from(">II", data, 16)
    return None


def _artifact(
    path: Path,
    artifact_id: str,
    kind: str,
    role: str,
    media_type: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    artifact_metadata = {"size_bytes": path.stat().st_size}
    if metadata:
        artifact_metadata.update(metadata)
    return {
        "id": artifact_id,
        "kind": kind,
        "role": role,
        "path": str(path.resolve()),
        "media_type": media_type or mimetypes.guess_type(path.name)[0] or "application/octet-stream",
        "sha256": _sha256(path),
        "metadata": artifact_metadata,
    }


def _texture_kind(path: Path) -> str:
    lowered = path.stem.lower()
    if "normal" in lowered:
        return "normal"
    if "metallic" in lowered or "rough" in lowered or lowered.endswith("_mr"):
        return "metallic_roughness"
    return "albedo"


def _texture_artifacts(output: BackendOutput) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    colors = {"albedo": "sRGB", "metallic_roughness": "linear", "normal": "linear"}
    seen_kinds: set[str] = set()
    for index, path in enumerate(output.texture_paths, start=1):
        kind = _texture_kind(path)
        dimensions = _image_dimensions(path)
        metadata: dict[str, Any] = {
            "storage": "separate_file",
            "embedded_in": str(output.glb_path.resolve()),
            "color_space": colors[kind],
        }
        if dimensions:
            metadata["resolution"] = {"width": dimensions[0], "height": dimensions[1]}
        records.append(
            _artifact(
                path,
                f"texture-{kind}-{index}",
                "texture",
                kind,
                metadata=metadata,
            )
        )
        seen_kinds.add(kind)

    pbr = output.metadata.get("pbr", {})
    for kind, present in (
        ("albedo", pbr.get("has_albedo")),
        ("metallic_roughness", pbr.get("has_metallic_roughness")),
        ("normal", pbr.get("has_normal")),
    ):
        if present and kind not in seen_kinds:
            metadata = {
                "storage": "embedded_glb",
                "color_space": colors[kind],
                "embedded_in": str(output.glb_path.resolve()),
            }
            if output.metadata.get("texture_resolution"):
                metadata["resolution"] = output.metadata["texture_resolution"]
            records.append(
                _artifact(
                    output.glb_path,
                    f"texture-{kind}-embedded",
                    "texture",
                    kind,
                    media_type="model/gltf-binary",
                    metadata=metadata,
                )
            )
    return records


def _select_backend(name: str) -> str:
    if name != "auto":
        return name
    import os

    configured = os.environ.get("HY3D_TEXTURE_BACKEND", "mock")
    return configured if configured in {"mock", "paint21"} else "mock"


def _safe_job_id(raw: Any) -> str:
    value = raw if isinstance(raw, str) else "unknown"
    return value if _JOB_ID.fullmatch(value) else "unknown"


def _error_for_exception(exc: Exception) -> dict[str, Any]:
    if isinstance(exc, ContractError):
        code, retryable = "invalid_request", False
    elif isinstance(exc, ConfigError):
        code, retryable = "invalid_runtime_config", False
    elif isinstance(exc, GlbError):
        code, retryable = "invalid_glb", False
    elif isinstance(exc, BackendError):
        code, retryable = "texture_backend_failed", True
    elif isinstance(exc, OSError):
        code, retryable = "artifact_io_failed", True
    else:
        code, retryable = "texture_worker_failed", False
    return {"code": code, "message": str(exc), "retryable": retryable}


def _output_dir_from_raw(raw_request: Any) -> Path | None:
    if not isinstance(raw_request, dict):
        return None
    output = raw_request.get("output")
    if isinstance(output, dict) and isinstance(output.get("directory"), str) and output["directory"].strip():
        return Path(output["directory"]).expanduser()
    return None


def preflight_request(raw_request: dict[str, Any]) -> dict[str, Any]:
    request = validate_request(raw_request)
    options = request["options"]
    selected = _select_backend(options["backend"])
    device_plan = resolve_device(options["device"], options["render_device"])
    backend = backend_for(selected)
    report = backend.preflight(options, device_plan)
    return {"schema_version": SCHEMA_VERSION, "backend": selected, "device_plan": device_plan.as_dict(), "backend_preflight": report}


def _initial_result(raw_request: Any, started_at: str) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "job_id": _safe_job_id(raw_request.get("job_id") if isinstance(raw_request, dict) else None),
        "worker": "texture",
        "operation": "generate_texture",
        "status": "failed",
        "started_at": started_at,
        "finished_at": None,
        "artifacts": [],
        "metrics": {},
        "warnings": [],
        "errors": [],
    }


def _write_result(path: Path, result: dict[str, Any]) -> None:
    path.write_text(__import__("json").dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run_job(raw_request: dict[str, Any]) -> dict[str, Any]:
    """Execute one request and always attempt to write canonical job_result.json."""

    started = time.monotonic()
    started_at = _timestamp()
    output_dir = _output_dir_from_raw(raw_request)
    result = _initial_result(raw_request, started_at)
    try:
        request = validate_request(raw_request)
        output_dir = Path(request["output"]["directory"]).expanduser()
        output_dir.mkdir(parents=True, exist_ok=True)
        mesh_path = Path(request["input"]["mesh_glb"]).expanduser()
        image_path = Path(request["input"]["reference_image"]).expanduser()
        if not mesh_path.is_file():
            raise ContractError(f"input mesh GLB not found: {mesh_path}")
        if not image_path.is_file():
            raise ContractError(f"reference image not found: {image_path}")
        if mesh_path.suffix.lower() != ".glb":
            raise ContractError("input.mesh_glb must have a .glb extension")
        if image_path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
            raise ContractError("input.reference_image must be PNG, JPEG, or WebP")

        source_document = read_glb(mesh_path)
        before_geometry = geometry_signature(source_document)
        options = request["options"]
        selected_backend = _select_backend(options["backend"])
        device_plan = resolve_device(options["device"], options["render_device"])
        backend = backend_for(selected_backend)
        preflight = backend.preflight(options, device_plan)
        if not preflight["ready"]:
            raise BackendError("backend preflight failed: " + "; ".join(preflight.get("errors", [])))

        output_path = output_dir / request["output"]["glb_name"]
        if output_path.resolve() == mesh_path.resolve():
            raise ContractError("output GLB must not overwrite input mesh GLB")
        reference_path = image_path
        reference_preprocessing: dict[str, Any] = {
            "enabled": False,
            "mode": "not_required_for_backend",
            "source": str(image_path.resolve()),
            "output": str(image_path.resolve()),
        }
        if selected_backend == "paint21":
            reference_path, reference_preprocessing = prepare_reference(image_path, output_dir)
        backend_output = backend.generate(mesh_path, reference_path, output_path, options, device_plan)
        after_geometry = geometry_signature(backend_output.glb_path)
        output_pbr = pbr_summary(backend_output.glb_path)
        if not output_pbr["is_pbr"]:
            raise BackendError(f"output GLB is missing required PBR maps: {output_pbr}")

        result.update(
            {
                "job_id": request["job_id"],
                "status": "succeeded",
                "artifacts": [
                    _artifact(
                        backend_output.glb_path,
                        "textured-glb",
                        "mesh",
                        "textured_glb",
                        media_type="model/gltf-binary",
                        metadata={"pbr": output_pbr, "storage": "glb"},
                    ),
                    *_texture_artifacts(backend_output),
                ],
                "metrics": {
                    "backend": selected_backend,
                    "model_id": backend_output.metadata.get("model_id"),
                    "model_loaded": backend_output.metadata.get("model_loaded", False),
                    "device": device_plan.as_dict(),
                    "low_memory": bool(options["low_memory"]),
                    "preflight": preflight,
                    "texture_resolution": backend_output.metadata.get("texture_resolution"),
                    "multiview_resolution": backend_output.metadata.get("multiview_resolution"),
                    "color_spaces": backend_output.metadata.get("color_spaces", {}),
                    "pbr": output_pbr,
                    "reference_preprocessing": reference_preprocessing,
                    "geometry_sha256_before": before_geometry,
                    "geometry_sha256_after": after_geometry,
                    "geometry_preserved": before_geometry == after_geometry,
                },
                "warnings": list(backend_output.warnings),
            }
        )
        compatibility = request.get("metadata", {}).get("compatibility", {})
        if isinstance(compatibility, dict) and compatibility.get("source_schema_version"):
            result["warnings"].append(
                f"request adapted from legacy schema {compatibility['source_schema_version']}"
            )
        if not result["metrics"]["geometry_preserved"]:
            result["warnings"].append("geometry hash changed between input and output")
    except Exception as exc:
        result["errors"] = [_error_for_exception(exc)]
    finally:
        result["finished_at"] = _timestamp()
        result["metrics"]["duration_sec"] = round(time.monotonic() - started, 3)
        try:
            validate_result(result)
        except ContractError as validation_error:
            # Keep the failure contract valid even if a future backend adds an
            # unsupported field or shape to its result.
            result = _initial_result(raw_request, started_at)
            result["finished_at"] = _timestamp()
            result["metrics"] = {"duration_sec": round(time.monotonic() - started, 3)}
            result["errors"] = [{"code": "invalid_worker_result", "message": str(validation_error), "retryable": False}]
            validate_result(result)
        if output_dir is not None:
            output_dir.mkdir(parents=True, exist_ok=True)
            _write_result(output_dir / "job_result.json", result)
    return result
