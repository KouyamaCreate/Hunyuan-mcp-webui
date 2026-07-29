"""Command-line entry point for the Reference Image Worker."""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path
from typing import Any

from .codex_client import CodexAppServerClient
from .models import JobRequest, JobRequestError, MULTIVIEW_OPERATION, SINGLE_OPERATION
from .worker import ReferenceImageWorker


def _add_runtime_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--workspace", type=Path, help="default directory for jobs without outputDir")
    parser.add_argument("--app-server-cwd", type=Path, help="working directory for codex app-server")
    parser.add_argument("--codex-bin", help="codex executable path; defaults to HY3D_CODEX_BIN or PATH")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="hunyuan3d-image-worker")
    subparsers = parser.add_subparsers(dest="command", required=True)

    for health_name in ("health", "health-check"):
        health = subparsers.add_parser(health_name, help="check local Codex availability")
        # Retained for compatibility; health output is always JSON now.
        health.add_argument("--json", action="store_true", dest="as_json", help=argparse.SUPPRESS)
        health.add_argument("--app-server-cwd", type=Path, help="working directory for the executable check")
        health.add_argument("--codex-bin", help="codex executable path; defaults to HY3D_CODEX_BIN or PATH")

    run = subparsers.add_parser("run", help="run a job_request.json")
    run.add_argument("--request", required=True, type=Path, help="path to job_request.json")
    run.add_argument("--result", type=Path, help="optional path for job_result.json")
    _add_runtime_options(run)

    generate = subparsers.add_parser("generate", help="create a job request and run it")
    generate.add_argument("--prompt", required=True, help="object description")
    generate.add_argument("--output-dir", type=Path, help="job directory; defaults to workspace/<jobId>")
    generate.add_argument("--job-id", help="stable job identifier")
    generate.add_argument("--multiview", action="store_true", help="generate front/left/back/right")
    generate.add_argument("--model", help="optional Codex model override")
    generate.add_argument("--timeout", type=float, default=300.0, help="timeout per image in seconds")
    _add_runtime_options(generate)
    return parser


def _print_json(result: dict[str, Any]) -> None:
    print(json.dumps(result, ensure_ascii=False, indent=2))


def _make_worker(args: argparse.Namespace) -> ReferenceImageWorker:
    return ReferenceImageWorker(
        workspace=args.workspace,
        app_server_cwd=args.app_server_cwd,
        codex_bin=args.codex_bin,
    )


def _run_request(args: argparse.Namespace) -> int:
    try:
        request = JobRequest.from_file(args.request)
    except JobRequestError as exc:
        print(f"invalid job request: {exc}", file=sys.stderr)
        return 2
    result = _make_worker(args).run(request, result_path=args.result)
    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    return 0 if result.status == "succeeded" else 1


def _generate(args: argparse.Namespace) -> int:
    job_id = args.job_id or uuid.uuid4().hex
    operation = MULTIVIEW_OPERATION if args.multiview else SINGLE_OPERATION
    workspace = Path(args.workspace or (Path.cwd() / "jobs")).expanduser().resolve()
    job_dir = args.output_dir.expanduser().resolve() if args.output_dir else workspace / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    request_path = job_dir / "job_request.json"
    request_data = {
        "schema_version": "1.0.0",
        "job_id": job_id,
        "worker": "image",
        "operation": operation,
        "input": {"prompt": args.prompt},
        "options": {"timeout_seconds": args.timeout},
        "output": {"directory": "."},
        "metadata": {},
    }
    if args.model:
        request_data["options"]["model"] = args.model
    request_path.write_text(json.dumps(request_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return _run_request(argparse.Namespace(**{**vars(args), "request": request_path, "result": None}))


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command in {"health", "health-check"}:
        result = CodexAppServerClient(codex_bin=args.codex_bin, cwd=args.app_server_cwd).health_check()
        _print_json(result)
        return 0 if result["status"] == "ok" else 1
    if args.command == "run":
        return _run_request(args)
    if args.command == "generate":
        return _generate(args)
    raise AssertionError(f"unsupported command: {args.command}")


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
