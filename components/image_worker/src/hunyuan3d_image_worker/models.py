"""Data models and JSON serialization for the v1 image-worker contract."""

from __future__ import annotations

import hashlib
import json
import math
import mimetypes
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "1.0.0"
WORKER_NAME = "image"
WORKER_DISPLAY_NAME = "hunyuan3d-image-worker"
SINGLE_OPERATION = "generate_reference_single"
MULTIVIEW_OPERATION = "generate_reference_multiview"
SUPPORTED_OPERATIONS = {SINGLE_OPERATION, MULTIVIEW_OPERATION}
MULTIVIEW_VIEWS = ("front", "left", "back", "right")
JOB_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
LEGACY_SCHEMA_VERSIONS = {"1.0", "1.0.0"}
LEGACY_OPERATION_MAP = {
    "generate_image": SINGLE_OPERATION,
    "generate_multiview": MULTIVIEW_OPERATION,
}


class JobRequestError(ValueError):
    """Raised when a job request does not match the worker contract."""


def utc_now() -> str:
    """Return a JSON-friendly UTC timestamp."""

    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _require_non_empty_string(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise JobRequestError(f"{field_name} must be a non-empty string")
    return value.strip()


def _validate_job_id(value: Any, *, field_name: str = "job_id") -> str:
    job_id = _require_non_empty_string(value, field_name)
    if not JOB_ID_PATTERN.fullmatch(job_id):
        raise JobRequestError(
            f"{field_name} may contain only letters, numbers, '.', '_' and '-'; maximum length is 128"
        )
    return job_id


def _require_object(value: Any, field_name: str, *, default: dict[str, Any] | None = None) -> dict[str, Any]:
    if value is None and default is not None:
        return dict(default)
    if not isinstance(value, dict):
        raise JobRequestError(f"{field_name} must be a JSON object")
    return dict(value)


def _validate_timeout(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise JobRequestError("options.timeout_seconds must be a positive number")
    timeout_seconds = float(value)
    if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
        raise JobRequestError("options.timeout_seconds must be a positive finite number")
    return timeout_seconds


def _parse_optional_path(value: Any, *, field_name: str) -> Path | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise JobRequestError(f"{field_name} must be a non-empty string when provided")
    return Path(value).expanduser()


@dataclass(frozen=True)
class JobRequest:
    """Validated input normalized to the MCP v1 snake_case contract."""

    schema_version: str
    job_id: str
    worker: str
    operation: str
    input: dict[str, Any]
    options: dict[str, Any] = field(default_factory=dict)
    output: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    source_file: Path | None = None

    @property
    def prompt(self) -> str:
        return str(self.input["prompt"])

    @property
    def model(self) -> str | None:
        value = self.options.get("model")
        return str(value) if value is not None else None

    @property
    def backend(self) -> str:
        return str(self.options.get("backend", "native"))

    @property
    def timeout_seconds(self) -> float:
        return float(self.options.get("timeout_seconds", 300.0))

    @property
    def concept_image_path(self) -> Path | None:
        value = self.input.get("concept_image_path")
        if value is None:
            return None
        path = Path(str(value)).expanduser()
        if not path.is_absolute():
            base = self.source_file.parent if self.source_file else Path.cwd()
            path = base / path
        return path.resolve()

    @property
    def output_dir(self) -> Path | None:
        value = self.output.get("directory")
        if value is None:
            value = self.output.get("output_dir")
        return _parse_optional_path(value, field_name="output.directory")

    @classmethod
    def from_dict(cls, value: Any, *, source_file: Path | None = None) -> "JobRequest":
        if not isinstance(value, dict):
            raise JobRequestError("job request must be a JSON object")

        source = source_file.resolve() if source_file else None
        # The previous Worker accepted a root-level camelCase request. Keep it
        # as an input-only adapter; every serialized request is v1 snake_case.
        is_legacy = not any(key in value for key in ("schema_version", "worker", "input"))
        if is_legacy:
            return cls._from_legacy_dict(value, source_file=source)
        return cls._from_v1_dict(value, source_file=source)

    @classmethod
    def _from_v1_dict(cls, value: dict[str, Any], *, source_file: Path | None) -> "JobRequest":
        schema_version = value.get("schema_version")
        if schema_version != SCHEMA_VERSION:
            raise JobRequestError(
                f"unsupported schema_version: {schema_version!r}; expected {SCHEMA_VERSION!r}"
            )
        job_id = _validate_job_id(value.get("job_id"))
        worker = _require_non_empty_string(value.get("worker"), "worker")
        if worker != WORKER_NAME:
            raise JobRequestError(f"worker must be {WORKER_NAME!r} for this project")
        operation = _normalize_operation(value.get("operation"))
        input_value = _require_object(value.get("input"), "input")
        prompt = _require_non_empty_string(input_value.get("prompt"), "input.prompt")
        input_value["prompt"] = prompt
        concept_image = input_value.get("concept_image_path")
        if concept_image is not None:
            input_value["concept_image_path"] = _require_non_empty_string(
                concept_image, "input.concept_image_path"
            )
        options = _require_object(value.get("options"), "options", default={})
        output = _require_object(value.get("output"), "output", default={})
        metadata = _require_object(value.get("metadata"), "metadata", default={})

        model = options.get("model")
        if model is not None:
            options["model"] = _require_non_empty_string(model, "options.model")
        backend = options.get("backend", "native")
        if backend not in {"native", "mock"}:
            raise JobRequestError("options.backend must be one of: native, mock")
        options["backend"] = backend
        options["timeout_seconds"] = _validate_timeout(options.get("timeout_seconds", 300.0))
        # Validate now so a malformed output directory cannot fail after a
        # partially-created job directory has already been selected.
        _parse_optional_path(
            output.get("directory", output.get("output_dir")),
            field_name="output.directory",
        )

        return cls(
            schema_version=SCHEMA_VERSION,
            job_id=job_id,
            worker=WORKER_NAME,
            operation=operation,
            input=input_value,
            options=options,
            output=output,
            metadata=metadata,
            source_file=source_file,
        )

    @classmethod
    def _from_legacy_dict(cls, value: dict[str, Any], *, source_file: Path | None) -> "JobRequest":
        legacy_schema_version = value.get("schemaVersion", "1.0")
        if legacy_schema_version not in LEGACY_SCHEMA_VERSIONS:
            raise JobRequestError(
                f"unsupported schemaVersion: {legacy_schema_version!r}; expected one of {sorted(LEGACY_SCHEMA_VERSIONS)!r}"
            )
        job_id = _validate_job_id(value.get("jobId") or uuid.uuid4().hex, field_name="jobId")
        operation = _normalize_operation(value.get("operation"))
        prompt = _require_non_empty_string(value.get("prompt"), "prompt")
        options: dict[str, Any] = {
            "timeout_seconds": _validate_timeout(value.get("timeoutSeconds", 300.0)),
        }
        model = value.get("model")
        if model is not None:
            options["model"] = _require_non_empty_string(model, "model")
        output_dir = _parse_optional_path(value.get("outputDir"), field_name="outputDir")
        output = {"directory": str(output_dir)} if output_dir is not None else {}
        metadata = _require_object(value.get("metadata"), "metadata", default={})
        return cls(
            schema_version=SCHEMA_VERSION,
            job_id=job_id,
            worker=WORKER_NAME,
            operation=operation,
            input={"prompt": prompt},
            options=options,
            output=output,
            metadata=metadata,
            source_file=source_file,
        )

    @classmethod
    def from_file(cls, path: str | Path) -> "JobRequest":
        request_path = Path(path).expanduser().resolve()
        try:
            value = json.loads(request_path.read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise JobRequestError(f"job request was not found: {request_path}") from exc
        except json.JSONDecodeError as exc:
            raise JobRequestError(f"job request is invalid JSON: {request_path}") from exc
        return cls.from_dict(value, source_file=request_path)

    def resolve_output_dir(self, workspace: Path) -> Path:
        """Resolve output.directory relative to the request file."""

        output_dir = self.output_dir
        if output_dir is not None:
            base = self.source_file.parent if self.source_file else Path.cwd()
            return (base / output_dir).resolve() if not output_dir.is_absolute() else output_dir.resolve()
        return (workspace / self.job_id).resolve()

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "job_id": self.job_id,
            "worker": WORKER_NAME,
            "operation": self.operation,
            "input": dict(self.input),
            "options": dict(self.options),
            "output": dict(self.output),
            "metadata": dict(self.metadata),
        }

    def write(self, path: str | Path, *, output_directory: str | None = None) -> Path:
        request_path = Path(path).expanduser().resolve()
        data = self.to_dict()
        if output_directory is not None:
            data["output"] = dict(data["output"])
            data["output"]["directory"] = output_directory
        request_path.parent.mkdir(parents=True, exist_ok=True)
        request_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return request_path


def _normalize_operation(value: Any) -> str:
    operation = _require_non_empty_string(value, "operation")
    operation = LEGACY_OPERATION_MAP.get(operation, operation)
    if operation not in SUPPORTED_OPERATIONS:
        supported = ", ".join(sorted(SUPPORTED_OPERATIONS))
        raise JobRequestError(f"unsupported operation {operation!r}; expected one of: {supported}")
    return operation


@dataclass(frozen=True)
class GeneratedImage:
    """A generated image materialized in the job directory."""

    path: Path
    source: str
    mime_type: str
    size_bytes: int
    sha256: str

    @classmethod
    def from_file(cls, path: str | Path, *, source: str, mime_type: str | None = None) -> "GeneratedImage":
        image_path = Path(path).resolve()
        payload = image_path.read_bytes()
        detected_mime = mime_type or mimetypes.guess_type(image_path.name)[0] or "application/octet-stream"
        return cls(
            path=image_path,
            source=source,
            mime_type=detected_mime,
            size_bytes=len(payload),
            sha256=hashlib.sha256(payload).hexdigest(),
        )

    def to_artifact(self, *, view: str, job_dir: Path) -> dict[str, Any]:
        try:
            relative_path = self.path.relative_to(job_dir.resolve())
        except ValueError:
            relative_path = Path(self.path.name)
        return {
            "id": f"reference_image_{view}",
            "kind": "image",
            "role": "reference_image",
            "path": relative_path.as_posix(),
            "media_type": self.mime_type,
            "sha256": self.sha256,
            "view": view,
            "metadata": {
                "source": self.source,
                "size_bytes": self.size_bytes,
            },
        }


@dataclass
class JobResult:
    """Serializable v1 result, including partial artifacts on failure."""

    job_id: str
    operation: str
    status: str
    started_at: str | None
    finished_at: str | None = None
    artifacts: list[dict[str, Any]] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    errors: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "job_id": self.job_id,
            "worker": WORKER_NAME,
            "operation": self.operation,
            "status": self.status,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "artifacts": self.artifacts,
            "metrics": self.metrics,
            "warnings": self.warnings,
            "errors": self.errors,
        }

    def write(self, path: str | Path) -> Path:
        result_path = Path(path).expanduser().resolve()
        result_path.parent.mkdir(parents=True, exist_ok=True)
        result_path.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return result_path
