"""Screenshot helpers, region stability and send/stop button classification.

The classifier is deliberately simple and testable: a square glyph inside the
round send button means "generation in progress", any other glyph means the
button is back to "send".
"""
from __future__ import annotations
import hashlib
import os
import time
from typing import Optional, Tuple

from PIL import Image, ImageChops, ImageGrab

from .winput import Rect


def grab(rect: Rect) -> Image.Image:
    """Capture a screen region in physical pixels."""
    img = ImageGrab.grab(bbox=rect.as_tuple(), all_screens=True)
    return img.convert("RGB")


def grab_window(rect: Rect) -> Image.Image:
    return grab(rect)


def region_hash(img: Image.Image, size: int = 24) -> str:
    """Coarse perceptual hash of a region, robust against tiny noise."""
    small = img.convert("L").resize((size, size), Image.BOX)
    quantized = bytes((value // 16) * 16 for value in small.tobytes())
    return hashlib.sha256(quantized).hexdigest()


def diff_ratio(a: Image.Image, b: Image.Image, tolerance: int = 24) -> float:
    """Fraction of pixels that differ by more than `tolerance`."""
    if a.size != b.size:
        b = b.resize(a.size)
    diff = ImageChops.difference(a.convert("L"), b.convert("L"))
    hist = diff.histogram()
    changed = sum(hist[tolerance:])
    total = sum(hist) or 1
    return changed / total


def stable(images: list[Image.Image], tolerance: int = 24) -> bool:
    """True when every consecutive pair of images is the same picture."""
    if len(images) < 2:
        return False
    for prev, cur in zip(images, images[1:]):
        if diff_ratio(prev, cur, tolerance) > 0.002:
            return False
    return True


def classify_button(img: Image.Image) -> str:
    """Return 'stop' (generating) or 'send' (ready) or 'unknown'."""
    img = img.convert("RGB")
    w, h = img.size
    if w < 8 or h < 8:
        return "unknown"
    px = img.load()
    points = []
    for y in range(h):
        for x in range(w):
            r, g, b = px[x, y]
            if r > 195 and g > 195 and b > 195:
                points.append((x, y))
    if len(points) < 12:
        return "unknown"
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    bw = max(xs) - min(xs) + 1
    bh = max(ys) - min(ys) + 1
    area = bw * bh
    fill = len(points) / area if area else 0.0
    aspect = bw / bh if bh else 0.0
    # A square glyph fills its bounding box; a triangle/arrow does not.
    if fill >= 0.62 and 0.60 <= aspect <= 1.65:
        return "stop"
    return "send"


def save_debug(img: Image.Image, tag: str, folder: str) -> Optional[str]:
    try:
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f"{tag}_{int(time.time())}.png")
        img.save(path)
        return path
    except Exception:
        return None
