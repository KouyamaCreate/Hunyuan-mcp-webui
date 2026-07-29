"""MCP server for Hunyuan-mcp-webui on Apple Silicon.

The server uses the MCP stdio transport so desktop applications can launch it
as a child process.  Model imports and weights are intentionally lazy: health
and discovery calls do not load the multi-gigabyte Shape model.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import io
import os
import sys
import threading
import time
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any, Optional

os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")

from mcp.server.fastmcp import FastMCP


ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "hy3dshape"))

mcp = FastMCP(
    "Hunyuan-mcp-webui",
    instructions=(
        "Generate 3D meshes from local images with Hunyuan3D-2.1 or from "
        "front/left/back/right multiview images with Hunyuan3D-2mv. "
        "Shape inference uses Apple MPS when available and falls back to CPU. "
        "The generation tools write a GLB file and return its absolute path."
    ),
    json_response=True,
)

_PIPELINE_CACHE: dict[tuple[str, str, str, str], Any] = {}
_PIPELINE_LOCK = threading.RLock()
_INFERENCE_LOCK = threading.Lock()


def _choose_device(requested: str) -> str:
    if requested not in {"auto", "mps", "cpu"}:
        raise ValueError("device must be one of: auto, mps, cpu")

    if requested == "cpu":
        return "cpu"

    import torch

    mps_available = torch.backends.mps.is_available() and torch.backends.mps.is_built()
    if requested == "mps":
        if not mps_available:
            raise RuntimeError("MPS is not available in this Python environment")
        return "mps"
    return "mps" if mps_available else "cpu"


def _resolve_input_path(value: str) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = ROOT / path
    path = path.resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Input image was not found: {path}")
    return path


def _resolve_output_path(value: str) -> Path:
    if value:
        path = Path(value).expanduser()
        if not path.is_absolute():
            path = ROOT / path
    else:
        path = ROOT / "mcp_output" / f"shape_{int(time.time() * 1000)}.glb"
    path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _decode_base64_image(value: str) -> Any:
    from PIL import Image

    payload = value.strip()
    if payload.startswith("data:") and "," in payload:
        payload = payload.split(",", 1)[1]
    try:
        raw = base64.b64decode(payload, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError("image_base64 is not valid base64 data") from exc
    try:
        return Image.open(io.BytesIO(raw)).convert("RGBA")
    except Exception as exc:
        raise ValueError("image_base64 does not contain a readable image") from exc


def _load_pipeline(model_path: str, subfolder: str, device: str, dtype_name: str) -> Any:
    key = (model_path, subfolder, device, dtype_name)
    with _PIPELINE_LOCK:
        if key in _PIPELINE_CACHE:
            return _PIPELINE_CACHE[key]

        import torch

        dtype = torch.float16 if dtype_name == "float16" and device != "cpu" else torch.float32
        # The model package emits progress/debug prints to stdout.  stdio MCP
        # reserves stdout for JSON-RPC, so redirect model output to stderr.
        with redirect_stdout(sys.stderr):
            from hy3dshape import Hunyuan3DDiTFlowMatchingPipeline

            pipeline = Hunyuan3DDiTFlowMatchingPipeline.from_pretrained(
                model_path,
                subfolder=subfolder,
                device=device,
                dtype=dtype,
            )
        _PIPELINE_CACHE[key] = pipeline
        return pipeline


def _mesh_counts(mesh: Any) -> tuple[int, int]:
    vertices = getattr(mesh, "vertices", None)
    faces = getattr(mesh, "faces", None)
    return int(len(vertices)) if vertices is not None else 0, int(len(faces)) if faces is not None else 0


def _validate_shape_options(dtype: str, steps: int, octree_resolution: int, num_chunks: int, seed: int) -> None:
    if dtype not in {"float16", "float32"}:
        raise ValueError("dtype must be float16 or float32")
    if not 1 <= steps <= 100:
        raise ValueError("steps must be between 1 and 100")
    if not 64 <= octree_resolution <= 512:
        raise ValueError("octree_resolution must be between 64 and 512")
    if num_chunks < 1:
        raise ValueError("num_chunks must be positive")
    if seed < 0:
        raise ValueError("seed must be non-negative")


def _generate_shape_from_input(
    image: Any,
    output: Path,
    model_path: str,
    subfolder: str,
    device: str,
    dtype: str,
    steps: int,
    guidance_scale: float,
    seed: int,
    octree_resolution: int,
    num_chunks: int,
) -> dict[str, Any]:
    actual_device = _choose_device(device)
    actual_dtype = dtype if actual_device != "cpu" else "float32"
    pipeline = _load_pipeline(model_path, subfolder, actual_device, actual_dtype)

    import torch

    generator = torch.Generator().manual_seed(seed)
    started = time.perf_counter()
    with _INFERENCE_LOCK, redirect_stdout(sys.stderr):
        mesh = pipeline(
            image=image,
            num_inference_steps=steps,
            guidance_scale=guidance_scale,
            generator=generator,
            octree_resolution=octree_resolution,
            num_chunks=num_chunks,
            output_type="trimesh",
        )[0]
        mesh.export(str(output))
    duration = time.perf_counter() - started
    vertices, faces = _mesh_counts(mesh)

    return {
        "status": "completed",
        "output_path": str(output),
        "device": actual_device,
        "dtype": actual_dtype,
        "steps": steps,
        "octree_resolution": octree_resolution,
        "num_chunks": num_chunks,
        "vertices": vertices,
        "faces": faces,
        "duration_seconds": round(duration, 2),
    }


def generate_shape_from_views(
    views: dict[str, Any],
    output_path: str = "",
    model_path: str = "tencent/Hunyuan3D-2mv",
    subfolder: str = "hunyuan3d-dit-v2-mv",
    device: str = "auto",
    dtype: str = "float16",
    steps: int = 5,
    guidance_scale: float = 7.5,
    seed: int = 1234,
    octree_resolution: int = 128,
    num_chunks: int = 512,
) -> dict[str, Any]:
    """Generate a GLB from a front/left/back/right multiview image mapping.

    This helper is shared by the browser API and the MCP tool.  Values may be
    absolute image paths, relative paths under this repository, or PIL images.
    """

    _validate_shape_options(dtype, steps, octree_resolution, num_chunks, seed)
    allowed = {"front", "left", "back", "right"}
    unknown = set(views) - allowed
    if unknown:
        raise ValueError(f"Unsupported view names: {sorted(unknown)}")
    if not views:
        raise ValueError("At least one view image is required")

    normalized: dict[str, Any] = {}
    for view_name, value in views.items():
        if isinstance(value, Path):
            normalized[view_name] = str(value.resolve())
        elif isinstance(value, str):
            normalized[view_name] = str(_resolve_input_path(value))
        else:
            normalized[view_name] = value

    output = _resolve_output_path(output_path)
    result = _generate_shape_from_input(
        normalized,
        output,
        model_path,
        subfolder,
        device,
        dtype,
        steps,
        guidance_scale,
        seed,
        octree_resolution,
        num_chunks,
    )
    result["views"] = sorted(normalized)
    return result


@mcp.tool()
def health_check() -> dict[str, Any]:
    """Return server and Apple Silicon runtime status without loading model weights."""

    import torch

    mps_available = torch.backends.mps.is_available() and torch.backends.mps.is_built()
    return {
        "status": "healthy",
        "server": "Hunyuan-mcp-webui",
        "python": sys.version.split()[0],
        "torch": torch.__version__,
        "mps_available": bool(mps_available),
        "cached_pipelines": len(_PIPELINE_CACHE),
    }


@mcp.tool()
def model_info(
    model_path: str = "tencent/Hunyuan3D-2.1",
    subfolder: str = "hunyuan3d-dit-v2-1",
) -> dict[str, Any]:
    """Describe the configured Shape model and local Hugging Face cache location."""

    cache_root = os.environ.get("HY3DGEN_MODELS", str(Path.home() / ".cache" / "hy3dgen"))
    local_model = Path(cache_root).expanduser() / model_path / subfolder
    return {
        "model_path": model_path,
        "subfolder": subfolder,
        "local_cache_path": str(local_model),
        "local_cache_exists": local_model.exists(),
        "supported_devices": ["auto", "mps", "cpu"],
        "supported_input": ["image_path", "image_base64", "multiview_image_paths"],
        "output_format": "glb",
    }


@mcp.tool()
def generate_shape(
    image_path: str = "",
    image_base64: str = "",
    output_path: str = "",
    model_path: str = "tencent/Hunyuan3D-2.1",
    subfolder: str = "hunyuan3d-dit-v2-1",
    device: str = "auto",
    dtype: str = "float16",
    steps: int = 50,
    guidance_scale: float = 7.5,
    seed: int = 1234,
    octree_resolution: int = 384,
    num_chunks: int = 8000,
) -> dict[str, Any]:
    """Generate an untextured GLB from a local image or base64-encoded image.

    Use image_path for normal local integrations.  image_base64 is useful when
    the calling program cannot share a filesystem with this MCP process.  The
    returned output_path is absolute and points to the generated GLB.
    """

    if bool(image_path) == bool(image_base64):
        raise ValueError("Provide exactly one of image_path or image_base64")
    _validate_shape_options(dtype, steps, octree_resolution, num_chunks, seed)
    output = _resolve_output_path(output_path)
    image: Any = _resolve_input_path(image_path) if image_path else _decode_base64_image(image_base64)
    return _generate_shape_from_input(
        str(image) if isinstance(image, Path) else image,
        output,
        model_path,
        subfolder,
        device,
        dtype,
        steps,
        guidance_scale,
        seed,
        octree_resolution,
        num_chunks,
    )


@mcp.tool()
def generate_shape_multiview(
    front_image_path: str = "",
    left_image_path: str = "",
    back_image_path: str = "",
    right_image_path: str = "",
    output_path: str = "",
    model_path: str = "tencent/Hunyuan3D-2mv",
    subfolder: str = "hunyuan3d-dit-v2-mv",
    device: str = "auto",
    dtype: str = "float16",
    steps: int = 5,
    guidance_scale: float = 7.5,
    seed: int = 1234,
    octree_resolution: int = 128,
    num_chunks: int = 512,
) -> dict[str, Any]:
    """Generate a GLB from any supplied front/left/back/right image paths."""

    views = {
        name: path
        for name, path in {
            "front": front_image_path,
            "left": left_image_path,
            "back": back_image_path,
            "right": right_image_path,
        }.items()
        if path
    }
    return generate_shape_from_views(
        views=views,
        output_path=output_path,
        model_path=model_path,
        subfolder=subfolder,
        device=device,
        dtype=dtype,
        steps=steps,
        guidance_scale=guidance_scale,
        seed=seed,
        octree_resolution=octree_resolution,
        num_chunks=num_chunks,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Hunyuan-mcp-webui MCP stdio server.")
    parser.parse_args()
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
