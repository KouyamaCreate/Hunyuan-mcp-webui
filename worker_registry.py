"""Discovery and health checks for sibling Hunyuan3D worker projects."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pipeline_contracts import validate_payload


@dataclass(frozen=True)
class WorkerSpec:
    name: str
    project_name: str
    module: str
    component_name: str | None = None

    def root(self, mcp_root: Path) -> Path:
        key = f"HY3D_{self.name.upper()}_WORKER_ROOT"
        configured = os.environ.get(key)
        if configured:
            return Path(configured).expanduser().resolve()
        if self.component_name:
            integrated = (mcp_root / "components" / self.component_name).resolve()
            if integrated.is_dir():
                return integrated
        return (mcp_root.parent / self.project_name).resolve()

    def python(self) -> str:
        key = f"HY3D_{self.name.upper()}_WORKER_PYTHON"
        return os.environ.get(key, sys.executable)


WORKERS = {
    "image": WorkerSpec("image", "Hunyuan3D-image-worker", "hunyuan3d_image_worker.cli", "image_worker"),
    "shape": WorkerSpec("shape", "Hunyuan3D-shape-worker", "shape_worker.cli", "shape_worker"),
    "texture": WorkerSpec("texture", "Hunyuan3D-texture-worker", "texture_worker.cli", "texture_worker"),
    "blender": WorkerSpec(
        "blender",
        "Hunyuan3D-blender-processor",
        "hunyuan3d_blender_processor.cli",
    ),
}


def _spec(name: str) -> WorkerSpec:
    try:
        return WORKERS[name]
    except KeyError as exc:
        raise ValueError(f"unknown worker {name!r}; expected one of: {', '.join(sorted(WORKERS))}") from exc


_REALESRGAN_CHECKPOINT = "RealESRGAN_x4plus.pth"


def _environment(
    root: Path,
    worker_name: str,
    mcp_root: Path,
    request: dict[str, Any] | None = None,
) -> dict[str, str]:
    env = os.environ.copy()
    search_paths = [str(root / "src"), str(root)]
    existing = env.get("PYTHONPATH")
    if existing:
        search_paths.append(existing)
    env["PYTHONPATH"] = os.pathsep.join(search_paths)
    env.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    if worker_name == "texture":
        paint_source = (mcp_root / "hy3dpaint").resolve()
        if not paint_source.is_dir():
            raise FileNotFoundError(f"bundled Hunyuan3D Paint source was not found: {paint_source}")
        env.setdefault("HY3DPAINT_SOURCE", str(paint_source))
        env.setdefault("HY3D_TEXTURE_BACKEND", "paint21")
        checkpoint = env.setdefault(
            "HY3D_TEXTURE_REALESRGAN_CKPT",
            str((paint_source / "ckpt" / _REALESRGAN_CHECKPOINT).resolve()),
        )
        options = request.get("options", {}) if isinstance(request, dict) else {}
        requested_backend = options.get("backend") if isinstance(options, dict) else None
        effective_backend = requested_backend or env.get("HY3D_TEXTURE_BACKEND", "paint21")
        if effective_backend == "auto":
            effective_backend = env.get("HY3D_TEXTURE_BACKEND", "paint21")
        if effective_backend == "paint21":
            configured = options.get("realesrgan_ckpt") if isinstance(options, dict) else None
            checkpoint_path = Path(configured or checkpoint).expanduser()
            if not checkpoint_path.is_absolute():
                checkpoint_path = (mcp_root / checkpoint_path).resolve()
            if not checkpoint_path.is_file():
                raise FileNotFoundError(
                    "Paint21 RealESRGAN checkpoint was not found: "
                    f"{checkpoint_path}. Expected the bundled file at "
                    f"{paint_source / 'ckpt' / _REALESRGAN_CHECKPOINT}"
                )
    return env


def _job_command(spec: WorkerSpec, name: str, root: Path, path: Path, request: dict[str, Any]) -> list[str]:
    formal_blender_input = name == "blender" and (
        bool(request.get("input", {}).get("manifest_path"))
        or Path(str(request.get("input", {}).get("source_path", ""))).suffix.lower() != ".json"
    )
    if not formal_blender_input:
        return [spec.python(), "-m", spec.module, "run", "--request", str(path)]

    binary = Path(
        os.environ.get(
            "HY3D_BLENDER_BINARY",
            "/Applications/Blender.app/Contents/MacOS/Blender",
        )
    ).expanduser().resolve()
    script = (root / "scripts" / "process_asset.py").resolve()
    if not binary.is_file():
        raise FileNotFoundError(f"Blender binary was not found: {binary}")
    if not script.is_file():
        raise FileNotFoundError(f"Blender processor entrypoint was not found: {script}")
    return [
        str(binary),
        "--background",
        "--python",
        str(script),
        "--",
        "run",
        "--request",
        str(path),
    ]


def registry_info(mcp_root: Path) -> dict[str, Any]:
    workers: dict[str, Any] = {}
    for name, spec in WORKERS.items():
        root = spec.root(mcp_root)
        workers[name] = {
            "root": str(root),
            "exists": root.is_dir(),
            "layout": "integrated" if spec.component_name and root == (mcp_root / "components" / spec.component_name).resolve() else "external",
            "python": spec.python(),
            "module": spec.module,
            "health_command": [spec.python(), "-m", spec.module, "health"],
        }
    return {"workers": workers}


def _parse_json_output(stdout: str) -> dict[str, Any]:
    payload = stdout.strip()
    if not payload:
        raise ValueError("worker returned empty stdout")
    try:
        value = json.loads(payload)
    except json.JSONDecodeError:
        value = None
        for line in reversed(payload.splitlines()):
            try:
                candidate = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(candidate, dict):
                value = candidate
                break
        if value is None:
            raise ValueError("worker stdout did not contain a JSON object")
    if not isinstance(value, dict):
        raise ValueError("worker stdout JSON must be an object")
    return value


def run_worker_job(
    name: str,
    request_path: str | Path,
    mcp_root: Path,
    timeout_seconds: int = 14400,
) -> dict[str, Any]:
    """Run one canonical request synchronously and return a validated v1 result."""

    if not 1 <= timeout_seconds <= 14400:
        raise ValueError("timeout_seconds must be between 1 and 14400")
    spec = _spec(name)
    root = spec.root(mcp_root)
    if not root.is_dir():
        raise FileNotFoundError(f"Worker project was not found: {root}")
    path = Path(request_path).expanduser()
    if not path.is_absolute():
        path = mcp_root / path
    path = path.resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Worker request was not found: {path}")
    request = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(request, dict):
        raise ValueError("Worker request must be a JSON object")
    errors = validate_payload("job_request", request)
    if errors:
        raise ValueError("Invalid canonical job request: " + "; ".join(errors))
    if request.get('worker') != name:
        raise ValueError(f"Request worker {request.get('worker')!r} does not match selected worker {name!r}")

    command = _job_command(spec, name, root, path, request)
    try:
        completed = subprocess.run(
            command,
            cwd=root,
            env=_environment(root, name, mcp_root, request),
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError(f"Worker {name} exceeded {timeout_seconds} seconds") from exc
    except OSError as exc:
        raise RuntimeError(f"Worker {name} could not start: {exc}") from exc

    if not completed.stdout.strip() and completed.returncode != 0:
        stderr = completed.stderr.strip()[-4000:]
        detail = stderr or "worker returned no diagnostic output"
        raise RuntimeError(f"Worker {name} failed with exit code {completed.returncode}: {detail}")
    try:
        result = _parse_json_output(completed.stdout)
    except ValueError as parse_error:
        output = request.get("output", {})
        output_value = output.get("directory") or output.get("output_dir")
        side_effect = Path(output_value).expanduser() / "job_result.json" if output_value else None
        if side_effect is None or not side_effect.is_file():
            stderr = completed.stderr.strip()[-4000:]
            detail = f"; stderr: {stderr}" if stderr else ""
            raise ValueError(f"{parse_error}{detail}") from parse_error
        result = json.loads(side_effect.read_text(encoding="utf-8"))
    result_errors = validate_payload("job_result", result)
    if result_errors:
        raise ValueError("Invalid canonical job result: " + "; ".join(result_errors))
    return {
        "worker": name,
        "exit_code": completed.returncode,
        "result": result,
        "stderr": completed.stderr.strip()[-4000:],
        "request_path": str(path),
    }


def check_worker_health(name: str, mcp_root: Path, timeout_seconds: int = 30) -> dict[str, Any]:
    if not 1 <= timeout_seconds <= 60:
        raise ValueError("timeout_seconds must be between 1 and 60")
    spec = _spec(name)
    root = spec.root(mcp_root)
    if not root.is_dir():
        return {
            "worker": name,
            "status": "unavailable",
            "reason": "project_not_found",
            "root": str(root),
        }
    command = [spec.python(), "-m", spec.module, "health"]
    try:
        completed = subprocess.run(
            command,
            cwd=root,
            env=_environment(root, name, mcp_root),
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {
            "worker": name,
            "status": "unavailable",
            "reason": type(exc).__name__,
            "message": str(exc),
            "root": str(root),
        }
    try:
        payload = _parse_json_output(completed.stdout)
    except ValueError as exc:
        return {
            "worker": name,
            "status": "unhealthy",
            "reason": "invalid_json",
            "message": str(exc),
            "exit_code": completed.returncode,
            "stderr": completed.stderr.strip()[-2000:],
            "root": str(root),
        }
    return {
        "worker": name,
        "status": "healthy" if completed.returncode == 0 else "unhealthy",
        "exit_code": completed.returncode,
        "root": str(root),
        "details": payload,
        "stderr": completed.stderr.strip()[-2000:],
    }
