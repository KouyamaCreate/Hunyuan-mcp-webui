"""HunyuanDiT text-to-image adapter with Apple Silicon defaults.

The implementation follows Tencent's lightweight Hunyuan3D text prompt helper,
with explicit MPS/CPU dtype handling and configurable inference dimensions for
the local browser workflow.

The adapter is an integration adaptation; the HunyuanDiT source/model license
and downloaded model terms remain applicable. See RIGHTS_AND_LICENSES.md.
"""

from __future__ import annotations

import os
import random
from typing import Any

import numpy as np
import torch


def seed_everything(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    os.environ["PL_GLOBAL_SEED"] = str(seed)


class HunyuanDiTPipeline:
    """Lazy HunyuanDiT wrapper used by the text-to-multiview web workflow."""

    def __init__(
        self,
        model_path: str = "Tencent-Hunyuan/HunyuanDiT-v1.1-Diffusers-Distilled",
        device: str = "auto",
        dtype: str = "float16",
    ) -> None:
        self.device = self._resolve_device(device)
        self.dtype_name = dtype if self.device != "cpu" else "float32"
        dtype_value = torch.float16 if self.dtype_name == "float16" else torch.float32

        from diffusers import AutoPipelineForText2Image

        load_kwargs: dict[str, Any] = {"torch_dtype": dtype_value}
        self._pag_enabled = False
        try:
            load_kwargs.update(enable_pag=True, pag_applied_layers=["blocks.(16|17|18|19)"])
            self.pipe = AutoPipelineForText2Image.from_pretrained(model_path, **load_kwargs)
            self._pag_enabled = True
        except (TypeError, ValueError):
            load_kwargs.pop("enable_pag", None)
            load_kwargs.pop("pag_applied_layers", None)
            self.pipe = AutoPipelineForText2Image.from_pretrained(model_path, **load_kwargs)
        self.pipe = self.pipe.to(self.device)

        self.pos_txt = ", white background, 3D asset render, best quality"
        self.neg_txt = (
            "text, close-up, cropped, out of frame, worst quality, low quality, JPEG artifacts, "
            "duplicate, deformed, blurry, bad anatomy, bad proportions, extra limbs"
        )

    @staticmethod
    def _resolve_device(device: str) -> str:
        if device not in {"auto", "mps", "cpu"}:
            raise ValueError("device must be one of: auto, mps, cpu")
        if device == "cpu":
            return "cpu"
        mps_available = torch.backends.mps.is_available() and torch.backends.mps.is_built()
        if device == "mps" and not mps_available:
            raise RuntimeError("MPS is not available in this Python environment")
        return "mps" if mps_available else "cpu"

    def _generator(self, seed: int) -> torch.Generator:
        try:
            generator = torch.Generator(device=self.device)
        except (RuntimeError, TypeError):
            generator = torch.Generator()
        return generator.manual_seed(int(seed))

    @torch.no_grad()
    def __call__(
        self,
        prompt: str,
        seed: int = 0,
        num_inference_steps: int = 25,
        width: int = 768,
        height: int = 768,
    ):
        if not prompt or not prompt.strip():
            raise ValueError("prompt must not be empty")
        seed_everything(int(seed))
        kwargs: dict[str, Any] = {
            "prompt": prompt[:240] + self.pos_txt,
            "negative_prompt": self.neg_txt,
            "num_inference_steps": int(num_inference_steps),
            "width": int(width),
            "height": int(height),
            "generator": self._generator(seed),
            "return_dict": False,
        }
        if self._pag_enabled:
            kwargs["pag_scale"] = 1.3
        try:
            return self.pipe(**kwargs)[0][0]
        except TypeError:
            kwargs.pop("pag_scale", None)
            return self.pipe(**kwargs)[0][0]
