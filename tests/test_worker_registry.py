from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from subprocess import CompletedProcess

from worker_registry import _environment, _parse_json_output, check_worker_health, registry_info, run_worker_job


class WorkerRegistryTests(unittest.TestCase):
    def test_texture_environment_uses_bundled_realesrgan_checkpoint(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            mcp_root = Path(directory) / "mcp"
            paint_source = mcp_root / "hy3dpaint"
            checkpoint = paint_source / "ckpt" / "RealESRGAN_x4plus.pth"
            checkpoint.parent.mkdir(parents=True)
            checkpoint.write_bytes(b"checkpoint-fixture")
            with patch.dict(os.environ, {"HY3DPAINT_SOURCE": str(paint_source), "HY3D_TEXTURE_BACKEND": "paint21"}, clear=True):
                environment = _environment(
                    mcp_root / "components" / "texture_worker",
                    "texture",
                    mcp_root,
                    {"options": {"backend": "paint21"}},
                )
        self.assertEqual(environment["HY3D_TEXTURE_REALESRGAN_CKPT"], str(checkpoint.resolve()))

    def test_texture_environment_reports_missing_realesrgan_checkpoint(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            mcp_root = Path(directory) / "mcp"
            paint_source = mcp_root / "hy3dpaint"
            paint_source.mkdir(parents=True)
            with patch.dict(os.environ, {"HY3DPAINT_SOURCE": str(paint_source), "HY3D_TEXTURE_BACKEND": "paint21"}, clear=True):
                with self.assertRaisesRegex(FileNotFoundError, "RealESRGAN_x4plus.pth"):
                    _environment(
                        mcp_root / "components" / "texture_worker",
                        "texture",
                        mcp_root,
                        {"options": {"backend": "paint21"}},
                    )

    def test_mock_texture_does_not_require_realesrgan_checkpoint(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            mcp_root = Path(directory) / "mcp"
            paint_source = mcp_root / "hy3dpaint"
            paint_source.mkdir(parents=True)
            with patch.dict(os.environ, {"HY3DPAINT_SOURCE": str(paint_source), "HY3D_TEXTURE_BACKEND": "mock"}, clear=True):
                environment = _environment(
                    mcp_root / "components" / "texture_worker",
                    "texture",
                    mcp_root,
                    {"options": {"backend": "mock"}},
                )
        self.assertTrue(environment["HY3D_TEXTURE_REALESRGAN_CKPT"].endswith("hy3dpaint/ckpt/RealESRGAN_x4plus.pth"))

    @patch("worker_registry.subprocess.run")
    def test_failed_worker_surfaces_stderr_when_stdout_is_empty(self, mocked_run) -> None:
        mocked_run.return_value = CompletedProcess([], 2, stdout="", stderr="processor error: invalid LOD contract")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            worker_root = root / "components" / "shape_worker"
            worker_root.mkdir(parents=True)
            request_path = root / "request.json"
            request_path.write_text(json.dumps({
                "schema_version": "1.0.0",
                "job_id": "stderr-test",
                "worker": "shape",
                "operation": "generate_shape_single",
                "input": {"image_path": "input.png"},
            }))
            with self.assertRaisesRegex(RuntimeError, "invalid LOD contract"):
                run_worker_job("shape", request_path, root, timeout_seconds=10)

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

    @patch("worker_registry.subprocess.run")
    def test_formal_blender_job_uses_headless_binary(self, mocked_run) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            blender_root = root / "Hunyuan3D-blender-processor"
            script = blender_root / "scripts" / "process_asset.py"
            script.parent.mkdir(parents=True)
            script.write_text("# blender entrypoint")
            binary = root / "Blender"
            binary.write_text("binary fixture")
            request_path = root / "request.json"
            request_path.write_text(json.dumps({
                "schema_version": "1.0.0",
                "job_id": "blender-headless-test",
                "worker": "blender",
                "operation": "process_static_asset",
                "input": {"manifest_path": "asset_manifest.json"},
            }))
            result = {
                "schema_version": "1.0.0",
                "job_id": "blender-headless-test",
                "worker": "blender",
                "operation": "process_static_asset",
                "status": "succeeded",
                "artifacts": [],
                "warnings": [],
                "errors": [],
            }
            mocked_run.return_value = CompletedProcess([], 0, stdout=json.dumps(result), stderr="")
            with patch.dict(os.environ, {
                "HY3D_BLENDER_WORKER_ROOT": str(blender_root),
                "HY3D_BLENDER_BINARY": str(binary),
            }):
                run_worker_job("blender", request_path, root, timeout_seconds=30)
            command = mocked_run.call_args.args[0]
            self.assertEqual(command[:4], [str(binary.resolve()), "--background", "--python", str(script.resolve())])
            self.assertEqual(command[-3:], ["run", "--request", str(request_path.resolve())])


if __name__ == "__main__":
    unittest.main()
