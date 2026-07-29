"""Small Apple Silicon entry point for Hunyuan3D-Shape-2.1.

Hunyuan-mcp-webui integration file, modified in 2026 for MPS/CPU selection.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")

import torch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "hy3dshape"))

from hy3dshape import Hunyuan3DDiTFlowMatchingPipeline  # noqa: E402


def choose_device(requested: str) -> str:
    if requested != "auto":
        return requested
    if torch.backends.mps.is_available() and torch.backends.mps.is_built():
        return "mps"
    return "cpu"


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Hunyuan3D-Shape on Apple Silicon.")
    parser.add_argument("image", type=Path)
    parser.add_argument("--output", type=Path, default=Path("shape_macos.glb"))
    parser.add_argument("--model-path", default="tencent/Hunyuan3D-2.1")
    parser.add_argument("--subfolder", default="hunyuan3d-dit-v2-1")
    parser.add_argument("--device", default="auto", choices=("auto", "mps", "cpu"))
    parser.add_argument("--dtype", default="float16", choices=("float16", "float32"))
    parser.add_argument("--steps", type=int, default=30)
    parser.add_argument("--octree-resolution", type=int, default=256)
    parser.add_argument("--num-chunks", type=int, default=20000)
    args = parser.parse_args()

    device = choose_device(args.device)
    dtype = torch.float16 if args.dtype == "float16" and device != "cpu" else torch.float32
    if not args.image.exists():
        raise FileNotFoundError(args.image)

    print(f"Loading Hunyuan3D-2.1 on {device} ({dtype})")
    pipeline = Hunyuan3DDiTFlowMatchingPipeline.from_pretrained(
        args.model_path,
        subfolder=args.subfolder,
        device=device,
        dtype=dtype,
    )
    mesh = pipeline(
        image=str(args.image),
        num_inference_steps=args.steps,
        octree_resolution=args.octree_resolution,
        num_chunks=args.num_chunks,
    )[0]
    mesh.export(args.output)
    print(f"Saved: {args.output.resolve()}")


if __name__ == "__main__":
    main()
