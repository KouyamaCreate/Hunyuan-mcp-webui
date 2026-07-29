from __future__ import annotations

import unittest

from pipeline_contracts import SCHEMA_FILES, contract_info, load_schema, validate_payload


class PipelineContractTests(unittest.TestCase):
    def test_all_schemas_load_and_identify_draft_2020_12(self) -> None:
        for name in SCHEMA_FILES:
            with self.subTest(name=name):
                schema = load_schema(name)
                self.assertEqual(schema["$schema"], "https://json-schema.org/draft/2020-12/schema")

    def test_contract_info_uses_absolute_existing_paths(self) -> None:
        info = contract_info()
        self.assertEqual(info["schema_version"], "1.0.0")
        for path in info["schemas"].values():
            self.assertTrue(__import__("pathlib").Path(path).is_file())

    def test_valid_job_request(self) -> None:
        errors = validate_payload(
            "job_request",
            {
                "schema_version": "1.0.0",
                "job_id": "shape-001",
                "worker": "shape",
                "operation": "generate_shape_single",
                "input": {"image_path": "input/front.png"},
            },
        )
        self.assertEqual(errors, [])

    def test_manifest_rejects_absolute_artifact_path(self) -> None:
        errors = validate_payload(
            "asset_manifest",
            {
                "schema_version": "1.0.0",
                "asset_id": "camera",
                "revision": 1,
                "category": "prop",
                "stage": "shape_generated",
                "coordinate_system": {"unit": "meter", "forward": "+Z", "up": "+Y"},
                "artifacts": [
                    {
                        "id": "shape-glb",
                        "kind": "mesh",
                        "role": "primary",
                        "path": "/tmp/model.glb",
                    }
                ],
            },
        )
        self.assertTrue(any("path" in error for error in errors))


if __name__ == "__main__":
    unittest.main()
