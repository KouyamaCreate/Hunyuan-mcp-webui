from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from texture_worker import SCHEMA_VERSION
from texture_worker.contract import ContractError, load_request, validate_request
from texture_worker.glb import make_minimal_triangle_glb, pbr_summary, read_glb
from texture_worker.health import health_report
from texture_worker.worker import run_job


class TextureWorkerTests(unittest.TestCase):
    def test_mps_cpu_fallback_is_enabled_before_torch_import(self):
        self.assertEqual(os.environ.get("PYTORCH_ENABLE_MPS_FALLBACK"), "1")
        self.assertIn("modules-hunyuan3d-macos-v5", os.environ.get("HF_MODULES_CACHE", ""))

    def _request(self, root: Path) -> dict:
        mesh = root / "shape.glb"
        image = root / "reference.png"
        mesh.write_bytes(make_minimal_triangle_glb())
        # Valid PNG signature and deterministic payload are sufficient for the
        # mock backend; Paint21 delegates full decoding to PIL.
        image.write_bytes(b"\x89PNG\r\n\x1a\nmock-reference")
        return {
            "schema_version": SCHEMA_VERSION,
            "job_id": "test-job",
                "worker": "texture",
                "operation": "generate_texture",
            "input": {"mesh_glb": str(mesh), "reference_image": str(image)},
            "output": {"directory": str(root / "job"), "glb_name": "textured_mesh.glb"},
            "options": {
                "backend": "mock",
                "device": "cpu",
                "render_device": "cpu",
                "low_memory": True,
                "max_num_view": 6,
                "resolution": 512,
                "remesh": False,
                "allow_model_download": False,
                "mock_texture_resolution": 4,
            },
        }

    def test_mock_job_writes_pbr_glb_and_contract_result(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            result = run_job(self._request(root))
            self.assertEqual(result["status"], "succeeded", result)
            self.assertTrue(result["metrics"]["geometry_preserved"])
            self.assertTrue(result["metrics"]["pbr"]["is_pbr"])
            self.assertEqual({item["role"] for item in result["artifacts"] if item["kind"] == "texture"}, {"albedo", "metallic_roughness", "normal"})
            output = root / "job" / "textured_mesh.glb"
            self.assertTrue(output.is_file())
            self.assertEqual(pbr_summary(output)["is_pbr"], True)
            saved = json.loads((root / "job" / "job_result.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["schema_version"], SCHEMA_VERSION)
            self.assertEqual(saved["job_id"], "test-job")
            self.assertEqual(read_glb(output).json["asset"]["version"], "2.0")

    def test_request_defaults_are_normalized(self):
        request = validate_request(
            {
                "schema_version": SCHEMA_VERSION,
                "job_id": "defaults",
                "worker": "texture",
                "operation": "generate_texture",
                "input": {"mesh_glb": "mesh.glb", "reference_image": "image.png"},
                "output": {"directory": "jobs/defaults"},
            }
        )

    def test_multiview_resolution_accepts_mac_presets(self):
        with tempfile.TemporaryDirectory() as directory:
            request = self._request(Path(directory))
            request["options"]["multiview_resolution"] = 256
            self.assertEqual(validate_request(request)["options"]["multiview_resolution"], 256)
            request["options"]["multiview_resolution"] = 200
            with self.assertRaises(ContractError):
                validate_request(request)
        self.assertEqual(request["options"]["backend"], "mock")
        self.assertTrue(request["options"]["low_memory"])
        self.assertEqual(request["output"]["glb_name"], "textured_mesh.glb")

    def test_invalid_job_id_is_rejected(self):
        with self.assertRaises(ContractError):
            validate_request(
                {
                    "schema_version": SCHEMA_VERSION,
                    "job_id": "../unsafe",
                "worker": "texture",
                "operation": "generate_texture",
                    "input": {"mesh_glb": "mesh.glb", "reference_image": "image.png"},
                    "output": {"directory": "jobs"},
                }
            )

    def test_health_does_not_load_model(self):
        report = health_report("mock")
        self.assertEqual(report["status"], "ok")
        self.assertTrue(report["backends"]["mock"]["available"])
        self.assertFalse(report["backends"]["mock"]["loads_model"])

    def test_request_file_resolves_runtime_paths_relative_to_itself(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "mesh.glb").write_bytes(make_minimal_triangle_glb())
            (root / "image.png").write_bytes(b"\x89PNG\r\n\x1a\nmock")
            request_path = root / "request.json"
            request_path.write_text(
                json.dumps(
                    {
                        "schema_version": SCHEMA_VERSION,
                        "job_id": "relative-paths",
                        "worker": "texture",
                        "operation": "generate_texture",
                        "input": {
                            "mesh_glb": "mesh.glb",
                            "reference_image": "image.png",
                        },
                        "output": {"directory": "output"},
                    }
                ),
                encoding="utf-8",
            )
            request = load_request(request_path)
        self.assertEqual(request["input"]["mesh_glb"], str((root / "mesh.glb").resolve()))
        self.assertEqual(request["input"]["reference_image"], str((root / "image.png").resolve()))
        self.assertEqual(request["output"]["directory"], str((root / "output").resolve()))


if __name__ == "__main__":
    unittest.main()
