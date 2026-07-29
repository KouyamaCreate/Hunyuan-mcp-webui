from __future__ import annotations

import unittest

from PIL import Image

from shape_worker.preprocess import prepare_shape_image


class PreprocessTests(unittest.TestCase):
    def test_existing_alpha_is_preserved_without_rembg(self) -> None:
        image = Image.new("RGBA", (2, 2), (10, 20, 30, 128))

        def must_not_run(_: Image.Image) -> Image.Image:
            raise AssertionError("rembg should not run for an already-transparent image")

        prepared, removed = prepare_shape_image(image, remover=must_not_run, enabled=True)
        self.assertFalse(removed)
        self.assertEqual(prepared.mode, "RGBA")
        self.assertEqual(prepared.getchannel("A").getextrema(), (128, 128))

    def test_opaque_image_uses_injected_remover(self) -> None:
        image = Image.new("RGB", (2, 2), (255, 255, 255))
        calls = []

        def fake_remover(value: Image.Image) -> Image.Image:
            calls.append(value.mode)
            return Image.new("RGBA", value.size, (1, 2, 3, 255))

        prepared, removed = prepare_shape_image(image, remover=fake_remover, enabled=True)
        self.assertTrue(removed)
        self.assertEqual(calls, ["RGB"])
        self.assertEqual(prepared.mode, "RGBA")


if __name__ == "__main__":
    unittest.main()
