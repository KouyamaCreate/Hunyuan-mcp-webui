"""Reference-image cleanup immediately before Paint 2.1.

Shape removes the background for geometry inference, but Paint receives the
reference image independently.  Native Image Gen can occasionally return a
green studio background even when the prompt requests transparency.  This
module removes connected chroma-green border pixels and replaces their RGB
values with white so Paint cannot bake the key colour into the material.

The cleanup is intentionally optional and dependency-light: mock jobs never
call it, and real Paint jobs use Pillow already required by the Paint
environment.  If Pillow is unavailable, the caller keeps the original image
and records a warning rather than changing the worker contract.
"""

from __future__ import annotations

import os
from collections import deque
from pathlib import Path
from typing import Any


def _enabled() -> bool:
    value = os.environ.get("HY3D_TEXTURE_CLEAN_REFERENCE", "1").strip().lower()
    return value not in {"0", "false", "no", "off"}


def _green_key(pixel: tuple[int, int, int, int]) -> bool:
    red, green, blue, _alpha = pixel
    return green >= 70 and green > red * 1.12 and green > blue * 1.08


def _border_green_ratio(image: Any) -> float:
    width, height = image.size
    if width < 2 or height < 2:
        return 0.0
    pixels = image.load()
    border = [
        *(pixels[x, 0] for x in range(width)),
        *(pixels[x, height - 1] for x in range(width)),
        *(pixels[0, y] for y in range(1, height - 1)),
        *(pixels[width - 1, y] for y in range(1, height - 1)),
    ]
    return sum(_green_key(pixel) for pixel in border) / max(1, len(border))


def _remove_connected_green(image: Any) -> tuple[Any, int]:
    """Remove only green pixels connected to the image border."""

    from PIL import Image

    rgba = image.convert("RGBA")
    width, height = rgba.size
    pixels = rgba.load()
    queue: deque[tuple[int, int]] = deque()
    visited: set[tuple[int, int]] = set()
    for x in range(width):
        queue.extend(((x, 0), (x, height - 1)))
    for y in range(1, height - 1):
        queue.extend(((0, y), (width - 1, y)))

    while queue:
        point = queue.popleft()
        if point in visited:
            continue
        x, y = point
        if x < 0 or y < 0 or x >= width or y >= height or not _green_key(pixels[x, y]):
            continue
        visited.add(point)
        queue.extend(((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)))

    if not visited:
        return rgba, 0
    cleaned = rgba.copy()
    cleaned_pixels = cleaned.load()
    for x, y in visited:
        _red, _green, _blue, _alpha = cleaned_pixels[x, y]
        cleaned_pixels[x, y] = (255, 255, 255, 0)
    return cleaned, len(visited)


def prepare_reference(image_path: str | Path, output_dir: str | Path) -> tuple[Path, dict[str, Any]]:
    """Return a Paint-safe reference path and machine-readable cleanup metrics."""

    source = Path(image_path).expanduser().resolve()
    output = Path(output_dir).expanduser().resolve() / "reference_prepared.png"
    output.parent.mkdir(parents=True, exist_ok=True)
    metrics: dict[str, Any] = {
        "enabled": _enabled(),
        "source": str(source),
        "mode": "original",
        "green_screen_detected": False,
        "removed_pixels": 0,
        "output": str(source),
    }
    if not _enabled():
        return source, metrics

    try:
        from PIL import Image
    except ImportError as exc:
        metrics["warning"] = f"Pillow unavailable; original reference retained: {exc}"
        return source, metrics

    with Image.open(source) as opened:
        image = opened.convert("RGBA")
        alpha_extrema = image.getchannel("A").getextrema()
        border_ratio = _border_green_ratio(image)
        metrics["source_size"] = {"width": image.width, "height": image.height}
        metrics["source_has_transparency"] = alpha_extrema[0] < 255
        metrics["border_green_ratio"] = round(border_ratio, 4)
        if border_ratio < 0.08:
            # Do not rewrite normal white/transparent references.  This keeps
            # stage provenance simple and avoids a needless Paint input copy.
            return source, metrics
        cleaned, removed = _remove_connected_green(image)
        cleaned.save(output, format="PNG")
        metrics.update(
            {
                "mode": "connected_green_chroma_key",
                "green_screen_detected": True,
                "removed_pixels": removed,
                "output": str(output),
                "output_size": {"width": cleaned.width, "height": cleaned.height},
            }
        )
        return output, metrics

