"""Fast health and capability reporting without loading Paint weights."""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
from typing import Any

from . import SCHEMA_VERSION, __version__
from .config import health_runtime


def _module_status(names: list[str]) -> dict[str, bool]:
    return {name: importlib.util.find_spec(name) is not None for name in names}


def _paint_status() -> dict[str, Any]:
    source = os.environ.get("HY3DPAINT_SOURCE")
    result: dict[str, Any] = {"configured": bool(source), "ready": False, "source": source}
    if not source:
        result["reason"] = "HY3DPAINT_SOURCE is not set"
        return result
    root = Path(source).expanduser()
    if (root / "textureGenPipeline.py").is_file():
        code_root = root
        project_root = root.parent
    else:
        code_root = root / "hy3dpaint"
        project_root = root
    checks = {
        "source_directory": root.is_dir(),
        "texture_pipeline": (code_root / "textureGenPipeline.py").is_file(),
        "paint_config": (code_root / "cfgs" / "hunyuan-paint-pbr.yaml").is_file(),
        "project_root": project_root.is_dir(),
    }
    result["checks"] = checks
    result["ready"] = all(checks.values())
    if not result["ready"]:
        result["reason"] = "one or more Paint source files are missing"
        return result
    # A CPU-only preflight is cheap and does not initialize models. It makes
    # health truthful about missing optional dependencies, RealESRGAN, or HF
    # caches instead of reporting only that the source directory exists.
    try:
        from .backends import Paint21Backend
        from .config import resolve_device

        options: dict[str, Any] = {"paint_source": source, "backend": "paint21", "low_memory": True, "allow_model_download": False}
        for key, env_name in (("model_id", "HY3D_TEXTURE_MODEL_ID"), ("dino_model_id", "HY3D_TEXTURE_DINO_MODEL_ID"), ("realesrgan_ckpt", "HY3D_TEXTURE_REALESRGAN_CKPT")):
            if os.environ.get(env_name):
                options[key] = os.environ[env_name]
        preflight = Paint21Backend().preflight(options, resolve_device("cpu", "cpu"))
        result["preflight"] = preflight
        result["ready"] = bool(preflight["ready"])
        if not result["ready"]:
            result["reason"] = "Paint source is present but preflight is incomplete"
    except Exception as exc:
        result["ready"] = False
        result["reason"] = f"Paint preflight probe failed: {exc}"
    return result


def health_report(backend: str = "auto") -> dict[str, Any]:
    """Return a JSON-safe health report; this never downloads or loads weights."""

    paint = _paint_status()
    if backend == "auto":
        configured_backend = os.environ.get("HY3D_TEXTURE_BACKEND", "mock")
    else:
        configured_backend = backend
    if configured_backend not in {"auto", "mock", "paint21"}:
        configured_backend = "unknown"
    selected_ready = configured_backend == "mock" or (configured_backend == "paint21" and paint["ready"])
    return {
        "service": "hunyuan3d-texture-worker",
        "version": __version__,
        "schema_version": SCHEMA_VERSION,
        "status": "ok" if selected_ready else "degraded",
        "selected_backend": configured_backend,
        "capabilities": ["health", "validate_request", "generate_texture"],
        "backends": {
            "mock": {"available": True, "loads_model": False},
            "paint21": {
                "available": paint["ready"],
                "loads_model": True,
                "model_id": os.environ.get("HY3D_TEXTURE_MODEL_ID", "tencent/Hunyuan3D-2.1"),
                "source": paint,
            },
        },
        "dependencies": _module_status(["PIL", "numpy", "torch", "diffusers", "transformers", "huggingface_hub", "trimesh", "realesrgan"]),
        "runtime": health_runtime(),
    }
