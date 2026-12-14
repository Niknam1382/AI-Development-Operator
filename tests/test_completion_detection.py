"""Completion detection: button glyphs and transcript stability."""
from PIL import Image, ImageDraw

from devoperator import vision


def _button(kind: str) -> Image.Image:
    img = Image.new("RGB", (46, 46), (30, 90, 60))
    draw = ImageDraw.Draw(img)
    if kind == "square":
        draw.rectangle((13, 13, 33, 33), fill=(255, 255, 255))
    elif kind == "triangle":
        draw.polygon([(13, 30), (33, 30), (23, 14)], fill=(255, 255, 255))
    elif kind == "arrow":
        draw.polygon([(23, 12), (33, 26), (23, 26)], fill=(255, 255, 255))
        draw.rectangle((20, 26, 26, 34), fill=(255, 255, 255))
    return img


def test_square_glyph_means_generating():
    assert vision.classify_button(_button("square")) == "stop"


def test_triangle_glyph_means_ready():
    assert vision.classify_button(_button("triangle")) == "send"


def test_arrow_glyph_means_ready():
    assert vision.classify_button(_button("arrow")) == "send"


def test_blank_button_is_unknown():
    blank = Image.new("RGB", (46, 46), (20, 20, 20))
    assert vision.classify_button(blank) == "unknown"


def test_stability_needs_repeatable_frames():
    a = Image.new("RGB", (100, 100), (10, 10, 10))
    b = Image.new("RGB", (100, 100), (10, 10, 10))
    c = Image.new("RGB", (100, 100), (250, 250, 250))
    assert vision.stable([a, b])
    assert not vision.stable([a, c])
    assert not vision.stable([a])


def test_diff_ratio_ignores_small_noise():
    a = Image.new("RGB", (100, 100), (100, 100, 100))
    b = a.copy()
    b.putpixel((0, 0), (105, 105, 105))
    assert vision.diff_ratio(a, b) < 0.001


def test_region_hash_is_stable_across_noise():
    a = Image.new("RGB", (200, 100), (60, 60, 60))
    b = a.copy()
    b.putpixel((5, 5), (250, 10, 10))
    assert vision.region_hash(a) == vision.region_hash(b)
