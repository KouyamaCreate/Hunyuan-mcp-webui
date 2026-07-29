"""Lazy Hunyuan3D-2.1 / 2mv inference adapter."""

from __future__ import annotations

import sys
import threading
import time
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any

from .config import ShapeOptions
from .preprocess import BackgroundRemover, prepare_shape_image
from .runtime import choose_device, ensure_shape_package_on_path


_PIPELINE_CACHE: dict[tuple[str, str, str, str, str], Any] = {}
_PIPELINE_LOCK = threading.RLock()
_INFERENCE_LOCK = threading.Lock()


def _mesh_counts(mesh: Any) -> tuple[int, int]:
    vertices = getattr(mesh, "vertices", None)
    faces = getattr(mesh, "faces", None)
    return int(len(vertices)) if vertices is not None else 0, int(len(faces)) if faces is not None else 0


def load_pipeline(options: ShapeOptions, actual_device: str, actual_dtype: str, mode: str) -> Any:
    key = (mode, options.model_path, options.subfolder, actual_device, actual_dtype)
    with _PIPELINE_LOCK:
        if key in _PIPELINE_CACHE:
            return _PIPELINE_CACHE[key]

        import torch

        dtype = torch.float16 if actual_dtype == "float16" and actual_device != "cpu" else torch.float32
        ensure_shape_package_on_path(mode)
        # The vendored model code can log to stdout. Keep CLI stdout JSON clean.
        with redirect_stdout(sys.stderr):
            if mode == "multiview":
                from hy3dgen.shapegen import Hunyuan3DDiTFlowMatchingPipeline
            else:
                from hy3dshape import Hunyuan3DDiTFlowMatchingPipeline

            pipeline = Hunyuan3DDiTFlowMatchingPipeline.from_pretrained(
                options.model_path,
                subfolder=options.subfolder,
                device=actual_device,
                dtype=dtype,
            )
        _PIPELINE_CACHE[key] = pipeline
        return pipeline


class ShapeEngine:
    """Generate an untextured GLB from one or more reference images."""

    def __init__(self, background_remover: BackgroundRemover | None = None) -> None:
        self.background_remover = background_remover

    def generate(self, request: dict[str, Any], output_path: Path, options: ShapeOptions) -> dict[str, Any]:
        actual_device = choose_device(options.device)
        actual_dtype = options.dtype if actual_device != "cpu" else "float32"

        prepared: Any
        background_removed: dict[str, bool] = {}
        if request["mode"] == "single_image":
            prepared, removed = prepare_shape_image(
                request["input"]["image_path"], remover=self.background_remover
            )
            background_removed["image"] = removed
        else:
            prepared = {}
            for view, image_path in request["input"]["views"].items():
                prepared[view], removed = prepare_shape_image(image_path, remover=self.background_remover)
                background_removed[view] = removed

        pipeline = load_pipeline(options, actual_device, actual_dtype, request["mode"])
        import torch

        generator = torch.Generator().manual_seed(options.seed)
        started = time.perf_counter()
        with _INFERENCE_LOCK, redirect_stdout(sys.stderr):
            mesh_result = pipeline(
                image=prepared,
                num_inference_steps=options.steps,
                guidance_scale=options.guidance_scale,
                generator=generator,
                octree_resolution=options.octree_resolution,
                num_chunks=options.num_chunks,
                output_type="trimesh",
            )
            mesh = mesh_result[0]
            output_path.parent.mkdir(parents=True, exist_ok=True)
            mesh.export(str(output_path))
        duration = time.perf_counter() - started
        vertices, faces = _mesh_counts(mesh)
        return {
            "device": actual_device,
            "dtype": actual_dtype,
            "model_path": options.model_path,
            "subfolder": options.subfolder,
            "profile": options.profile,
            "steps": options.steps,
            "octree_resolution": options.octree_resolution,
            "num_chunks": options.num_chunks,
            "guidance_scale": options.guidance_scale,
            "seed": options.seed,
            "background_removed": background_removed,
            "vertices": vertices,
            "faces": faces,
            "duration_seconds": round(duration, 2),
        }
