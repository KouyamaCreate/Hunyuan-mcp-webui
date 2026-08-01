"""Job orchestration for single and four-direction reference images."""

from __future__ import annotations

import os
import shutil
import struct
import time
import zlib
from pathlib import Path
from typing import Protocol

from .codex_client import CodexAppServerClient
from .models import (
    MULTIVIEW_OPERATION,
    MULTIVIEW_VIEWS,
    SINGLE_OPERATION,
    GeneratedImage,
    JobRequest,
    JobResult,
    utc_now,
)


class ImageGenerator(Protocol):
    """Minimal generator interface used by the worker and its mock tests."""

    def generate_image(
        self,
        prompt: str,
        output_path: str | Path,
        *,
        model: str | None = None,
        reference_image: str | Path | None = None,
        timeout: float = 300.0,
    ) -> GeneratedImage:
        ...


_VIEW_PROMPTS = {
    "front": "Camera: front view, centered orthographic studio product render.",
    "left": "Camera: left side view, 90 degrees from front, centered orthographic studio product render.",
    "back": "Camera: back view, 180 degrees from front, centered orthographic studio product render.",
    "right": "Camera: right side view, 270 degrees from front, centered orthographic studio product render.",
}


def _write_mock_png(path: Path, *, size: int = 64) -> None:
    """Write a deterministic valid RGBA PNG without model or image dependencies."""

    def chunk(kind: bytes, payload: bytes) -> bytes:
        checksum = zlib.crc32(kind + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", checksum)

    pixel = bytes((245, 245, 245, 255))
    scanlines = b"".join(b"\x00" + pixel * size for _ in range(size))
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(scanlines, level=9))
        + chunk(b"IEND", b"")
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)


class ReferenceImageWorker:
    """Run one isolated reference-image job and persist its JSON result."""

    def __init__(
        self,
        *,
        generator: ImageGenerator | None = None,
        workspace: str | Path | None = None,
        app_server_cwd: str | Path | None = None,
        codex_bin: str | None = None,
    ) -> None:
        self.workspace = Path(
            workspace or os.environ.get("HY3D_IMAGE_WORKSPACE") or (Path.cwd() / "jobs")
        ).expanduser().resolve()
        self.generator = generator or CodexAppServerClient(codex_bin=codex_bin, cwd=app_server_cwd)

    def run(self, request: JobRequest, *, result_path: str | Path | None = None) -> JobResult:
        job_dir = request.resolve_output_dir(self.workspace)
        job_dir.mkdir(parents=True, exist_ok=True)
        result_file = Path(result_path).expanduser() if result_path else job_dir / "job_result.json"
        if not result_file.is_absolute():
            result_file = job_dir / result_file

        views = ("single",) if request.operation == SINGLE_OPERATION else MULTIVIEW_VIEWS
        started_monotonic = time.monotonic()
        result = JobResult(
            job_id=request.job_id,
            operation=request.operation,
            status="running",
            started_at=utc_now(),
            metrics={
                "provider": "mock_deterministic_image" if request.backend == "mock" else "codex_app_server_native_image_gen",
                "backend": request.backend,
                "device": "mock" if request.backend == "mock" else "codex_app_server",
                "background_policy": "transparent_preferred_white_fallback",
                "prompt": request.prompt,
                "model": request.model,
                "views": list(views),
                "request_metadata": request.metadata,
                "request_normalized": True,
            },
        )

        try:
            # Persist one canonical request beside the result. A legacy input
            # file is never overwritten when it lives outside this job dir.
            request.write(job_dir / "job_request.json", output_directory=".")
            if request.backend == "mock":
                self._run_mock(request, job_dir, result)
            elif request.operation == SINGLE_OPERATION:
                self._run_single(request, job_dir, result)
            else:
                self._run_multiview(request, job_dir, result)
            result.status = "succeeded"
        except Exception as exc:  # Persist partial artifacts before reporting the failure.
            result.status = "failed"
            result.errors.append(
                {
                    "code": "IMAGE_GENERATION_FAILED",
                    "message": str(exc) or type(exc).__name__,
                    "retryable": type(exc).__name__ in {
                        "CodexAppServerError",
                        "CodexImageGenerationError",
                        "TimeoutError",
                    },
                    "details": {
                        "exception_type": type(exc).__name__,
                        "completed_artifact_count": len(result.artifacts),
                    },
                }
            )
        finally:
            result.metrics["duration_seconds"] = round(time.monotonic() - started_monotonic, 3)
            result.finished_at = utc_now()
            result.write(result_file)

        return result

    @staticmethod
    def _run_mock(request: JobRequest, job_dir: Path, result: JobResult) -> None:
        views = ("single",) if request.operation == SINGLE_OPERATION else MULTIVIEW_VIEWS
        for view in views:
            name = "image" if view == "single" else view
            path = job_dir / f"{name}.png"
            _write_mock_png(path)
            generated = GeneratedImage.from_file(
                path,
                source="mock/deterministic-png-v1",
                mime_type="image/png",
            )
            result.artifacts.append(generated.to_artifact(view=view, job_dir=job_dir))

    def _run_single(self, request: JobRequest, job_dir: Path, result: JobResult) -> None:
        if request.concept_image_path is not None:
            generated = self._materialize_concept(request.concept_image_path, job_dir / "image.png")
            result.artifacts.append(generated.to_artifact(view="single", job_dir=job_dir))
            result.metrics["concept_image_used"] = True
            return
        generated = self.generator.generate_image(
            request.prompt,
            job_dir / "image.png",
            model=request.model,
            timeout=request.timeout_seconds,
        )
        result.artifacts.append(generated.to_artifact(view="single", job_dir=job_dir))

    def _run_multiview(self, request: JobRequest, job_dir: Path, result: JobResult) -> None:
        front: GeneratedImage | None = None
        if request.concept_image_path is not None:
            front = self._materialize_concept(request.concept_image_path, job_dir / "front.png")
            result.artifacts.append(front.to_artifact(view="front", job_dir=job_dir))
            result.metrics["concept_image_used"] = True
        for view in MULTIVIEW_VIEWS:
            if view == "front" and front is not None:
                continue
            prompt = f"{request.prompt}. {_VIEW_PROMPTS[view]}"
            generated = self.generator.generate_image(
                prompt,
                job_dir / f"{view}.png",
                model=request.model,
                reference_image=front.path if front else None,
                timeout=request.timeout_seconds,
            )
            result.artifacts.append(generated.to_artifact(view=view, job_dir=job_dir))
            if view == "front":
                front = generated

    @staticmethod
    def _materialize_concept(source: Path, output: Path) -> GeneratedImage:
        if not source.is_file():
            raise FileNotFoundError(f"concept image was not found: {source}")
        if source.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
            raise ValueError("concept image must be PNG, JPEG, or WebP")
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, output)
        return GeneratedImage.from_file(output, source="caller_concept_image")
