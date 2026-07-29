"""Image preprocessing extracted from the existing macOS Shape path."""

from __future__ import annotations

import os
import sys
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any, Callable


def background_removal_enabled() -> bool:
    value = os.environ.get("HY3D_REMOVE_BACKGROUND", "1").strip().lower()
    return value not in {"0", "false", "no", "off"}


class BackgroundRemover:
    """Lazy rembg/U2Net adapter.

    Imports are intentionally delayed until an opaque image needs processing so
    health checks and mock contract tests do not download model weights.
    """

    def __init__(
        self,
        session_factory: Callable[..., Any] | None = None,
        remove_function: Callable[..., Any] | None = None,
    ) -> None:
        if session_factory is None or remove_function is None:
            # The macOS pymatting/numba combination can fail while restoring a
            # cache. Set this before importing rembg, matching the source fix.
            os.environ.setdefault("NUMBA_DISABLE_JIT", "1")
            from rembg import new_session, remove

            session_factory = session_factory or new_session
            remove_function = remove_function or remove
        self._session_factory = session_factory
        self._remove_function = remove_function
        self._session: Any = None

    def __call__(self, image: Any) -> Any:
        if self._session is None:
            session_name = os.environ.get("HY3D_REMBG_MODEL", "u2net")
            with redirect_stdout(sys.stderr):
                self._session = self._session_factory(session_name)
        with redirect_stdout(sys.stderr):
            return self._remove_function(image, session=self._session, bgcolor=[255, 255, 255, 0])


def _opaque(image: Any) -> bool:
    alpha = image.getchannel("A")
    return alpha.getextrema() == (255, 255)


def prepare_shape_image(
    image: Any,
    remover: BackgroundRemover | Callable[[Any], Any] | None = None,
    enabled: bool | None = None,
) -> tuple[Any, bool]:
    """Return an RGBA image and whether rembg was applied.

    Existing transparency is preserved. Background removal is only applied to
    fully opaque images, which avoids replacing a caller-provided alpha mask.
    """

    from PIL import Image

    if isinstance(image, (str, Path)):
        image = Image.open(image)
    if not isinstance(image, Image.Image):
        raise TypeError("shape input must be a PIL image or a readable image path")

    image = image.convert("RGBA")
    if enabled is None:
        enabled = background_removal_enabled()
    if not enabled or not _opaque(image):
        return image, False

    remover = remover or BackgroundRemover()
    prepared = remover(image.convert("RGB"))
    return prepared.convert("RGBA"), True


def save_prepared_image(image: Any, output_path: str | Path) -> None:
    output = Path(output_path).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    image.save(output, format="PNG")
