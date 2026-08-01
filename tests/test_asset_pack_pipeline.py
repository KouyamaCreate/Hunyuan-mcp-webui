from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

from asset_pack_pipeline import AssetPackOrchestrator, _logical_job_id
from pipeline_contracts import validate_payload


class AssetPackPipelineTests(unittest.TestCase):
    def test_logical_job_id_allows_retry_attempt_recovery(self) -> None:
        self.assertEqual(
            _logical_job_id("pack.asset.texture.2"),
            _logical_job_id("pack.asset.texture.1"),
        )
        self.assertNotEqual(_logical_job_id("pack.a.texture.2"), _logical_job_id("pack.b.texture.2"))

    @staticmethod
    def _runner(worker: str, request_path: str | Path, _mcp_root: Path, _timeout: int) -> dict[str, Any]:
        request = json.loads(Path(request_path).read_text(encoding="utf-8"))
        output_value = request["output"].get("directory") or request["output"]["output_dir"]
        output = Path(output_value)
        output.mkdir(parents=True, exist_ok=True)
        operation = request["operation"]
        artifacts: list[dict[str, Any]] = []
        if worker == "image":
            names = ["front", "left", "back", "right"] if "multiview" in operation else ["image"]
            for name in names:
                path = output / f"{name}.png"
                path.write_bytes(b"PNG-" + name.encode())
                view = name if name != "image" else "single"
                artifacts.append({"id": f"reference_image_{name}", "kind": "image", "role": "reference_image", "path": f"{name}.png", "view": view})
            device = "codex_app_server"
        elif worker == "shape":
            path = output / "model.glb"
            path.write_bytes(b"glTF-mock-shape")
            artifacts.append({"id": "shape-glb", "kind": "mesh", "role": "primary", "path": "model.glb"})
            device = "mps"
        elif worker == "texture":
            path = output / "textured.glb"
            path.write_bytes(b"glTF-mock-textured")
            artifacts.append({"id": "textured-glb", "kind": "mesh", "role": "textured_glb", "path": "textured.glb"})
            device = "mps+cpu-bake"
        else:
            path = output / "processed_asset.glb"
            path.write_bytes(b"glTF-mock-processed")
            for name in ("collider.json", "qa_report.json", "asset_manifest.json"):
                (output / name).write_text("{}", encoding="utf-8")
            artifacts.extend([
                {"id": "processed_asset", "kind": "mesh", "role": "processed_glb", "path": "processed_asset.glb"},
                {"id": "collider", "kind": "collider", "role": "physics_collider", "path": "collider.json"},
                {"id": "qa_report", "kind": "qa_report", "role": "processing_qa", "path": "qa_report.json"},
                {"id": "asset_manifest", "kind": "manifest", "role": "asset_manifest", "path": "asset_manifest.json"},
            ])
            device = "blender_headless"
        result = {
            "schema_version": "1.0.0",
            "job_id": request["job_id"],
            "worker": worker,
            "operation": operation,
            "status": "succeeded",
            "artifacts": artifacts,
            "metrics": {"backend": request.get("options", {}).get("backend", worker), "device": device},
            "warnings": [],
            "errors": [],
        }
        return {"worker": worker, "exit_code": 0, "result": result}

    def test_texture_request_uses_mps_defaults_and_processing_override(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            world = {
                "schema_version": "1.0.0",
                "pack_id": "texture-options-test",
                "revision": 1,
                "title": "Texture options test",
                "world": {"premise": "x", "visual_style": "x", "palette": ["x"], "atmosphere": "x"},
                "assets": [{
                    "asset_id": "default-prop",
                    "category": "prop",
                    "prompt": "prop",
                    "reference_mode": "single",
                    "processing": {"rigging": "none", "collider": "box", "lod_ratios": [1.0, 0.5, 0.25]},
                }, {
                    "asset_id": "override-prop",
                    "category": "prop",
                    "prompt": "prop",
                    "reference_mode": "single",
                    "generation": {"texture_options": {"max_num_view": 7, "resolution": 512, "multiview_resolution": 384}},
                    "processing": {
                        "rigging": "none",
                        "collider": "box",
                        "lod_ratios": [1.0, 0.5, 0.25],
                        "texture_options": {"max_num_view": 8, "resolution": 768, "multiview_resolution": 320},
                    },
                }],
            }
            self.assertEqual(validate_payload("world_spec", world), [])
            texture_requests: dict[str, dict[str, Any]] = {}

            def runner(worker: str, request_path: str | Path, mcp_root: Path, timeout: int) -> dict[str, Any]:
                request = json.loads(Path(request_path).read_text(encoding="utf-8"))
                if worker == "texture":
                    texture_requests[request["metadata"]["asset_id"]] = request
                return self._runner(worker, request_path, mcp_root, timeout)

            result = AssetPackOrchestrator(root, runner=runner).generate(
                world,
                root / "workspace",
                execution_mode="real",
                entrypoint="mcp_stdio",
                timeout_seconds=30,
                call_id="texture-options-call",
            )
            self.assertEqual(result["status"], "ready_for_processing")
            self.assertEqual(
                texture_requests["default-prop"]["options"],
                {
                    "backend": "paint21",
                    "device": "auto",
                    "render_device": "cpu",
                    "low_memory": True,
                    "remesh": False,
                    "allow_model_download": True,
                    "max_num_view": 6,
                    "resolution": 512,
                    "multiview_resolution": 256,
                },
            )
            self.assertEqual(texture_requests["override-prop"]["options"]["max_num_view"], 8)
            self.assertEqual(texture_requests["override-prop"]["options"]["resolution"], 768)
            self.assertEqual(texture_requests["override-prop"]["options"]["multiview_resolution"], 320)

    def test_creature_pack_runs_static_handoff_and_preserves_enemy_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "concept.png").write_bytes(b"caller-concept")
            world = {
                "schema_version": "1.0.0",
                "pack_id": "echoes-creature-test",
                "revision": 1,
                "title": "Creature schema test",
                "world": {
                    "premise": "A forge under ash.",
                    "visual_style": "stylized cinematic game art",
                    "palette": ["charcoal", "ember"],
                    "atmosphere": "tense",
                },
                "assets": [{
                    "asset_id": "ash-sentinel",
                    "category": "creature",
                    "role": "enemy",
                    "tags": ["enemy", "sentinel"],
                    "metadata": {"faction": "ash"},
                    "prompt": "non-humanoid ash sentinel",
                    "reference_mode": "single",
                    "concept_image_path": "concept.png",
                    "generation": {"profile": "preview", "texture_backend": "mock"},
                    "processing": {"rigging": "none", "collider": "box", "lod_ratios": [1.0, 0.5, 0.25]},
                }],
            }
            self.assertEqual(validate_payload("world_spec", world), [])
            calls: list[str] = []

            def runner(worker: str, request_path: str | Path, mcp_root: Path, timeout: int) -> dict[str, Any]:
                calls.append(worker)
                if worker == "image":
                    request = json.loads(Path(request_path).read_text(encoding="utf-8"))
                    self.assertEqual(request["options"]["backend"], "mock")
                    pack_dir = Path(request_path).parents[3]
                    persisted = json.loads((pack_dir / "asset_pack.json").read_text(encoding="utf-8"))
                    self.assertEqual(persisted["assets"][0]["stages"][0]["status"], "running")
                return self._runner(worker, request_path, mcp_root, timeout)

            result = AssetPackOrchestrator(root, runner=runner).generate(
                world,
                root / "workspace",
                execution_mode="mock",
                entrypoint="mcp_stdio",
                timeout_seconds=30,
                call_id="creature-test-call",
                source_base=root,
            )
            self.assertEqual(result["status"], "ready_for_processing")
            asset = result["assets"][0]
            self.assertEqual(asset["category"], "creature")
            self.assertEqual(asset["role"], "enemy")
            self.assertEqual(asset["tags"], ["enemy", "sentinel"])
            self.assertEqual(asset["stages"][-1]["operation"], "process_static_asset")
            self.assertTrue(all(stage["status"] == "succeeded" for stage in asset["stages"]))
            self.assertTrue(all(stage["metrics"]["input_hashes"] for stage in asset["stages"]))
            self.assertTrue(all(stage["metrics"]["output_hashes"] for stage in asset["stages"]))
            self.assertTrue(all(stage["metrics"]["device"] for stage in asset["stages"]))
            self.assertTrue(all(stage["metrics"]["provenance"]["call_id"] == "creature-test-call" for stage in asset["stages"]))
            self.assertTrue(all(stage["metrics"]["provenance"]["entrypoint"] == "mcp_stdio" for stage in asset["stages"]))
            self.assertEqual(calls, ["image", "shape", "texture", "blender"])

            pack_dir = Path(result["pack_directory"])
            stored_spec = json.loads((pack_dir / "world_spec.json").read_text(encoding="utf-8"))
            self.assertEqual(stored_spec["assets"][0]["concept_image_path"], "concepts/ash-sentinel.png")
            self.assertFalse(Path(stored_spec["assets"][0]["concept_image_path"]).is_absolute())
            handoff = json.loads((pack_dir / "handoff_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(handoff["assets"][0]["category"], "creature")
            self.assertEqual(handoff["assets"][0]["role"], "enemy")
            self.assertEqual(handoff["assets"][0]["metadata"]["role"], "enemy")
            self.assertEqual(handoff["assets"][0]["metadata"]["tags"], ["enemy", "sentinel"])

            request_path = pack_dir / asset["stages"][-1]["request_path"]
            request = json.loads(request_path.read_text(encoding="utf-8"))
            self.assertIn("manifest_path", request["input"])
            self.assertNotIn("source_path", request["input"])
            upstream = json.loads(Path(request["input"]["manifest_path"]).read_text(encoding="utf-8"))
            self.assertEqual(upstream["category"], "creature")
            self.assertEqual(upstream["role"], "enemy")
            self.assertEqual(upstream["tags"], ["enemy", "sentinel"])
            self.assertEqual(upstream["source"]["producer"]["kind"], "mcp_tool_call")
            self.assertEqual(upstream["source"]["producer"]["call_id"], "creature-test-call")

            status = AssetPackOrchestrator(root).status("echoes-creature-test", root / "workspace")
            self.assertEqual(status["status"], "ready_for_processing")
            resumed = AssetPackOrchestrator(root).resume(
                "echoes-creature-test",
                root / "workspace",
                execution_mode="mock",
                entrypoint="mcp_stdio",
                timeout_seconds=30,
                call_id="creature-resume-call",
            )
            self.assertEqual(resumed["status"], "ready_for_processing")
            self.assertGreaterEqual(resumed["metrics"]["cache_hits"], 4)
            self.assertTrue(all(stage["metrics"]["cache_hit"] for stage in resumed["assets"][0]["stages"]))

            targeted = AssetPackOrchestrator(root, runner=runner).resume(
                "echoes-creature-test",
                root / "workspace",
                execution_mode="mock",
                entrypoint="mcp_stdio",
                timeout_seconds=30,
                call_id="creature-handoff-restart-call",
                asset_ids=["ash-sentinel"],
                restart_stage="handoff",
            )
            targeted_stages = targeted["assets"][0]["stages"]
            self.assertEqual([stage["attempts"] for stage in targeted_stages], [1, 1, 1, 2])
            self.assertEqual(calls, ["image", "shape", "texture", "blender", "blender"])
            self.assertEqual(targeted_stages[-1]["metrics"]["provenance"]["call_id"], "creature-handoff-restart-call")

    def test_targeted_restart_requires_explicit_known_asset_and_stage(self) -> None:
        state = {"assets": [{"asset_id": "hero", "status": "ready_for_processing", "stages": []}]}
        with self.assertRaisesRegex(ValueError, "asset_ids is required"):
            AssetPackOrchestrator._restart_selected_stages(state, [], "handoff")
        with self.assertRaisesRegex(ValueError, "unknown asset_ids"):
            AssetPackOrchestrator._restart_selected_stages(state, ["missing"], "handoff")
        with self.assertRaisesRegex(ValueError, "restart_stage"):
            AssetPackOrchestrator._restart_selected_stages(state, ["hero"], "publish")

    def test_real_execution_rejects_mock_texture_and_does_not_report_blender_success(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            world = {
                "schema_version": "1.0.0",
                "pack_id": "real-mock-texture-rejected",
                "revision": 1,
                "title": "Real policy test",
                "world": {"premise": "x", "visual_style": "x", "palette": ["x"], "atmosphere": "x"},
                "assets": [{
                    "asset_id": "ash-sentinel",
                    "category": "creature",
                    "role": "enemy",
                    "tags": ["enemy"],
                    "metadata": {"role": "enemy"},
                    "prompt": "non-humanoid enemy",
                    "reference_mode": "single",
                    "processing": {"rigging": "none", "collider": "box", "lod_ratios": [1.0, 0.5, 0.25]},
                }],
            }
            calls: list[str] = []

            def rejecting_runner(worker: str, request_path: str | Path, mcp_root: Path, timeout: int) -> dict[str, Any]:
                calls.append(worker)
                invocation = self._runner(worker, request_path, mcp_root, timeout)
                if worker == "texture":
                    invocation["result"]["metrics"]["backend"] = "mock"
                return invocation

            result = AssetPackOrchestrator(root, runner=rejecting_runner).generate(
                world,
                root / "workspace",
                execution_mode="real",
                entrypoint="mcp_stdio",
                timeout_seconds=30,
                call_id="real-policy-call",
            )
            self.assertEqual(result["status"], "failed")
            self.assertEqual(calls, ["image", "shape", "texture"])
            asset = result["assets"][0]
            self.assertEqual(asset["stages"][2]["status"], "failed")
            self.assertIn("MOCK_BACKEND_FORBIDDEN", asset["stages"][2]["error"]["message"])
            self.assertEqual(asset["stages"][3]["status"], "blocked")
            self.assertFalse(any(stage["status"] == "succeeded" for stage in asset["stages"][3:]))

    def test_nonzero_worker_exit_preserves_canonical_job_error(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            world = {
                "schema_version": "1.0.0",
                "pack_id": "worker-error-preserved",
                "revision": 1,
                "title": "Worker error propagation",
                "world": {"premise": "x", "visual_style": "x", "palette": ["x"], "atmosphere": "x"},
                "assets": [{
                    "asset_id": "hero",
                    "category": "character",
                    "prompt": "hero",
                    "reference_mode": "single",
                    "processing": {"rigging": "humanoid", "collider": "capsule", "lod_ratios": [1.0, 0.5, 0.25]},
                }],
            }

            def failing_blender(worker: str, request_path: str | Path, mcp_root: Path, timeout: int) -> dict[str, Any]:
                if worker != "blender":
                    return self._runner(worker, request_path, mcp_root, timeout)
                request = json.loads(Path(request_path).read_text(encoding="utf-8"))
                return {
                    "worker": worker,
                    "exit_code": 1,
                    "result": {
                        "schema_version": "1.0.0",
                        "job_id": request["job_id"],
                        "worker": "blender",
                        "operation": request["operation"],
                        "status": "failed",
                        "artifacts": [],
                        "metrics": {},
                        "warnings": [],
                        "errors": [{"code": "qa_failed", "message": "capsule QA failed", "retryable": False}],
                    },
                }

            result = AssetPackOrchestrator(root, runner=failing_blender).generate(
                world, root / "workspace", execution_mode="mock", entrypoint="mcp_stdio",
                timeout_seconds=30, call_id="worker-error-call",
            )
            stage = result["assets"][0]["stages"][-1]
            self.assertEqual(stage["status"], "failed")
            self.assertIn("capsule QA failed", stage["error"]["message"])
            self.assertIn("qa_failed", stage["error"]["message"])
            self.assertNotIn("exited with code 1", stage["error"]["message"])

    def test_creature_requires_no_rigging(self) -> None:
        payload = {
            "schema_version": "1.0.0",
            "pack_id": "invalid-creature",
            "revision": 1,
            "title": "Invalid creature",
            "world": {"premise": "x", "visual_style": "x", "palette": ["x"], "atmosphere": "x"},
            "assets": [{
                "asset_id": "enemy",
                "category": "creature",
                "prompt": "enemy",
                "reference_mode": "single",
                "processing": {"rigging": "humanoid", "collider": "box", "lod_ratios": [1.0, 0.5, 0.25]},
            }],
        }
        errors = validate_payload("world_spec", payload)
        self.assertTrue(any("none" in error for error in errors))


if __name__ == "__main__":
    unittest.main()
