"""Resumable world-consistent asset-pack orchestration for the public MCP tools.

Real asset packs are intentionally accepted only from the MCP stdio entrypoint.
Direct Python construction exists for deterministic mock contract tests, not for
official generation or benchmark claims.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from pipeline_contracts import validate_payload
from worker_registry import run_worker_job


SCHEMA_VERSION = "1.0.0"
_LOCK = threading.RLock()
_PROFILE_OPTIONS = {
    "preview": {"steps": 15, "octree_resolution": 192, "num_chunks": 20000},
    "balanced": {"steps": 30, "octree_resolution": 256, "num_chunks": 20000},
    "high_quality": {"steps": 50, "octree_resolution": 384, "num_chunks": 20000},
}
_TEXTURE_MPS_DEFAULTS = {
    "max_num_view": 6,
    "resolution": 512,
    "multiview_resolution": 256,
}
_TEXTURE_OPTION_KEYS = frozenset(_TEXTURE_MPS_DEFAULTS)
Runner = Callable[[str, str | Path, Path, int], dict[str, Any]]


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def _read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON root must be an object: {path}")
    return value


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _relative(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError as exc:
        raise ValueError(f"asset-pack artifact escaped its workspace: {path}") from exc

def _logical_job_id(value: object) -> str:
    """Strip the numeric attempt suffix while retaining the asset/stage identity."""
    text = str(value or "")
    prefix, separator, suffix = text.rpartition(".")
    if separator and prefix and suffix.isdigit():
        return prefix
    return text


def _pack_dir(workspace: Path, pack_id: str) -> Path:
    if not pack_id or any(char not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-" for char in pack_id):
        raise ValueError("pack_id must use only letters, numbers, '.', '_' and '-'")
    path = (workspace.expanduser().resolve() / pack_id).resolve()
    if path.parent != workspace.expanduser().resolve():
        raise ValueError("pack_id escaped the asset-pack workspace")
    return path


def _validate(name: str, payload: dict[str, Any]) -> None:
    errors = validate_payload(name, payload)
    if errors:
        raise ValueError(f"Invalid {name}: " + "; ".join(errors))


def _world_prompt(spec: dict[str, Any], asset: dict[str, Any]) -> str:
    world = spec["world"]
    category_guidance = {
        "character": (
            "Full-body humanoid character in a neutral T-pose, arms separated from torso, "
            "legs separated, hands visible, symmetrical topology-friendly silhouette."
        ),
        "environment": (
            "Standalone modular environment geometry or set-piece with complete visible surfaces, "
            "game-ready readable silhouette and no distant photographic horizon."
        ),
        "creature": (
            "Standalone non-humanoid creature enemy with complete visible surfaces, "
            "a readable game-ready silhouette and no rigging pose requirement."
        ),
        "prop": "Standalone game prop with complete surfaces and a clean readable silhouette.",
    }[asset["category"]]
    negative = world.get("negative_prompt", "").strip()
    pieces = [
        asset["prompt"].strip(),
        category_guidance,
        f"Shared world premise: {world['premise']}",
        f"Shared visual style: {world['visual_style']}",
        f"Shared palette: {', '.join(world['palette'])}",
        f"Shared atmosphere: {world['atmosphere']}",
        "Isolated asset, transparent background preferred; pure white fallback; no floor, pedestal, cast shadow, text, watermark or unrelated objects.",
    ]
    if negative:
        pieces.append(f"Avoid: {negative}")
    return " ".join(pieces)


def _stage_specs(asset: dict[str, Any]) -> list[tuple[str, str, str]]:
    multiview = asset["reference_mode"] == "multiview"
    if asset["category"] == "character":
        handoff_operation = "rig_humanoid"
    elif asset["category"] == "environment":
        handoff_operation = "process_environment_kit"
    else:
        handoff_operation = "process_static_asset"
    return [
        ("reference", "image", "generate_reference_multiview" if multiview else "generate_reference_single"),
        ("shape", "shape", "generate_shape_multiview" if multiview else "generate_shape_single"),
        ("texture", "texture", "generate_texture"),
        ("handoff", "blender", handoff_operation),
    ]


def _texture_options(asset: dict[str, Any]) -> dict[str, int]:
    """Resolve asset-pack Paint settings without reintroducing the MPS 320px default.

    ``processing.texture_options`` is more specific than the optional world-level
    generation override. Unknown keys are ignored here and remain rejected by the
    world-spec schema, so the canonical worker contract stays narrow.
    """

    resolved = dict(_TEXTURE_MPS_DEFAULTS)
    for section_name in ("generation", "processing"):
        section = asset.get(section_name, {})
        if not isinstance(section, dict):
            continue
        overrides = section.get("texture_options", {})
        if not isinstance(overrides, dict):
            continue
        resolved.update(
            {
                key: int(overrides[key])
                for key in _TEXTURE_OPTION_KEYS
                if key in overrides
            }
        )
    return resolved


class AssetPackOrchestrator:
    """Build and resume one asset pack while persisting every stage contract."""

    def __init__(self, mcp_root: Path, runner: Runner | None = None) -> None:
        self.mcp_root = mcp_root.resolve()
        self.runner = runner or run_worker_job

    def generate(
        self,
        world_spec: dict[str, Any],
        workspace: Path,
        *,
        execution_mode: str,
        entrypoint: str,
        timeout_seconds: int = 14400,
        call_id: str = "",
        source_base: Path | None = None,
    ) -> dict[str, Any]:
        self._validate_execution(execution_mode, entrypoint, timeout_seconds)
        _validate("world_spec", world_spec)
        asset_ids = [asset["asset_id"] for asset in world_spec["assets"]]
        if len(asset_ids) != len(set(asset_ids)):
            raise ValueError("world_spec assets must use unique asset_id values")
        pack_dir = _pack_dir(workspace, world_spec["pack_id"])
        state_path = pack_dir / "asset_pack.json"
        with _LOCK:
            if state_path.exists():
                raise FileExistsError(f"asset pack already exists; use resume_asset_pack: {pack_dir}")
            pack_dir.mkdir(parents=True)
            world_spec = json.loads(json.dumps(world_spec))
            self._materialize_concepts(world_spec, pack_dir, source_base=source_base)
            _write_json(pack_dir / "world_spec.json", world_spec)
            now = _utc_now()
            state = {
                "schema_version": SCHEMA_VERSION,
                "pack_id": world_spec["pack_id"],
                "revision": world_spec["revision"],
                "status": "queued",
                "world_spec_path": "world_spec.json",
                "created_at": now,
                "updated_at": now,
                "assets": [self._initial_asset_state(asset) for asset in world_spec["assets"]],
                "errors": [],
                "metrics": {
                    "entrypoint": entrypoint,
                    "execution_mode": execution_mode,
                    "total_duration_seconds": 0.0,
                    "retry_count": 0,
                    "cache_hits": 0,
                    "official": execution_mode == "real" and entrypoint == "mcp_stdio",
                    "call_id": call_id or f"orchestrator-{int(time.time() * 1000)}",
                    "tool": "generate_asset_pack",
                    "server": "Hunyuan-mcp-webui",
                },
                "metadata": {"official_generation_requires_mcp_stdio": True},
            }
            _write_json(state_path, state)
            return self._execute(pack_dir, state, world_spec, execution_mode, timeout_seconds, retry_failed=True)

    def resume(
        self,
        pack_id: str,
        workspace: Path,
        *,
        execution_mode: str,
        entrypoint: str,
        timeout_seconds: int = 14400,
        retry_failed: bool = True,
        call_id: str = "",
        asset_ids: list[str] | None = None,
        restart_stage: str = "",
    ) -> dict[str, Any]:
        self._validate_execution(execution_mode, entrypoint, timeout_seconds)
        pack_dir = _pack_dir(workspace, pack_id)
        with _LOCK:
            state = _read_json(pack_dir / "asset_pack.json")
            world_spec = _read_json(pack_dir / state["world_spec_path"])
            _validate("world_spec", world_spec)
            original = state["metrics"]
            if original["execution_mode"] != execution_mode:
                raise ValueError("resume execution_mode must match the original asset pack")
            if execution_mode == "real" and original["entrypoint"] != "mcp_stdio":
                raise ValueError("real asset packs must originate from MCP stdio")
            state["metrics"]["entrypoint"] = entrypoint
            state["metrics"]["call_id"] = call_id or state["metrics"].get("call_id", "")
            state["metrics"]["tool"] = "resume_asset_pack"
            if restart_stage:
                self._restart_selected_stages(state, asset_ids or [], restart_stage)
            return self._execute(pack_dir, state, world_spec, execution_mode, timeout_seconds, retry_failed)

    def extend(
        self,
        pack_id: str,
        workspace: Path,
        assets: list[dict[str, Any]],
        *,
        execution_mode: str,
        entrypoint: str,
        timeout_seconds: int = 14400,
        call_id: str = "",
        source_base: Path | None = None,
    ) -> dict[str, Any]:
        """Append new world assets and execute only their four MCP stages.

        Existing artifacts remain cacheable so environment landmarks can be
        added without rebuilding the hero, enemy, or existing props.
        """

        self._validate_execution(execution_mode, entrypoint, timeout_seconds)
        if not isinstance(assets, list) or not assets:
            raise ValueError("assets must be a non-empty JSON array")
        pack_dir = _pack_dir(workspace, pack_id)
        with _LOCK:
            state = _read_json(pack_dir / "asset_pack.json")
            world_spec = _read_json(pack_dir / state["world_spec_path"])
            _validate("world_spec", world_spec)
            original = state["metrics"]
            if original["execution_mode"] != execution_mode:
                raise ValueError("extend execution_mode must match the original asset pack")
            if execution_mode == "real" and original["entrypoint"] != "mcp_stdio":
                raise ValueError("real asset packs must originate from MCP stdio")
            if state["status"] == "running":
                raise RuntimeError("cannot extend an asset pack while it is running")

            additions = json.loads(json.dumps(assets))
            existing_ids = {asset["asset_id"] for asset in world_spec["assets"]}
            new_ids = [asset.get("asset_id") for asset in additions]
            if any(not isinstance(asset_id, str) or not asset_id for asset_id in new_ids):
                raise ValueError("every added asset must have an asset_id")
            if len(new_ids) != len(set(new_ids)):
                raise ValueError("added assets must use unique asset_id values")
            duplicates = sorted(set(new_ids) & existing_ids)
            if duplicates:
                raise ValueError(f"asset_ids already exist in pack: {', '.join(duplicates)}")

            self._materialize_concepts({"assets": additions}, pack_dir, source_base=source_base)
            combined_spec = json.loads(json.dumps(world_spec))
            combined_spec["revision"] = int(world_spec["revision"]) + 1
            combined_spec["assets"].extend(additions)
            _validate("world_spec", combined_spec)
            _write_json(pack_dir / state["world_spec_path"], combined_spec)
            state["revision"] = combined_spec["revision"]
            state["assets"].extend(self._initial_asset_state(asset) for asset in additions)
            state["metrics"]["entrypoint"] = entrypoint
            state["metrics"]["call_id"] = call_id or f"orchestrator-{int(time.time() * 1000)}"
            state["metrics"]["tool"] = "extend_asset_pack"
            _write_json(pack_dir / "asset_pack.json", state)
            return self._execute(pack_dir, state, combined_spec, execution_mode, timeout_seconds, retry_failed=True)

    @staticmethod
    def _restart_selected_stages(state: dict[str, Any], asset_ids: list[str], restart_stage: str) -> None:
        if not asset_ids:
            raise ValueError("asset_ids is required when restart_stage is set")
        valid_stages = {"reference", "shape", "texture", "handoff"}
        if restart_stage not in valid_stages:
            raise ValueError(f"restart_stage must be one of: {', '.join(sorted(valid_stages))}")
        selected = set(asset_ids)
        available = {asset["asset_id"] for asset in state["assets"]}
        unknown = sorted(selected - available)
        if unknown:
            raise ValueError(f"unknown asset_ids: {', '.join(unknown)}")
        for asset in state["assets"]:
            if asset["asset_id"] not in selected:
                continue
            names = [stage["name"] for stage in asset["stages"]]
            start = names.index(restart_stage)
            for stage in asset["stages"][start:]:
                stage["status"] = "pending"
                stage["artifacts"] = []
                stage["error"] = None
                stage.pop("result_path", None)
                stage["metrics"]["cache_hit"] = False
            asset["status"] = "pending"

    def status(self, pack_id: str, workspace: Path) -> dict[str, Any]:
        pack_dir = _pack_dir(workspace, pack_id)
        state = _read_json(pack_dir / "asset_pack.json")
        _validate("asset_pack", state)
        return {**state, "pack_directory": str(pack_dir)}

    @staticmethod
    def _validate_execution(execution_mode: str, entrypoint: str, timeout_seconds: int) -> None:
        if execution_mode not in {"real", "mock"}:
            raise ValueError("execution_mode must be real or mock")
        if entrypoint not in {"mcp_stdio", "mock_test"}:
            raise ValueError("entrypoint must be mcp_stdio or mock_test")
        if execution_mode == "real" and entrypoint != "mcp_stdio":
            raise PermissionError("official real generation is allowed only through the MCP stdio public tool")
        if not 1 <= timeout_seconds <= 14400:
            raise ValueError("timeout_seconds must be between 1 and 14400")

    @staticmethod
    def _materialize_concepts(
        world_spec: dict[str, Any],
        pack_dir: Path,
        *,
        source_base: Path | None,
    ) -> None:
        for asset in world_spec["assets"]:
            concept = asset.get("concept_image_path")
            if not concept:
                continue
            raw = Path(str(concept)).expanduser()
            source = raw if raw.is_absolute() else ((source_base or Path.cwd()) / raw)
            source = source.resolve()
            if source.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
                raise ValueError(f"concept image must be PNG, JPEG, or WebP: {source}")
            if not source.is_file():
                raise FileNotFoundError(f"concept image was not found: {source}")
            destination = pack_dir / "concepts" / f"{asset['asset_id']}{source.suffix.lower()}"
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
            asset["concept_image_path"] = _relative(destination, pack_dir)
            metadata = dict(asset.get("metadata", {}))
            metadata["concept_image_sha256"] = _sha256(destination)
            asset["metadata"] = metadata

    @staticmethod
    def _initial_asset_state(asset: dict[str, Any]) -> dict[str, Any]:
        stages = []
        for index, (name, worker, operation) in enumerate(_stage_specs(asset), start=1):
            stages.append({
                "name": name,
                "worker": worker,
                "operation": operation,
                "status": "pending",
                "attempts": 0,
                "request_path": f"assets/{asset['asset_id']}/{index:02d}_{name}/job_request.json",
                "artifacts": [],
                "error": None,
                "metrics": {
                    "duration_seconds": 0.0,
                    "backend": None,
                    "model": None,
                    "device": None,
                    "retry_count": 0,
                    "cache_hit": False,
                    "input_hashes": {},
                    "output_hashes": {},
                    "provenance": {},
                },
            })
        return {
            "asset_id": asset["asset_id"],
            "category": asset["category"],
            "reference_mode": asset["reference_mode"],
            "tags": list(asset.get("tags", [])),
            **({"role": asset["role"]} if asset.get("role") else {}),
            "metadata": dict(asset.get("metadata", {})),
            "status": "pending",
            "stages": stages,
        }

    def _execute(
        self,
        pack_dir: Path,
        state: dict[str, Any],
        world_spec: dict[str, Any],
        execution_mode: str,
        timeout_seconds: int,
        retry_failed: bool,
    ) -> dict[str, Any]:
        call_started = time.perf_counter()
        state["status"] = "running"
        state["updated_at"] = _utc_now()
        _write_json(pack_dir / "asset_pack.json", state)
        asset_specs = {asset["asset_id"]: asset for asset in world_spec["assets"]}

        for asset_state in state["assets"]:
            asset = asset_specs[asset_state["asset_id"]]
            asset_state["status"] = "running"
            dependency_ok = True
            for stage in asset_state["stages"]:
                if stage["status"] == "succeeded":
                    stage["metrics"]["cache_hit"] = True
                    state["metrics"]["cache_hits"] += 1
                    continue
                if not dependency_ok:
                    stage["status"] = "blocked"
                    continue
                if stage["status"] == "failed" and not retry_failed:
                    dependency_ok = False
                    continue
                if stage["status"] in {"failed", "blocked"}:
                    state["metrics"]["retry_count"] += 1
                succeeded = self._execute_stage(
                    pack_dir, state, world_spec, asset, asset_state, stage, execution_mode, timeout_seconds
                )
                dependency_ok = succeeded
            asset_state["status"] = (
                "ready_for_processing"
                if all(stage["status"] == "succeeded" for stage in asset_state["stages"])
                else "failed"
            )

        ready = [asset for asset in state["assets"] if asset["status"] == "ready_for_processing"]
        state["status"] = (
            "ready_for_processing" if len(ready) == len(state["assets"])
            else "partial" if ready
            else "failed"
        )
        state["errors"] = [
            {"asset_id": asset["asset_id"], "stage": stage["name"], **(stage.get("error") or {})}
            for asset in state["assets"]
            for stage in asset["stages"]
            if stage["status"] == "failed"
        ]
        state["metrics"]["total_duration_seconds"] = round(
            float(state["metrics"].get("total_duration_seconds", 0.0)) + (time.perf_counter() - call_started), 3
        )
        state["updated_at"] = _utc_now()
        self._write_handoff_manifest(pack_dir, state, world_spec)
        _validate("asset_pack", state)
        _write_json(pack_dir / "asset_pack.json", state)
        return {**state, "pack_directory": str(pack_dir)}

    def _execute_stage(
        self,
        pack_dir: Path,
        state: dict[str, Any],
        world_spec: dict[str, Any],
        asset: dict[str, Any],
        asset_state: dict[str, Any],
        stage: dict[str, Any],
        execution_mode: str,
        timeout_seconds: int,
    ) -> bool:
        started = time.perf_counter()
        stage["status"] = "running"
        stage["attempts"] += 1
        stage["error"] = None
        stage["metrics"]["cache_hit"] = False
        stage["metrics"]["retry_count"] = stage["attempts"] - 1
        stage["metrics"]["input_hashes"] = {}
        stage["metrics"]["output_hashes"] = {}
        stage["metrics"]["provenance"] = {}
        state["updated_at"] = _utc_now()
        _write_json(pack_dir / "asset_pack.json", state)
        request_path = pack_dir / stage["request_path"]
        output_dir = request_path.parent / "output"
        result_path = request_path.parent / "job_result.json"
        try:
            request, backend, model = self._build_request(
                pack_dir, state, world_spec, asset, asset_state, stage, output_dir, execution_mode
            )
            stage["metrics"]["backend"] = backend
            stage["metrics"]["model"] = model
            _write_json(request_path, request)
            input_hashes = self._input_file_hashes(request, pack_dir)
            stage["metrics"]["input_hashes"] = input_hashes
            worker_result_path = output_dir / "job_result.json"
            recovered_result = None
            if stage["worker"] == "texture" and worker_result_path.is_file():
                candidate = _read_json(worker_result_path)
                options = request.get("options", {})
                metrics = candidate.get("metrics", {})
                requested_texture_resolution = options.get("resolution")
                actual_texture_resolution = metrics.get("texture_resolution", {}).get("width")
                if (
                    candidate.get("status") == "succeeded"
                    and _logical_job_id(candidate.get("job_id")) == _logical_job_id(request.get("job_id"))
                    and candidate.get("worker") == stage["worker"]
                    and candidate.get("operation") == stage["operation"]
                    and metrics.get("backend") == options.get("backend")
                    and metrics.get("multiview_resolution") == options.get("multiview_resolution")
                    and actual_texture_resolution == requested_texture_resolution
                ):
                    recovered_result = candidate
                    stage["metrics"]["cache_hit"] = True
                    state["metrics"]["cache_hits"] += 1
            invocation = {"worker": stage["worker"], "exit_code": 0, "result": recovered_result} if recovered_result else self.runner(stage["worker"], request_path, self.mcp_root, timeout_seconds)
            result = invocation.get("result") or {}
            if result.get("status") != "succeeded":
                errors = result.get("errors") or []
                first = errors[0] if errors else {}
                if isinstance(first, dict):
                    detail = dict(first)
                    message = str(detail.pop("message", "worker_failed"))
                    raise RuntimeError(json.dumps({"message": message, "details": detail}, ensure_ascii=False))
                raise RuntimeError("worker_failed")
            if invocation.get("exit_code", 0) != 0:
                raise RuntimeError(f"worker {stage['worker']} exited with code {invocation['exit_code']}")
            if execution_mode == "real" and stage["worker"] == "texture":
                selected = result.get("metrics", {}).get("backend")
                if selected != "paint21":
                    raise RuntimeError(json.dumps({
                        "code": "MOCK_BACKEND_FORBIDDEN",
                        "message": f"official texture stage requires paint21, got {selected!r}",
                        "retryable": False,
                    }))
            artifacts = self._materialize_artifacts(result, output_dir, pack_dir)
            _write_json(result_path, result)
            stage["result_path"] = _relative(result_path, pack_dir)
            stage["artifacts"] = artifacts
            stage["metrics"]["output_hashes"] = {
                path: _sha256(pack_dir / path) for path in artifacts
            }
            result_metrics = result.get("metrics", {})
            device = result_metrics.get("device") or result_metrics.get("device_plan")
            if device is None:
                device = request.get("options", {}).get("device")
            if device is None:
                device = "codex_app_server" if stage["worker"] == "image" else (
                    "blender_headless" if stage["worker"] == "blender" else "unknown"
                )
            if isinstance(device, (dict, list)):
                device = json.dumps(device, ensure_ascii=False, sort_keys=True)
            stage["metrics"]["device"] = str(device)
            stage["metrics"]["provenance"] = {
                "entrypoint": state["metrics"].get("entrypoint"),
                "server": state["metrics"].get("server", "Hunyuan-mcp-webui"),
                "tool": state["metrics"].get("tool", "generate_asset_pack"),
                "call_id": state["metrics"].get("call_id"),
                "execution_mode": execution_mode,
                "worker": stage["worker"],
                "operation": stage["operation"],
                "request_path": _relative(request_path, pack_dir),
                "request_sha256": _sha256(request_path),
                "result_path": stage["result_path"],
                "result_sha256": _sha256(result_path),
            }
            stage["status"] = "succeeded"
            return True
        except Exception as exc:
            stage["status"] = "failed"
            stage["artifacts"] = []
            stage["error"] = {
                "code": "ASSET_PACK_STAGE_FAILED",
                "message": str(exc) or type(exc).__name__,
                "retryable": not isinstance(exc, (ValueError, PermissionError)),
                "exception_type": type(exc).__name__,
            }
            return False
        finally:
            stage["metrics"]["duration_seconds"] = round(time.perf_counter() - started, 3)
            state["updated_at"] = _utc_now()
            _write_json(pack_dir / "asset_pack.json", state)

    def _build_request(
        self,
        pack_dir: Path,
        state: dict[str, Any],
        world_spec: dict[str, Any],
        asset: dict[str, Any],
        asset_state: dict[str, Any],
        stage: dict[str, Any],
        output_dir: Path,
        execution_mode: str,
    ) -> tuple[dict[str, Any], str, str | None]:
        generation = asset.get("generation", {})
        metadata = {
            "pack_id": world_spec["pack_id"],
            "asset_id": asset["asset_id"],
            "category": asset["category"],
            "world_revision": world_spec["revision"],
            "tags": list(asset.get("tags", [])),
            "asset_metadata": dict(asset.get("metadata", {})),
        }
        role = asset.get("role") or asset.get("metadata", {}).get("role")
        if role:
            metadata["role"] = role
        request = {
            "schema_version": SCHEMA_VERSION,
            "job_id": f"{world_spec['pack_id']}.{asset['asset_id']}.{stage['name']}.{stage['attempts']}",
            "worker": stage["worker"],
            "operation": stage["operation"],
            "input": {},
            "options": {},
            "output": {"directory": str(output_dir)},
            "metadata": metadata,
        }
        if stage["name"] == "reference":
            request["input"] = {"prompt": _world_prompt(world_spec, asset)}
            concept = asset.get("concept_image_path")
            if concept:
                request["input"]["concept_image_path"] = str((pack_dir / concept).resolve())
            if generation.get("image_model"):
                request["options"]["model"] = generation["image_model"]
            request["options"]["timeout_seconds"] = 300
            request["options"]["backend"] = "mock" if execution_mode == "mock" else "native"
            backend = request["options"]["backend"]
            if concept:
                backend = f"caller_concept+{backend}"
            return request, backend, generation.get("image_model") or ("mock/deterministic-png-v1" if execution_mode == "mock" else "native")

        previous = {item["name"]: item for item in asset_state["stages"]}
        if stage["name"] == "shape":
            references = self._artifact_paths(pack_dir, previous["reference"])
            if asset["reference_mode"] == "multiview":
                views = {}
                for path in references:
                    if path.stem in {"front", "left", "back", "right"}:
                        views[path.stem] = str(path)
                if not views:
                    raise ValueError("multiview reference stage produced no named views")
                request["input"] = {"views": views}
            else:
                if not references:
                    raise ValueError("single reference stage produced no image")
                request["input"] = {"image_path": str(references[0])}
            profile = generation.get("profile", "balanced")
            request["options"] = {
                **_PROFILE_OPTIONS[profile],
                "profile": profile,
                "seed": generation.get("seed", 1234),
                "backend": "mock" if execution_mode == "mock" else "real",
            }
            model = "tencent/Hunyuan3D-2mv" if asset["reference_mode"] == "multiview" else "tencent/Hunyuan3D-2.1"
            return request, request["options"]["backend"], model

        if stage["name"] == "texture":
            meshes = self._artifact_paths(pack_dir, previous["shape"])
            references = self._artifact_paths(pack_dir, previous["reference"])
            if not meshes or not references:
                raise ValueError("texture stage requires shape mesh and reference image")
            preferred = next((path for path in references if path.stem in {"single", "image", "front"}), references[0])
            backend = "mock" if execution_mode == "mock" else "paint21"
            request["input"] = {"mesh_glb": str(meshes[0]), "reference_image": str(preferred)}
            request["options"] = {
                "backend": backend,
                "device": "auto",
                "render_device": "cpu",
                "low_memory": True,
                "remesh": False,
                "allow_model_download": execution_mode == "real",
                **_texture_options(asset),
            }
            request["output"]["glb_name"] = "textured.glb"
            return request, backend, "tencent/Hunyuan3D-Paint-2.1"

        textured = self._artifact_paths(pack_dir, previous["texture"])
        if not textured:
            raise ValueError("handoff stage requires textured GLB")
        upstream_manifest = self._write_upstream_manifest(
            pack_dir, state, world_spec, asset, asset_state
        )
        processing = asset["processing"]
        request["input"] = {
            "manifest_path": str(upstream_manifest),
            "artifact_id": "textured-glb",
            "unit": "meter",
            "forward_axis": "-Z",
            "up_axis": "+Y",
            "target_unit": "meter",
            "target_forward_axis": "-Z",
            "target_up_axis": "+Y",
            "lod_ratios": processing["lod_ratios"],
            "collider_type": processing["collider"],
        }
        request["output"] = {"output_dir": str(output_dir)}
        return request, "blender_headless", "humanoid_v1" if asset["category"] == "character" else None

    @staticmethod
    def _input_file_hashes(request: dict[str, Any], pack_dir: Path) -> dict[str, str]:
        hashes: dict[str, str] = {}

        def visit(value: Any) -> None:
            if isinstance(value, dict):
                for item in value.values():
                    visit(item)
                return
            if isinstance(value, list):
                for item in value:
                    visit(item)
                return
            if not isinstance(value, str):
                return
            path = Path(value).expanduser()
            if not path.is_absolute() or not path.is_file():
                return
            resolved = path.resolve()
            hashes[_relative(resolved, pack_dir)] = _sha256(resolved)

        visit(request.get("input", {}))
        return hashes

    @staticmethod
    def _write_upstream_manifest(
        pack_dir: Path,
        state: dict[str, Any],
        world_spec: dict[str, Any],
        asset: dict[str, Any],
        asset_state: dict[str, Any],
    ) -> Path:
        previous = {item["name"]: item for item in asset_state["stages"]}
        texture_stage = previous["texture"]
        result_path = pack_dir / texture_stage["result_path"]
        texture_result = _read_json(result_path)
        manifest_dir = (result_path.parent / "output").resolve()
        artifacts: list[dict[str, Any]] = []
        for artifact in texture_result.get("artifacts", []):
            raw = artifact.get("path")
            if not isinstance(raw, str) or not raw:
                continue
            path = Path(raw).expanduser()
            if not path.is_absolute():
                path = manifest_dir / path
            path = path.resolve()
            normalized = dict(artifact)
            normalized["path"] = _relative(path, manifest_dir)
            normalized.setdefault("sha256", _sha256(path))
            artifacts.append(normalized)
        if not any(item.get("id") == "textured-glb" and item.get("kind") == "mesh" for item in artifacts):
            raise ValueError("texture result does not contain the textured-glb mesh artifact")
        role = asset.get("role") or asset.get("metadata", {}).get("role")
        manifest: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "asset_id": asset["asset_id"],
            "revision": world_spec["revision"],
            "category": asset["category"],
            "stage": "textured",
            "tags": list(asset.get("tags", [])),
            "metadata": dict(asset.get("metadata", {})),
            "source": {
                "prompt": _world_prompt(world_spec, asset),
                "producer": {
                    "kind": "mcp_tool_call",
                    "server": "Hunyuan-mcp-webui",
                    "tool": state["metrics"].get("tool", "generate_asset_pack"),
                    "call_id": state["metrics"].get("call_id", "orchestrator"),
                },
                "models": [
                    {
                        "stage": item["name"],
                        "backend": item["metrics"].get("backend"),
                        "model": item["metrics"].get("model"),
                    }
                    for item in asset_state["stages"]
                    if item["name"] in {"reference", "shape", "texture"}
                ],
            },
            "coordinate_system": {"unit": "meter", "forward": "-Z", "up": "+Y"},
            "artifacts": artifacts,
            "mesh": {"format": "glb", "artifact_id": "textured-glb"},
            "qa": {"status": "pending"},
            "consumer_overrides": {
                "asset_pack": {
                    "role": role,
                    "tags": list(asset.get("tags", [])),
                }
            },
        }
        if role:
            manifest["role"] = role
        _validate("asset_manifest", manifest)
        manifest_path = manifest_dir / "asset_manifest.json"
        _write_json(manifest_path, manifest)
        return manifest_path

    @staticmethod
    def _artifact_paths(pack_dir: Path, stage: dict[str, Any]) -> list[Path]:
        return [(pack_dir / value).resolve() for value in stage.get("artifacts", [])]

    @staticmethod
    def _materialize_artifacts(result: dict[str, Any], output_dir: Path, pack_dir: Path) -> list[str]:
        paths: list[str] = []
        for artifact in result.get("artifacts", []):
            raw = artifact.get("path")
            if not isinstance(raw, str) or not raw:
                continue
            path = Path(raw).expanduser()
            if not path.is_absolute():
                path = output_dir / path
            if not path.is_file():
                raise FileNotFoundError(f"worker reported a missing artifact: {path}")
            relative = _relative(path, pack_dir)
            if relative not in paths:
                paths.append(relative)
        if not paths:
            raise ValueError("worker succeeded without materialized artifacts")
        return paths

    @staticmethod
    def _write_handoff_manifest(pack_dir: Path, state: dict[str, Any], world_spec: dict[str, Any]) -> None:
        entries = []
        for asset in state["assets"]:
            if asset["status"] != "ready_for_processing":
                continue
            handoff = next(stage for stage in asset["stages"] if stage["name"] == "handoff")
            source = next(
                (item for item in handoff["artifacts"] if item.lower().endswith(".glb")),
                handoff["artifacts"][0],
            )
            role = asset.get("role") or asset.get("metadata", {}).get("role")
            entries.append({
                "asset_id": asset["asset_id"],
                "category": asset["category"],
                "tags": list(asset.get("tags", [])),
                **({"role": role} if role else {}),
                "operation": handoff["operation"],
                "request_path": handoff["request_path"],
                "source_artifact": source,
                "status": "ready",
                "metadata": {
                    "world_title": world_spec["title"],
                    "role": role,
                    "tags": list(asset.get("tags", [])),
                    **dict(asset.get("metadata", {})),
                },
            })
        manifest = {
            "schema_version": SCHEMA_VERSION,
            "pack_id": state["pack_id"],
            "revision": state["revision"],
            "generated_at": _utc_now(),
            "generation_metrics": dict(state["metrics"]),
            "assets": entries,
        }
        _validate("handoff_manifest", manifest)
        _write_json(pack_dir / "handoff_manifest.json", manifest)
        state["handoff_manifest_path"] = "handoff_manifest.json"


def default_workspace(mcp_root: Path) -> Path:
    return Path(os.environ.get("HY3D_ASSET_PACK_WORKSPACE", mcp_root / "asset_pack_jobs")).expanduser().resolve()
