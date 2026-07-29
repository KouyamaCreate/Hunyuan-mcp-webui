"""Optional runtime helpers. Heavy ML dependencies are imported lazily."""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path
from typing import Any


os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")

PROJECT_ROOT = Path(__file__).resolve().parents[1]
VENDORED_ROOT = PROJECT_ROOT / "hy3dshape"
MULTIVIEW_PACKAGE_ROOT = PROJECT_ROOT


def ensure_shape_package_on_path(mode: str = "single_image") -> None:
    package_root = MULTIVIEW_PACKAGE_ROOT if mode == "multiview" else VENDORED_ROOT
    package_root_text = str(package_root)
    if package_root.is_dir():
        # The repository root also has a lightweight ``hy3dgen`` package for
        # text-to-image orchestration. Keep the model runtime package first.
        while package_root_text in sys.path:
            sys.path.remove(package_root_text)
        sys.path.insert(0, package_root_text)


def choose_device(requested: str) -> str:
    if requested not in {"auto", "mps", "cpu"}:
        raise ValueError("device must be one of: auto, mps, cpu")
    if requested == "cpu":
        return "cpu"

    import torch

    available = bool(torch.backends.mps.is_available() and torch.backends.mps.is_built())
    if requested == "mps" and not available:
        raise RuntimeError("MPS is not available in this Python environment")
    return "mps" if available else "cpu"


def _torch_status() -> dict[str, Any]:
    if importlib.util.find_spec("torch") is None:
        return {"available": False, "version": None, "mps_available": False}
    try:
        import torch

        mps_available = bool(torch.backends.mps.is_available() and torch.backends.mps.is_built())
        return {
            "available": True,
            "version": torch.__version__,
            "mps_available": mps_available,
        }
    except Exception as exc:  # pragma: no cover - environment-specific import failures
        return {"available": False, "version": None, "mps_available": False, "error": str(exc)}


def health_report() -> dict[str, Any]:
    torch_status = _torch_status()
    cache_root = Path(os.environ.get("HY3DGEN_MODELS", str(Path.home() / ".cache" / "hy3dgen"))).expanduser()
    return {
        "status": "healthy",
        "worker": "hunyuan3d-shape-worker",
        "version": "0.1.0",
        "python": sys.version.split()[0],
        "torch": torch_status,
        "rembg_installed": importlib.util.find_spec("rembg") is not None,
        "shape_package_present": (VENDORED_ROOT / "hy3dshape" / "__init__.py").is_file(),
        "multiview_package_present": (
            MULTIVIEW_PACKAGE_ROOT / "hy3dgen" / "shapegen" / "__init__.py"
        ).is_file(),
        "background_removal_enabled": os.environ.get("HY3D_REMOVE_BACKGROUND", "1").strip().lower()
        not in {"0", "false", "no", "off"},
        "model_cache_root": str(cache_root),
        "profiles": {
            "balanced": {"steps": 30, "octree_resolution": 256, "num_chunks": 20000},
            "quality": {"steps": 50, "octree_resolution": 384, "num_chunks": 20000},
            "preview": {"steps": 15, "octree_resolution": 192, "num_chunks": 20000},
        },
        "models": {
            "single_image": {"model_path": "tencent/Hunyuan3D-2.1", "subfolder": "hunyuan3d-dit-v2-1"},
            "multiview": {"model_path": "tencent/Hunyuan3D-2mv", "subfolder": "hunyuan3d-dit-v2-mv"},
        },
    }
