from __future__ import annotations

import base64
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pipeline_contracts import validate_payload
from worker_registry import run_worker_job


class RolePipelineTests(unittest.TestCase):
    def _write_request(self, root: Path, name: str, payload: dict) -> Path:
        path = root / f"{name}.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def _fake_codex(self, root: Path) -> Path:
        encoded = base64.b64encode(b"\x89PNG\r\n\x1a\nmock-pipeline").decode("ascii")
        path = root / "mock-codex"
        path.write_text(
            "#!/usr/bin/env python3\n"
            "import json, sys\n"
            f"encoded = {encoded!r}\n"
            "for line in sys.stdin:\n"
            "    message = json.loads(line)\n"
            "    method = message.get('method')\n"
            "    request_id = message.get('id')\n"
            "    if method == 'initialize':\n"
            "        print(json.dumps({'id': request_id, 'result': {}}), flush=True)\n"
            "    elif method == 'thread/start':\n"
            "        print(json.dumps({'id': request_id, 'result': {'thread': {'id': 'pipeline-thread'}}}), flush=True)\n"
            "    elif method == 'turn/start':\n"
            "        print(json.dumps({'id': request_id, 'result': {'turn': {'id': 'pipeline-turn'}}}), flush=True)\n"
            "        print(json.dumps({'method': 'item/completed', 'params': {'item': {'type': 'imageGeneration', 'result': 'data:image/png;base64,' + encoded}}}), flush=True)\n"
            "        print(json.dumps({'method': 'turn/completed', 'params': {'turn': {'id': 'pipeline-turn', 'status': 'completed'}}}), flush=True)\n",
            encoding="utf-8",
        )
        path.chmod(0o755)
        return path

    def test_image_shape_texture_and_blender_contracts_run_from_role_layout(self) -> None:
        mcp_root = Path(__file__).parents[1].resolve()
        blender_root = mcp_root.parent / "Hunyuan3D-blender-processor"
        self.assertTrue(blender_root.is_dir())

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fake_codex = self._fake_codex(root)
            image_dir = root / "image"
            image_request = self._write_request(
                root,
                "image_request",
                {
                    "schema_version": "1.0.0",
                    "job_id": "pipeline-image",
                    "worker": "image",
                    "operation": "generate_reference_single",
                    "input": {"prompt": "a small game prop"},
                    "options": {"timeout_seconds": 5},
                    "output": {"directory": str(image_dir)},
                },
            )

            with patch.dict(
                os.environ,
                {
                    "HY3D_CODEX_BIN": str(fake_codex),
                    "HY3D_BLENDER_WORKER_ROOT": str(blender_root),
                },
            ):
                image = run_worker_job("image", image_request, mcp_root, 30)
                self.assertEqual(image["result"]["status"], "succeeded")
                reference_image = image_dir / "image.png"
                self.assertTrue(reference_image.is_file())

                shape_dir = root / "shape"
                shape_request = self._write_request(
                    root,
                    "shape_request",
                    {
                        "schema_version": "1.0.0",
                        "job_id": "pipeline-shape",
                        "worker": "shape",
                        "operation": "generate_shape_single",
                        "input": {"image_path": str(reference_image)},
                        "options": {"backend": "mock", "profile": "preview"},
                        "output": {"directory": str(shape_dir)},
                    },
                )
                shape = run_worker_job("shape", shape_request, mcp_root, 30)
                self.assertEqual(shape["result"]["status"], "succeeded")
                mesh_glb = shape_dir / "model.glb"
                self.assertTrue(mesh_glb.is_file())

                texture_dir = root / "texture"
                texture_request = self._write_request(
                    root,
                    "texture_request",
                    {
                        "schema_version": "1.0.0",
                        "job_id": "pipeline-texture",
                        "worker": "texture",
                        "operation": "generate_texture",
                        "input": {
                            "mesh_glb": str(mesh_glb),
                            "reference_image": str(reference_image),
                        },
                        "options": {
                            "backend": "mock",
                            "device": "cpu",
                            "render_device": "cpu",
                            "low_memory": True,
                            "remesh": False,
                            "allow_model_download": False,
                        },
                        "output": {
                            "directory": str(texture_dir),
                            "glb_name": "textured.glb",
                        },
                    },
                )
                texture = run_worker_job("texture", texture_request, mcp_root, 30)
                self.assertEqual(texture["result"]["status"], "succeeded")
                self.assertTrue((texture_dir / "textured.glb").is_file())

                blender_dir = root / "blender"
                blender_request = self._write_request(
                    root,
                    "blender_request",
                    {
                        "schema_version": "1.0.0",
                        "job_id": "pipeline-blender",
                        "worker": "blender",
                        "operation": "process_static_asset",
                        "input": {
                            "source_path": str(blender_root / "fixtures" / "static_asset.json"),
                            "unit": "meter",
                            "forward_axis": "-Z",
                            "up_axis": "+Y",
                            "target_unit": "meter",
                            "target_forward_axis": "-Z",
                            "target_up_axis": "+Y",
                            "lod_ratios": [1.0, 0.5, 0.25],
                            "collider_type": "box",
                        },
                        "output": {"output_dir": str(blender_dir)},
                        "metadata": {"asset_id": "pipeline-prop", "category": "prop"},
                    },
                )
                blender = run_worker_job("blender", blender_request, mcp_root, 30)
                self.assertEqual(blender["result"]["status"], "succeeded")
                manifest = json.loads((blender_dir / "asset_manifest.json").read_text())
                self.assertEqual(validate_payload("asset_manifest", manifest), [])


if __name__ == "__main__":
    unittest.main()
