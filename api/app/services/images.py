"""Clean a receipt photo before it is stored or sent anywhere.

Phones put a lot in a photo: GPS coordinates, the camera model, the time.
None of that is needed to read a receipt, and GPS reveals where you shop
and live. So every upload is opened, turned upright, shrunk to at most
2,000 px, and re-saved as a plain JPEG with **no metadata** (D-70). That
also bounds what we store and what the AI is billed for.
"""

import io

from PIL import Image, ImageOps, UnidentifiedImageError

from app.errors import ApiError

MAX_SIDE = 2000
MAX_PIXELS = 40_000_000  # refuse "decompression bombs" before decoding
ACCEPTED = {"JPEG", "PNG", "WEBP"}


def clean_receipt_image(data: bytes) -> bytes:
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    try:
        with Image.open(io.BytesIO(data)) as img:
            if img.format not in ACCEPTED:
                raise ApiError(415, "image_type_unsupported", "Use a JPEG, PNG or WebP photo")
            img.load()
            # Apply the EXIF rotation first, then throw EXIF away.
            upright = ImageOps.exif_transpose(img) or img
            rgb = upright.convert("RGB")
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError):
        raise ApiError(415, "image_type_unsupported", "This file isn't a readable photo") from None
    rgb.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    rgb.save(out, format="JPEG", quality=85, optimize=True)  # no exif= → no metadata
    return out.getvalue()
