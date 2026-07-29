from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from shape_worker.config import options_from_request
from shape_worker.contracts import CANONICAL_SCHEMA_VERSION, JobContractError, normalize_request
from shape_worker.job_runner import run_job
from shape_worker.runtime import health_report


RESULT_KEYS = {
    "schema_version",
    "job_id",
    "worker",
    "operation",
    "status",
    "started_at",
    "finished_at",
    "artifacts",
    "metrics",
    "warnings",
    "errors",
}


class WorkerContractTests(unittest.TestCase):
    def _write_request(self, root: Path, value: dict) -> Path:
        request_path = root / "job_request.json"
        request_path.write_text(json.dumps(value), encoding="utf-8")
        return request_path

    def test_health_does_not_require_model_or_weights(self) -> None:
        report = health_report()
        self.assertEqual(report["status"], "healthy")
        self.assertEqual(set(report["profiles"]), {"balanced", "quality", "preview"})
        self.assertIn("single_image", report["models"])
        self.assertIn("multiview", report["models"])

    def test_worker_v1_schema_copies_match_expected_contract(self) -> None:
        schema_dir = Path(__file__).parents[1] / "schemas" / "v1"
        request_schema = json.loads((schema_dir / "job_request.schema.json").read_text())
        result_schema = json.loads((schema_dir / "job_result.schema.json").read_text())
        manifest_schema = json.loads((schema_dir / "asset_manifest.schema.json").read_text())
        self.assertEqual(request_schema["properties"]["schema_version"]["const"], "1.0.0")
        self.assertEqual(result_schema["properties"]["schema_version"]["const"], "1.0.0")
        self.assertEqual(manifest_schema["properties"]["schema_version"]["const"], "1.0.0")
        self.assertEqual(result_schema["properties"]["status"]["enum"], ["queued", "running", "succeeded", "failed", "cancelled"])

    def test_v1_mock_single_writes_mesh_artifact_and_result(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "input.png").write_bytes(b"not decoded by mock")
            request_path = self._write_request(
                root,
                {
                    "schema_version": CANONICAL_SCHEMA_VERSION,
                    "job_id": "contract-single",
                    "worker": "shape",
                    "operation": "generate_shape_single",
                    "input": {"image_path": "input.png"},
                    "options": {"profile": "preview"},
                    "output": {"directory": "job-output"},
                },
            )
            result = run_job(request_path, mock=True)
            artifact = result["artifacts"][0]
            glb_path = Path(artifact["path"])
            result_path = root / "job-output" / "job_result.json"

            self.assertEqual(set(result), RESULT_KEYS)
            self.assertEqual(result["schema_version"], "1.0.0")
            self.assertEqual(result["worker"], "shape")
            self.assertEqual(result["operation"], "generate_shape_single")
            self.assertEqual(result["status"], "succeeded")
            self.assertEqual(artifact["kind"], "mesh")
            self.assertEqual(artifact["role"], "primary")
            self.assertTrue(glb_path.is_file())
            self.assertEqual(glb_path.read_bytes()[:4], b"glTF")
            self.assertTrue(result_path.is_file())
            self.assertEqual(json.loads(result_path.read_text())["status"], "succeeded")
            self.assertEqual(result["metrics"]["profile"], "preview")
            self.assertNotIn("mode", result)
            self.assertNotIn("output", result)

    def test_v1_request_can_select_mock_backend_without_cli_flag(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "input.png").write_bytes(b"mock")
            request_path = self._write_request(
                root,
                {
                    "schema_version": "1.0.0",
                    "job_id": "mock-backend",
                    "worker": "shape",
                    "operation": "generate_shape_single",
                    "input": {"image_path": "input.png"},
                    "options": {"backend": "mock"},
                },
            )
            result = run_job(request_path)
        self.assertEqual(result["status"], "succeeded")
        self.assertTrue(result["metrics"]["mock"])
        self.assertEqual(result["metrics"]["device"], "mock")

    def test_v1_mock_multiview_uses_canonical_operation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            views = {}
            for view in ("front", "left", "back", "right"):
                image_path = root / f"{view}.png"
                image_path.write_bytes(b"not decoded by mock")
                views[view] = image_path.name
            request_path = self._write_request(
                root,
                {
                    "schema_version": "1.0.0",
                    "job_id": "contract-mv",
                    "worker": "shape",
                    "operation": "generate_shape_multiview",
                    "input": {"views": views},
                },
            )
            result = run_job(request_path, mock=True)
            self.assertEqual(result["status"], "succeeded")
            self.assertEqual(result["operation"], "generate_shape_multiview")
            self.assertEqual(result["metrics"]["source_views"], ["back", "front", "left", "right"])
            self.assertEqual(result["artifacts"][0]["kind"], "mesh")

    def test_legacy_mode_and_profile_are_adapted_to_v1_result(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "input.png").write_bytes(b"not decoded by mock")
            request_path = self._write_request(
                root,
                {
                    "schema_version": "1.0",
                    "job_id": "legacy-single",
                    "mode": "single_image",
                    "input": {"image_path": "input.png"},
                    "profile": "quality",
                },
            )
            result = run_job(request_path, mock=True)
            self.assertEqual(result["schema_version"], CANONICAL_SCHEMA_VERSION)
            self.assertEqual(result["operation"], "generate_shape_single")
            self.assertEqual(result["status"], "succeeded")
            self.assertEqual(result["metrics"]["profile"], "quality")
            self.assertNotIn("mode", result)

    def test_failure_result_uses_errors_array(self) -> None:
        class FailingEngine:
            def generate(self, request: dict, output_path: Path, options: object) -> dict:
                raise RuntimeError("mock inference failure")

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "input.png").write_bytes(b"not decoded by mock")
            request_path = self._write_request(
                root,
                {
                    "schema_version": "1.0.0",
                    "job_id": "failed-single",
                    "worker": "shape",
                    "operation": "generate_shape_single",
                    "input": {"image_path": "input.png"},
                },
            )
            result = run_job(request_path, engine=FailingEngine())
            self.assertEqual(result["status"], "failed")
            self.assertEqual(result["artifacts"], [])
            self.assertEqual(result["errors"][0]["code"], "shape_inference_failed")
            self.assertIn("retryable", result["errors"][0])
            self.assertNotIn("error", result)

    def test_invalid_canonical_field_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "input.png").write_bytes(b"x")
            with self.assertRaises(JobContractError):
                normalize_request(
                    {
                        "schema_version": "1.0.0",
                        "job_id": "contract-single",
                        "worker": "shape",
                        "operation": "generate_shape_single",
                        "input": {"image_path": "input.png"},
                        "unknown_field": True,
                    },
                    root / "job_request.json",
                )

    def test_invalid_view_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image_path = root / "input.png"
            image_path.write_bytes(b"x")
            with self.assertRaises(JobContractError):
                normalize_request(
                    {
                        "mode": "multiview",
                        "input": {"views": {"top": image_path.name}},
                    },
                    root / "job_request.json",
                )

    def test_profile_overrides_are_explicit_and_validated(self) -> None:
        options = options_from_request(
            {
                "mode": "single_image",
                "profile": "balanced",
                "options": {"steps": 5, "octree_resolution": 128, "num_chunks": 512},
            }
        )
        self.assertEqual(options.steps, 5)
        self.assertEqual(options.octree_resolution, 128)
        self.assertEqual(options.num_chunks, 512)
        with self.assertRaises(ValueError):
            options_from_request({"mode": "single_image", "profile": "unknown"})


if __name__ == "__main__":
    unittest.main()
