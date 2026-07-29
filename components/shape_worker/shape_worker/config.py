"""Runtime defaults and profile handling for the Shape worker."""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass
from typing import Any, Mapping


PROFILE_DEFAULTS: dict[str, dict[str, int]] = {
    "balanced": {"steps": 30, "octree_resolution": 256, "num_chunks": 20000},
    "quality": {"steps": 50, "octree_resolution": 384, "num_chunks": 20000},
    "preview": {"steps": 15, "octree_resolution": 192, "num_chunks": 20000},
}
DEFAULT_PROFILE = "balanced"

MODEL_DEFAULTS: dict[str, dict[str, str]] = {
    "single_image": {
        "model_path": "tencent/Hunyuan3D-2.1",
        "subfolder": "hunyuan3d-dit-v2-1",
    },
    "multiview": {
        "model_path": "tencent/Hunyuan3D-2mv",
        "subfolder": "hunyuan3d-dit-v2-mv",
    },
}


@dataclass(frozen=True)
class ShapeOptions:
    profile: str
    device: str
    dtype: str
    steps: int
    octree_resolution: int
    num_chunks: int
    guidance_scale: float
    seed: int
    model_path: str
    subfolder: str

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def env_flag(name: str, default: bool = True) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() not in {"0", "false", "no", "off"}


def profile_options(profile: str) -> dict[str, int]:
    try:
        return dict(PROFILE_DEFAULTS[profile])
    except KeyError as exc:
        available = ", ".join(PROFILE_DEFAULTS)
        raise ValueError(f"profile must be one of: {available}") from exc


def _value(request: Mapping[str, Any], options: Mapping[str, Any], name: str, default: Any) -> Any:
    if name in options:
        return options[name]
    return request.get(name, default)


def options_from_request(request: Mapping[str, Any]) -> ShapeOptions:
    """Resolve a request's profile, overrides, model, and device settings."""

    mode = request["mode"]
    options = request.get("options") or {}
    if not isinstance(options, Mapping):
        raise ValueError("options must be an object")

    profile = str(_value(request, options, "profile", os.environ.get("HY3D_SHAPE_PROFILE", DEFAULT_PROFILE)))
    resolved = profile_options(profile)
    for name in ("steps", "octree_resolution", "num_chunks"):
        if name in options or name in request:
            resolved[name] = int(_value(request, options, name, resolved[name]))

    device = str(_value(request, options, "device", os.environ.get("HY3D_DEVICE", "auto")))
    dtype = str(_value(request, options, "dtype", os.environ.get("HY3D_DTYPE", "float16")))
    guidance_scale = float(_value(request, options, "guidance_scale", 7.5))
    seed = int(_value(request, options, "seed", 1234))

    model_defaults = MODEL_DEFAULTS[mode]
    model = options.get("model", request.get("model")) or {}
    if not isinstance(model, Mapping):
        raise ValueError("options.model must be an object")
    env_model = "HY3D_MV_MODEL" if mode == "multiview" else "HY3D_SHAPE_MODEL"
    env_subfolder = "HY3D_MV_SUBFOLDER" if mode == "multiview" else "HY3D_SHAPE_SUBFOLDER"
    model_path = str(
        model.get(
            "model_path",
            options.get("model_path", os.environ.get(env_model, model_defaults["model_path"])),
        )
    )
    subfolder = str(
        model.get(
            "subfolder",
            options.get("subfolder", os.environ.get(env_subfolder, model_defaults["subfolder"])),
        )
    )

    result = ShapeOptions(
        profile=profile,
        device=device,
        dtype=dtype,
        steps=resolved["steps"],
        octree_resolution=resolved["octree_resolution"],
        num_chunks=resolved["num_chunks"],
        guidance_scale=guidance_scale,
        seed=seed,
        model_path=model_path,
        subfolder=subfolder,
    )
    validate_options(result)
    return result


def validate_options(options: ShapeOptions) -> None:
    if options.device not in {"auto", "mps", "cpu"}:
        raise ValueError("device must be one of: auto, mps, cpu")
    if options.dtype not in {"float16", "float32"}:
        raise ValueError("dtype must be float16 or float32")
    if not 1 <= options.steps <= 100:
        raise ValueError("steps must be between 1 and 100")
    if not 64 <= options.octree_resolution <= 512:
        raise ValueError("octree_resolution must be between 64 and 512")
    if options.num_chunks < 1:
        raise ValueError("num_chunks must be positive")
    if options.seed < 0:
        raise ValueError("seed must be non-negative")
    if options.guidance_scale < 0:
        raise ValueError("guidance_scale must be non-negative")
