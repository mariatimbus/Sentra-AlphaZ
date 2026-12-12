"""Bounded loading of one authorized still image, and the YOLOX letterbox.

Only the bytes or the single local file the caller passes are read: no camera,
no URL, no directory. UNC paths are refused; a mapped network drive cannot be
told apart from a local one. Pillow is imported only when an image is decoded.
"""
import io
import os
from pathlib import Path

import numpy as np

INPUT_SIZE = 416
PAD_VALUE = 114
MAX_ENCODED_BYTES = 20 * 1024 * 1024
MAX_PIXELS = 20_000_000  # decoded width x height
FORMATS = ("JPEG", "PNG")


class InvalidImage(Exception):
    """The input was refused; `code` is fixed text with no path or content."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def read_encoded(source) -> bytes:
    if isinstance(source, (bytes, bytearray)):
        data = bytes(source[:MAX_ENCODED_BYTES + 1])
    elif isinstance(source, (str, os.PathLike)):
        text = os.fspath(source)
        if not isinstance(text, str):
            raise InvalidImage("unsupported_source")
        if text.replace("/", "\\").startswith("\\\\"):
            raise InvalidImage("network_path")
        try:
            path = Path(text)
            is_file = path.is_file()
            if is_file:
                with path.open("rb") as handle:
                    data = handle.read(MAX_ENCODED_BYTES + 1)
        except (OSError, ValueError):
            raise InvalidImage("unreadable_file") from None
        if not is_file:
            raise InvalidImage("not_a_file")
    else:
        raise InvalidImage("unsupported_source")
    if not data:
        raise InvalidImage("empty_input")
    if len(data) > MAX_ENCODED_BYTES:
        raise InvalidImage("encoded_too_large")
    return data


def load_image(source) -> np.ndarray:
    """RGB uint8 array (height, width, 3), with the EXIF orientation applied."""
    data = read_encoded(source)
    from PIL import Image, ImageOps

    try:
        with Image.open(io.BytesIO(data), formats=FORMATS) as image:
            # The size comes from the header; nothing is decoded before this check.
            if image.width * image.height > MAX_PIXELS:
                raise InvalidImage("too_many_pixels")
            if image.format == "PNG" and getattr(image, "is_animated", False):
                raise InvalidImage("animated_image")
            image.load()
            return _to_rgb(ImageOps.exif_transpose(image))
    except InvalidImage:
        raise
    except Image.DecompressionBombError:
        raise InvalidImage("too_many_pixels") from None
    except Exception:  # Pillow raises many types for corrupt or unknown data
        raise InvalidImage("decode_failed") from None


def _to_rgb(image) -> np.ndarray:
    from PIL import Image

    if image.mode in ("RGBA", "LA", "P", "PA") or (
            image.mode in ("RGB", "L") and "transparency" in image.info):
        # Transparent areas become the padding grey. The upstream demo (OpenCV)
        # drops alpha instead, which exposes whatever colour is stored under it.
        layer = image.convert("RGBA")
        background = Image.new("RGBA", layer.size, (PAD_VALUE,) * 3 + (255,))
        image = Image.alpha_composite(background, layer)
    elif image.mode not in ("RGB", "L"):
        raise InvalidImage("unsupported_mode")
    return np.asarray(image.convert("RGB"), dtype=np.uint8)


def letterbox(rgb: np.ndarray) -> tuple[np.ndarray, float]:
    """Model input (1, 3, 416, 416) float32 BGR in 0..255, and the resize ratio.

    Follows the upstream demo: keep the aspect ratio, put the image top-left on
    a grey 114 canvas, no normalisation. Pillow's bilinear resize also filters
    when shrinking, which OpenCV's INTER_LINEAR does not, so values differ
    slightly from the upstream preprocessing.
    """
    from PIL import Image

    height, width = rgb.shape[:2]
    ratio = min(INPUT_SIZE / height, INPUT_SIZE / width)
    new_width, new_height = int(width * ratio), int(height * ratio)
    if new_width < 1 or new_height < 1:
        raise InvalidImage("aspect_too_extreme")
    resized = Image.fromarray(rgb).resize(
        (new_width, new_height), Image.Resampling.BILINEAR)
    canvas = np.full((INPUT_SIZE, INPUT_SIZE, 3), PAD_VALUE, dtype=np.uint8)
    canvas[:new_height, :new_width] = np.asarray(resized)[:, :, ::-1]  # BGR
    return canvas.transpose(2, 0, 1)[None].astype(np.float32), ratio
