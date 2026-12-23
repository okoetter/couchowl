"""Build core/static/core/favicon.ico from icon.svg.

    uv run python scripts/make_favicon.py

Needs `rsvg-convert` (librsvg). An .ico file is a small table of contents followed by the
images, which may be ordinary PNGs, so no image library is needed.
"""

import struct
import subprocess
from pathlib import Path

ICONS = Path(__file__).resolve().parent.parent / "core" / "static" / "core"
SIZES = (16, 32, 48)


def render_png(size: int) -> bytes:
    command = ["rsvg-convert", "-w", str(size), "-h", str(size), str(ICONS / "icon.svg")]
    return subprocess.run(command, check=True, capture_output=True).stdout  # noqa: S603


def build_ico(images: dict[int, bytes]) -> bytes:
    """Pack PNG images (by edge length in pixels, below 256) into one .ico file."""
    header = struct.pack("<HHH", 0, 1, len(images))  # reserved, type 1 = icon, image count
    offset = len(header) + 16 * len(images)
    entries = b""
    for size, png in images.items():
        # width, height, palette colors, reserved, color planes, bits per pixel, length, offset
        entries += struct.pack("<BBBBHHII", size, size, 0, 0, 1, 32, len(png), offset)
        offset += len(png)
    return header + entries + b"".join(images.values())


if __name__ == "__main__":
    (ICONS / "favicon.ico").write_bytes(build_ico({size: render_png(size) for size in SIZES}))
