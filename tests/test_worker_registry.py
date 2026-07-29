from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from subprocess import CompletedProcess

from worker_registry import _parse_json_output, check_worker_health, registry_info, run_worker_job


class WorkerRegistryTests(unittest.TestCase):
    def test_registry_uses_sibling_defaults_when_component_is_absent(self) -> None:
        info = registry_info(Path("/tmp/projects/Hunyuan-mcp-webui"))
        self.assertEqual(
            info["workers"]["shape"]["root"],
            str(Path("/tmp/projects/Hunyuan3D-shape-worker").resolve()),
        )
        self.assertEqual(info["workers"]["shape"]["layout"], "external")

    def test_registry_prefers_integrated_component(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "Hunyuan-mcp-webui"
            (root / "components" / "shape_worker").mkdir(parents=True)
            info = registry_info(root)
        self.assertEqual(
            info["workers"]["shape"]["root"],
            str((root / "components" / "shape_worker").resolve()),
        )
        self.assertEqual(info["workers"]["shape"]["layout"], "integrated")

    def test_environment_override_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {"HY3D_IMAGE_WORKER_ROOT": directory}):
                info = registry_info(Path("/tmp/projects/Hunyuan-mcp-webui"))
            self.assertEqual(info["workers"]["image"]["root"], str(Path(directory).resolve()))
            self.assertTrue(info["workers"]["image"]["exists"])

    def test_missing_worker_is_unavailable(self) -> None:
        with patch.dict(os.environ, {"HY3D_SHAPE_WORKER_ROOT": "/tmp/does-not-exist-hy3d"}):
            result = check_worker_health("shape", Path("/tmp/projects/Hunyuan-mcp-webui"))
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["reason"], "project_not_found")

    def test_json_output_accepts_pretty_or_last_line(self) -> None:
        self.assertEqual(_parse_json_output(json.dumps({"status": "ok"})), {"status": "ok"})
        self.assertEqual(_parse_json_output("log\n{\"status\":\"ok\"}\n"), {"status": "ok"})


    @patch("worker_registry.subprocess.run")
    def test_run_worker_job_validates_request_and_result(self, mocked_run) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            request_path = root / "request.json"
            request_path.write_text(json.dumps({
                "schema_version": "1.0.0",
                "job_id": "shape-001",
                "worker": "shape",
                "operation": "generate_shape_single",
                "input": {"image_path": "input.png"},
            }))
            result = {
                "schema_version": "1.0.0",
                "job_id": "shape-001",
                "worker": "shape",
                "operation": "generate_shape_single",
                "status": "succeeded",
                "artifacts": [],
                "warnings": [],
                "errors": [],
            }
            mocked_run.return_value = CompletedProcess([], 0, stdout=json.dumps(result), stderr="")
            with patch.dict(os.environ, {"HY3D_SHAPE_WORKER_ROOT": directory}):
                invocation = run_worker_job("shape", request_path, Path("/tmp/mcp"), 30)
        self.assertEqual(invocation["result"]["status"], "succeeded")
        self.assertEqual(invocation["exit_code"], 0)


if __name__ == "__main__":
    unittest.main()
