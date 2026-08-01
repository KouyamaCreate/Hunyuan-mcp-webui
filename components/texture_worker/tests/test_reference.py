from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PIL import Image

from texture_worker.reference import prepare_reference


class ReferenceCleanupTests(unittest.TestCase):
    def test_connected_green_border_is_removed_and_recorded(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image = Image.new("RGBA", (24, 24), (40, 220, 60, 255))
            image.paste(Image.new("RGBA", (8, 8), (200, 80, 40, 255)), (8, 8))
            source = root / "reference.png"
            image.save(source)

            output, metrics = prepare_reference(source, root / "output")

            self.assertEqual(metrics["mode"], "connected_green_chroma_key")
            self.assertGreater(metrics["removed_pixels"], 0)
            self.assertTrue(output.is_file())
            with Image.open(output) as cleaned:
                self.assertEqual(cleaned.getpixel((0, 0))[3], 0)
                self.assertEqual(cleaned.getpixel((12, 12))[:3], (200, 80, 40))

    def test_normal_reference_is_not_rewritten(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "reference.png"
            Image.new("RGBA", (8, 8), (255, 255, 255, 255)).save(source)

            output, metrics = prepare_reference(source, root / "output")

            self.assertEqual(output, source.resolve())
            self.assertEqual(metrics["mode"], "original")
            self.assertFalse(metrics["green_screen_detected"])

