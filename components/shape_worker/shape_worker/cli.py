"""Command-line interface for the standalone Shape worker."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from .contracts import CANONICAL_SCHEMA_VERSION, JobContractError
from .job_runner import run_job
from .runtime import health_report


def _print_json(value: Any, pretty: bool = False) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2 if pretty else None))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Hunyuan3D Shape worker CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    health = subparsers.add_parser("health", aliases=["health-check"], help="report runtime readiness")
    health.add_argument("--pretty", action="store_true", help="pretty-print JSON")

    run = subparsers.add_parser("run", help="execute a job_request.json")
    run.add_argument("--request", required=True, type=Path, help="path to job_request.json")
    run.add_argument("--mock", action="store_true", help="write a tiny GLB without loading model dependencies")
    run.add_argument("--pretty", action="store_true", help="pretty-print JSON")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command in {"health", "health-check"}:
        _print_json(health_report(), args.pretty)
        return 0

    try:
        result = run_job(args.request, mock=args.mock)
    except (JobContractError, OSError, ValueError) as exc:
        job_id = re.sub(r"[^A-Za-z0-9._-]", "-", args.request.stem)
        if not job_id or not job_id[0].isalnum():
            job_id = "invalid-request"
        _print_json(
            {
                "schema_version": CANONICAL_SCHEMA_VERSION,
                "job_id": job_id[:128],
                "worker": "shape",
                "operation": "shape_request_validation",
                "status": "failed",
                "artifacts": [],
                "warnings": [],
                "errors": [
                    {
                        "code": "invalid_request",
                        "message": str(exc) or type(exc).__name__,
                        "retryable": False,
                        "details": {"exception_type": type(exc).__name__},
                    }
                ],
            }
        )
        return 2
    _print_json(result, args.pretty)
    return 0 if result["status"] == "succeeded" else 1


if __name__ == "__main__":
    raise SystemExit(main())
