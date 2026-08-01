from __future__ import annotations

import base64
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hunyuan3d_image_worker.codex_client import (
    CodexAppServerClient,
    CodexImageGenerationError,
    materialize_image_result,
)
from hunyuan3d_image_worker.cli import main
from hunyuan3d_image_worker.models import (
    GeneratedImage,
    JobRequest,
    JobResult,
    MULTIVIEW_OPERATION,
    SINGLE_OPERATION,
)
from hunyuan3d_image_worker.worker import ReferenceImageWorker


PNG_BYTES = b"\x89PNG\r\n\x1a\nmock-image"


class FakeGenerator:
    def __init__(self, *, fail_on: str | None = None) -> None:
        self.calls: list[dict[str, object]] = []
        self.fail_on = fail_on

    def generate_image(
        self,
        prompt: str,
        output_path: str | Path,
        *,
        model: str | None = None,
        reference_image: str | Path | None = None,
        timeout: float = 300.0,
    ) -> GeneratedImage:
        view = Path(output_path).stem
        self.calls.append(
            {"view": view, "prompt": prompt, "referenceImage": str(reference_image) if reference_image else None}
        )
        if view == self.fail_on:
            raise RuntimeError(f"mock failure on {view}")
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(PNG_BYTES)
        return GeneratedImage.from_file(path, source="mock", mime_type="image/png")


class ImageResultTests(unittest.TestCase):
    def test_base64_result_is_materialized(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            output = Path(temp_dir) / "image.png"
            encoded = base64.b64encode(PNG_BYTES).decode("ascii")
            artifact = materialize_image_result(None, f"data:image/png;base64,{encoded}", output)
            self.assertEqual(output.read_bytes(), PNG_BYTES)
            self.assertEqual(artifact.source, "base64_result")
            self.assertEqual(artifact.mime_type, "image/png")

    def test_saved_path_is_preferred(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            saved = root / "saved.png"
            saved.write_bytes(PNG_BYTES)
            output = root / "job" / "image.png"
            artifact = materialize_image_result(str(saved), "not-base64", output)
            self.assertEqual(output.read_bytes(), PNG_BYTES)
            self.assertEqual(artifact.source, "savedPath")

    def test_invalid_result_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            with self.assertRaises(CodexImageGenerationError):
                materialize_image_result(None, "not-an-image", Path(temp_dir) / "image.png")

    def test_native_client_mock_consumes_image_generation_item(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            encoded = base64.b64encode(PNG_BYTES).decode("ascii")
            mock_codex = root / "mock-codex"
            mock_codex.write_text(
                "#!/usr/bin/env python3\n"
                "import json\n"
                "import sys\n"
                f"encoded = {encoded!r}\n"
                "for line in sys.stdin:\n"
                "    message = json.loads(line)\n"
                "    method = message.get('method')\n"
                "    request_id = message.get('id')\n"
                "    if method == 'initialize':\n"
                "        print(json.dumps({'id': request_id, 'result': {}}), flush=True)\n"
                "    elif method == 'thread/start':\n"
                "        print(json.dumps({'id': request_id, 'result': {'thread': {'id': 'thread-1'}}}), flush=True)\n"
                "    elif method == 'turn/start':\n"
                "        print(json.dumps({'id': request_id, 'result': {'turn': {'id': 'turn-1'}}}), flush=True)\n"
                "        print(json.dumps({'method': 'item/completed', 'params': {'item': {'type': 'imageGeneration', 'result': 'data:image/png;base64,' + encoded}}}), flush=True)\n"
                "        print(json.dumps({'method': 'turn/completed', 'params': {'turn': {'id': 'turn-1', 'status': 'completed'}}}), flush=True)\n",
                encoding="utf-8",
            )
            mock_codex.chmod(0o755)
            output = root / "image.png"
            artifact = CodexAppServerClient(codex_bin=str(mock_codex), cwd=root).generate_image(
                "a mock asset",
                output,
                timeout=5,
            )
            self.assertEqual(artifact.source, "base64_result")
            self.assertEqual(output.read_bytes(), PNG_BYTES)


class ContractTests(unittest.TestCase):
    def test_legacy_request_is_normalized_to_v1_snake_case(self) -> None:
        request = JobRequest.from_dict(
            {
                "schemaVersion": "1.0",
                "jobId": "legacy-test",
                "operation": "generate_multiview",
                "prompt": "a toy airplane",
                "outputDir": "job",
                "timeoutSeconds": 12,
            }
        )
        normalized = request.to_dict()
        self.assertEqual(normalized["schema_version"], "1.0.0")
        self.assertEqual(normalized["worker"], "image")
        self.assertEqual(normalized["operation"], MULTIVIEW_OPERATION)
        self.assertEqual(normalized["input"]["prompt"], "a toy airplane")
        self.assertEqual(normalized["options"]["timeout_seconds"], 12.0)
        self.assertEqual(normalized["output"]["directory"], "job")
        self.assertNotIn("schemaVersion", normalized)
        self.assertNotIn("jobId", normalized)

    def test_canonical_request_is_accepted(self) -> None:
        request = JobRequest.from_dict(
            {
                "schema_version": "1.0.0",
                "job_id": "canonical-test",
                "worker": "image",
                "operation": SINGLE_OPERATION,
                "input": {"prompt": "a small red robot"},
                "options": {"timeout_seconds": 5},
                "output": {"directory": "."},
                "metadata": {"source": "test"},
            }
        )
        self.assertEqual(request.prompt, "a small red robot")
        self.assertEqual(request.timeout_seconds, 5.0)
        self.assertEqual(request.metadata["source"], "test")


class WorkerTests(unittest.TestCase):
    def test_mock_backend_never_calls_codex_generator(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            request = JobRequest.from_dict(
                {
                    "schema_version": "1.0.0",
                    "job_id": "mock-multiview",
                    "worker": "image",
                    "operation": MULTIVIEW_OPERATION,
                    "input": {"prompt": "not sent to Codex"},
                    "options": {"backend": "mock", "timeout_seconds": 1},
                    "output": {"directory": "job"},
                },
                source_file=root / "job_request.json",
            )

            class ForbiddenGenerator:
                def generate_image(self, *args, **kwargs):
                    raise AssertionError("mock backend called the Codex generator")

            result = ReferenceImageWorker(generator=ForbiddenGenerator(), workspace=root).run(request)
            self.assertEqual(result.status, "succeeded")
            self.assertEqual(result.metrics["backend"], "mock")
            self.assertEqual(result.metrics["device"], "mock")
            self.assertEqual([item["view"] for item in result.artifacts], ["front", "left", "back", "right"])
            for artifact in result.artifacts:
                payload = (root / "job" / artifact["path"]).read_bytes()
                self.assertTrue(payload.startswith(b"\x89PNG\r\n\x1a\n"))

    def test_single_job_writes_request_result_and_artifact(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            request_path = root / "job_request.json"
            request_path.write_text(
                json.dumps(
                    {
                        "schemaVersion": "1.0",
                        "jobId": "single-test",
                        "operation": "generate_image",
                        "prompt": "a small red robot",
                        "outputDir": "job",
                    }
                ),
                encoding="utf-8",
            )
            request = JobRequest.from_file(request_path)
            result = ReferenceImageWorker(generator=FakeGenerator(), workspace=root / "workspace").run(request)
            job_dir = root / "job"
            self.assertEqual(result.status, "succeeded")
            self.assertEqual(result.to_dict()["schema_version"], "1.0.0")
            self.assertEqual(result.to_dict()["worker"], "image")
            self.assertEqual(result.artifacts[0]["view"], "single")
            self.assertEqual(result.artifacts[0]["kind"], "image")
            self.assertEqual(result.artifacts[0]["role"], "reference_image")
            self.assertIn("media_type", result.artifacts[0])
            self.assertTrue((job_dir / "image.png").is_file())
            self.assertTrue((job_dir / "job_result.json").is_file())
            normalized_request = json.loads((job_dir / "job_request.json").read_text(encoding="utf-8"))
            self.assertEqual(normalized_request["schema_version"], "1.0.0")
            self.assertEqual(normalized_request["output"]["directory"], ".")

    def test_multiview_failure_keeps_partial_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            request = JobRequest.from_dict(
                {
                    "jobId": "multiview-test",
                    "operation": "generate_multiview",
                    "prompt": "a toy airplane",
                    "outputDir": "job",
                },
                source_file=root / "job_request.json",
            )
            fake = FakeGenerator(fail_on="back")
            result = ReferenceImageWorker(generator=fake, workspace=root / "workspace").run(request)
            self.assertEqual(result.status, "failed")
            self.assertEqual([item["view"] for item in result.artifacts], ["front", "left"])
            self.assertTrue((root / "job" / "front.png").is_file())
            self.assertTrue((root / "job" / "left.png").is_file())
            self.assertEqual(len(fake.calls), 3)
            self.assertTrue(fake.calls[1]["referenceImage"])
            saved_result = json.loads((root / "job" / "job_result.json").read_text(encoding="utf-8"))
            self.assertEqual(saved_result["status"], "failed")
            self.assertEqual(saved_result["artifacts"][0]["path"], "front.png")
            self.assertEqual(saved_result["artifacts"][0]["id"], "reference_image_front")
            self.assertEqual(saved_result["errors"][0]["code"], "IMAGE_GENERATION_FAILED")
            self.assertEqual(saved_result["errors"][0]["details"]["completed_artifact_count"], 2)


class CliTests(unittest.TestCase):
    def test_health_alias_writes_json_only_to_stdout(self) -> None:
        for command in ("health", "health-check"):
            stdout = io.StringIO()
            stderr = io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                exit_code = main([command, "--codex-bin", sys.executable])
            self.assertEqual(exit_code, 0)
            self.assertEqual(stderr.getvalue(), "")
            payload = json.loads(stdout.getvalue())
            self.assertEqual(payload["status"], "ok")

    def test_run_writes_only_result_json_to_stdout(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            request_path = root / "job_request.json"
            request_path.write_text(
                json.dumps(
                    {
                        "schema_version": "1.0.0",
                        "job_id": "cli-test",
                        "worker": "image",
                        "operation": SINGLE_OPERATION,
                        "input": {"prompt": "a mock asset"},
                        "options": {},
                        "output": {"directory": "."},
                        "metadata": {},
                    }
                ),
                encoding="utf-8",
            )

            class FakeWorker:
                def run(self, request: JobRequest, *, result_path: Path | None = None) -> JobResult:
                    return JobResult(
                        job_id=request.job_id,
                        operation=request.operation,
                        status="succeeded",
                        started_at="2026-07-29T00:00:00Z",
                        finished_at="2026-07-29T00:00:01Z",
                    )

            stdout = io.StringIO()
            stderr = io.StringIO()
            with patch("hunyuan3d_image_worker.cli.ReferenceImageWorker", return_value=FakeWorker()):
                with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                    exit_code = main(["run", "--request", str(request_path)])
            self.assertEqual(exit_code, 0)
            self.assertEqual(stderr.getvalue(), "")
            payload = json.loads(stdout.getvalue())
            self.assertEqual(payload["schema_version"], "1.0.0")
            self.assertEqual(payload["status"], "succeeded")


if __name__ == "__main__":
    unittest.main()
