"""Runtime configuration and Apple Silicon device separation."""

from __future__ import annotations

import importlib.util
import os
import platform
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Paint 2.1 still uses operators that PyTorch 2.5 does not implement on MPS.
# This must be set before the first torch import in the worker process.
os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")
# Diffusers otherwise reuses an older copy of the local custom pipeline under
# a generic "local" module name. Version the cache for this Mac patch set.
os.environ.setdefault(
    "HF_MODULES_CACHE",
    str(Path.home() / ".cache" / "huggingface" / "modules-hunyuan3d-macos-v5"),
)


class ConfigError(RuntimeError):
    """Raised when a requested runtime configuration is unavailable."""


def _torch_info() -> dict[str, Any]:
    info: dict[str, Any] = {"installed": False, "version": None, "mps_built": False, "mps_available": False, "cuda_available": False}
    if importlib.util.find_spec("torch") is None:
        return info
    try:
        import torch

        info.update(
            installed=True,
            version=getattr(torch, "__version__", None),
            mps_built=bool(getattr(torch.backends.mps, "is_built", lambda: False)()),
            mps_available=bool(getattr(torch.backends.mps, "is_available", lambda: False)()),
            cuda_available=bool(torch.cuda.is_available()),
        )
    except Exception as exc:  # health must remain usable when torch is broken
        info["error"] = f"torch probe failed: {exc}"
    return info


def resolve_device(requested: str = "auto", render_device: str = "auto") -> "DevicePlan":
    torch_info = _torch_info()
    if requested == "auto":
        if torch_info["mps_available"] and torch_info["mps_built"]:
            model = "mps"
        elif torch_info["cuda_available"]:
            model = "cuda"
        else:
            model = "cpu"
    else:
        model = requested
        if model == "mps" and not (torch_info["mps_available"] and torch_info["mps_built"]):
            raise ConfigError("MPS was requested but torch MPS is not built or available")
        if model == "cuda" and not torch_info["cuda_available"]:
            raise ConfigError("CUDA was requested but torch.cuda.is_available() is false")
        if model == "mps" and not torch_info["installed"]:
            raise ConfigError("MPS requires PyTorch")

    if render_device == "auto":
        render = "cpu" if model == "mps" else model
    else:
        render = render_device
    if render == "mps":
        raise ConfigError("render_device=mps is unsupported: Paint rasterization and baking use CPU on macOS")
    if render == "cuda" and not torch_info["cuda_available"]:
        raise ConfigError("render_device=cuda was requested but CUDA is unavailable")
    return DevicePlan(
        requested_device=requested,
        model_device=model,
        render_device=render,
        torch=torch_info,
    )


@dataclass(frozen=True)
class DevicePlan:
    requested_device: str
    model_device: str
    render_device: str
    torch: dict[str, Any]

    def as_dict(self) -> dict[str, Any]:
        return {
            "requested_device": self.requested_device,
            "model_device": self.model_device,
            "render_device": self.render_device,
            "torch": self.torch,
        }


def health_runtime() -> dict[str, Any]:
    return {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "environment": {
            "HY3DPAINT_SOURCE": os.environ.get("HY3DPAINT_SOURCE"),
            "HY3D_TEXTURE_BACKEND": os.environ.get("HY3D_TEXTURE_BACKEND"),
        },
        "torch": _torch_info(),
    }
