"""Command-line interface for health, preflight, validation, and generation."""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path
from typing import Any

from . import SCHEMA_VERSION
from .contract import ContractError, load_request, validate_request
from .health import health_report
from .worker import preflight_request, run_job


def _dump(value: Any, pretty: bool = True) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2 if pretty else None))


def _request_from_args(args: argparse.Namespace) -> dict[str, Any]:
    options = {
        "backend": args.backend,
        "device": args.device,
        "render_device": args.render_device,
        "low_memory": args.low_memory,
        "max_num_view": args.max_num_view,
        "resolution": args.resolution,
        "remesh": args.remesh,
        "allow_model_download": args.allow_model_download,
        "mock_texture_resolution": args.mock_texture_resolution,
    }
    if args.multiview_resolution is not None:
        options["multiview_resolution"] = args.multiview_resolution
    for key in ("paint_source", "realesrgan_ckpt", "model_id"):
        value = getattr(args, key, None)
        if value:
            options[key] = value
    return validate_request(
        {
            "schema_version": SCHEMA_VERSION,
            "job_id": args.job_id or uuid.uuid4().hex[:12],
            "worker": "texture",
            "operation": "generate_texture",
            "input": {"mesh_glb": args.mesh_glb, "reference_image": args.reference_image},
            "output": {"directory": args.output_dir, "glb_name": args.glb_name},
            "options": options,
        }
    )


def _add_generation_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--mesh-glb", required=True, help="Input shape GLB")
    parser.add_argument("--reference-image", required=True, help="Reference PNG/JPEG/WebP")
    parser.add_argument("--output-dir", required=True, help="Runtime artifact directory")
    parser.add_argument("--glb-name", default="textured_mesh.glb")
    parser.add_argument("--job-id")
    parser.add_argument("--backend", choices=["auto", "mock", "paint21"], default="mock")
    parser.add_argument("--device", choices=["auto", "cpu", "mps", "cuda"], default="auto")
    parser.add_argument("--render-device", choices=["auto", "cpu", "cuda"], default="auto")
    parser.add_argument("--low-memory", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--max-num-view", type=int, default=6)
    parser.add_argument("--resolution", type=int, choices=[512, 768], default=512)
    parser.add_argument("--multiview-resolution", type=int, choices=[256, 320, 384, 512])
    parser.add_argument("--remesh", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--allow-model-download", action=argparse.BooleanOptionalAction, default=False)
    parser.add_argument("--mock-texture-resolution", type=int, default=4)
    parser.add_argument("--paint-source")
    parser.add_argument("--realesrgan-ckpt")
    parser.add_argument("--model-id")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="texture-worker", description="Hunyuan3D-Paint-2.1 Texture Worker")
    subparsers = parser.add_subparsers(dest="command", required=True)

    health = subparsers.add_parser("health", help="Check worker and configured backend without loading weights")
    health.add_argument("--backend", choices=["auto", "mock", "paint21"], default="auto")
    health.add_argument("--compact", action="store_true")

    preflight = subparsers.add_parser("preflight", help="Check a backend before model initialization")
    preflight.add_argument("--backend", choices=["auto", "mock", "paint21"], default="paint21")
    preflight.add_argument("--device", choices=["auto", "cpu", "mps", "cuda"], default="auto")
    preflight.add_argument("--render-device", choices=["auto", "cpu", "cuda"], default="auto")
    preflight.add_argument("--low-memory", action=argparse.BooleanOptionalAction, default=True)
    preflight.add_argument("--max-num-view", type=int, default=6)
    preflight.add_argument("--resolution", type=int, choices=[512, 768], default=512)
    preflight.add_argument("--multiview-resolution", type=int, choices=[256, 320, 384, 512])
    preflight.add_argument("--remesh", action=argparse.BooleanOptionalAction, default=True)
    preflight.add_argument("--allow-model-download", action=argparse.BooleanOptionalAction, default=False)
    preflight.add_argument("--mock-texture-resolution", type=int, default=4)
    preflight.add_argument("--paint-source")
    preflight.add_argument("--realesrgan-ckpt")
    preflight.add_argument("--model-id")

    validate = subparsers.add_parser("validate", help="Validate a request JSON without running it")
    validate.add_argument("--request", required=True)

    run = subparsers.add_parser("run", help="Run a versioned job_request.json")
    run.add_argument("--request", required=True)

    generate = subparsers.add_parser("generate", help="Create and run a request from CLI flags")
    _add_generation_args(generate)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "health":
            report = health_report(args.backend)
            _dump(report, pretty=not args.compact)
            return 0 if report["status"] == "ok" else 1
        if args.command == "validate":
            request = load_request(args.request)
            _dump({"valid": True, "schema_version": request["schema_version"], "job_id": request["job_id"]})
            return 0
        if args.command == "preflight":
            raw = {
                "schema_version": SCHEMA_VERSION,
                "job_id": "preflight",
                "worker": "texture",
                "operation": "generate_texture",
                "input": {"mesh_glb": "preflight.glb", "reference_image": "preflight.png"},
                "output": {"directory": ".texture-worker-preflight"},
                "options": {
                    "backend": args.backend,
                    "device": args.device,
                    "render_device": args.render_device,
                    "low_memory": args.low_memory,
                    "max_num_view": args.max_num_view,
                    "resolution": args.resolution,
                    "remesh": args.remesh,
                    "allow_model_download": args.allow_model_download,
                    "mock_texture_resolution": args.mock_texture_resolution,
                    **({"multiview_resolution": args.multiview_resolution} if args.multiview_resolution else {}),
                    **({"paint_source": args.paint_source} if args.paint_source else {}),
                    **({"realesrgan_ckpt": args.realesrgan_ckpt} if args.realesrgan_ckpt else {}),
                    **({"model_id": args.model_id} if args.model_id else {}),
                },
            }
            report = preflight_request(raw)
            _dump(report)
            return 0 if report["backend_preflight"]["ready"] else 2
        if args.command == "run":
            request = load_request(args.request)
            result = run_job(request)
        elif args.command == "generate":
            result = run_job(_request_from_args(args))
        else:
            raise ContractError(f"unknown command: {args.command}")
        _dump(result)
        return 0 if result["status"] == "succeeded" else 1
    except (ContractError, OSError, RuntimeError) as exc:
        _dump({"status": "failed", "error": {"type": type(exc).__name__, "message": str(exc)}})
        return 2


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
