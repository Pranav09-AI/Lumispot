"""Regenerate assets/logo.png and assets/logo.ico from the drawn logo.

Run from the project root:
    .venv\\Scripts\\python.exe assets\\make_logo.py
"""

import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QGuiApplication, QImage

from lumispot.ui.branding import draw_logo

ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)


def png_bytes(image: QImage) -> bytes:
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data())


def write_ico(path: Path, sizes: tuple[int, ...] = ICO_SIZES) -> None:
    entries = [(size, png_bytes(draw_logo(size))) for size in sizes]
    header = struct.pack("<HHH", 0, 1, len(entries))
    offset = 6 + 16 * len(entries)
    directory, data = b"", b""
    for size, blob in entries:
        dimension = 0 if size >= 256 else size
        directory += struct.pack(
            "<BBBBHHII", dimension, dimension, 0, 0, 1, 32, len(blob), offset
        )
        data += blob
        offset += len(blob)
    path.write_bytes(header + directory + data)


def main() -> None:
    QGuiApplication(sys.argv)
    assets = Path(__file__).resolve().parent
    draw_logo(512).save(str(assets / "logo.png"), "PNG")
    write_ico(assets / "logo.ico")
    print(f"wrote {assets / 'logo.png'} and {assets / 'logo.ico'}")


if __name__ == "__main__":
    main()
