from __future__ import annotations

import unittest
from pathlib import Path


class PaintMacCompatibilityTests(unittest.TestCase):
    def test_inference_attention_does_not_force_cuda_zero(self) -> None:
        source = (
            Path(__file__).parents[1]
            / "hy3dpaint"
            / "hunyuanpaintpbr"
            / "unet"
            / "attn_processor.py"
        ).read_text(encoding="utf-8")
        self.assertNotIn(
            'rearrange(pbr_hs, "b n_pbrs n l c -> (b n_pbrs n) l c").to("cuda:0")',
            source,
        )
        self.assertIn(".to(hidden_states.device)", source)

    def test_mps_attention_is_query_chunked(self) -> None:
        source = (
            Path(__file__).parents[1]
            / "hy3dpaint"
            / "hunyuanpaintpbr"
            / "unet"
            / "attn_processor.py"
        ).read_text(encoding="utf-8")
        self.assertIn("HY3D_MPS_ATTENTION_CHUNK_SIZE", source)
        self.assertIn("query[..., start:end, :]", source)

    def test_multiview_loader_accepts_local_model_overlay(self) -> None:
        source = (
            Path(__file__).parents[1] / "hy3dpaint" / "utils" / "multiview_utils.py"
        ).read_text(encoding="utf-8")
        self.assertIn("os.path.isdir(configured_model)", source)


if __name__ == "__main__":
    unittest.main()
