from __future__ import annotations

import sys
import unittest
from pathlib import Path

from shape_worker.runtime import PROJECT_ROOT, ensure_shape_package_on_path, health_report


class MultiviewRuntimeTests(unittest.TestCase):
    def test_multiview_package_is_reported(self) -> None:
        report = health_report()
        self.assertTrue(report["multiview_package_present"])

    def test_multiview_runtime_wins_import_search_order(self) -> None:
        project_root = str(PROJECT_ROOT)
        sys.path.append(project_root)
        try:
            ensure_shape_package_on_path("multiview")
            self.assertEqual(sys.path[0], project_root)
            self.assertTrue((Path(project_root) / "hy3dgen" / "shapegen" / "__init__.py").is_file())
        finally:
            while project_root in sys.path:
                sys.path.remove(project_root)

    def test_multiview_attention_is_mps_query_chunked(self) -> None:
        source = (
            PROJECT_ROOT
            / "hy3dgen"
            / "shapegen"
            / "models"
            / "denoisers"
            / "hunyuan3ddit.py"
        ).read_text(encoding="utf-8")
        self.assertIn("HY3D_MV_MPS_ATTENTION_CHUNK_SIZE", source)
        self.assertIn("q.device.type == 'mps'", source)


if __name__ == "__main__":
    unittest.main()
