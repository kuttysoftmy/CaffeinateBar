"""Generate the tray icons shipped with the Windows port.

Dev-only helper (needs Pillow). The runtime app itself uses only the
Python standard library and loads the generated .ico files.

Usage:
    python tools/generate_icons.py
"""

from pathlib import Path

from PIL import Image, ImageDraw

ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
SIZES = [(16, 16), (20, 20), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def draw_cup(size: int, active: bool) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    s = size / 256.0

    outline = (60, 35, 15, 255) if active else (120, 120, 120, 255)
    body = (255, 255, 255, 255) if active else (235, 235, 235, 255)
    coffee = (107, 62, 32, 255) if active else (170, 170, 170, 255)
    saucer = (107, 62, 32, 255) if active else (150, 150, 150, 255)
    w = max(2, int(12 * s))

    # Saucer
    d.ellipse([28 * s, 185 * s, 205 * s, 215 * s], fill=saucer)
    # Cup body (slightly tapered)
    d.polygon(
        [(48 * s, 88 * s), (185 * s, 88 * s), (172 * s, 182 * s), (62 * s, 182 * s)],
        fill=body,
        outline=outline,
        width=w,
    )
    # Coffee surface
    d.ellipse([52 * s, 76 * s, 181 * s, 102 * s], fill=coffee, outline=outline, width=w)
    # Handle
    d.arc([168 * s, 98 * s, 222 * s, 162 * s], start=-70, end=80, fill=outline, width=w)
    # Steam (active only)
    if active:
        for x in (92, 117, 142):
            d.arc([x * s, 30 * s, (x + 16) * s, 66 * s], start=200, end=340, fill=(150, 90, 50, 255), width=w)
    return img


def build(name: str, active: bool) -> None:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    base = draw_cup(256, active)
    path = ASSETS_DIR / name
    base.save(path, format="ICO", sizes=SIZES)
    print(f"wrote {path}")


if __name__ == "__main__":
    build("caffeinate_active.ico", active=True)
    build("caffeinate_inactive.ico", active=False)
