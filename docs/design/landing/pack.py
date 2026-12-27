"""
Packs the scroll films for the landing page.

    python pack.py <folder of rendered frames> ../../../core/static/core/landing/film

Hundreds of small files would mean hundreds of requests, and on Vercel each one runs
Django. So the frames of a film go into a few files of about 1.5 MB. Inside, each
frame is: its number (2 bytes), its length (4 bytes), then the WebP itself. Every 8th
frame comes first, then the gaps, so the page can play a film before it has all
arrived (landing.js, class Film). Prints the data-parts numbers for landing.html.
"""

import struct
import sys
from pathlib import Path

LIMIT = 1_500_000


def order(n):
    seen = [n - 1, 0]
    for step in (8, 4, 2, 1):
        seen += [i for i in range(0, n, step) if i not in seen]
    return seen


def pack(folder, out):
    frames = sorted(folder.glob("*.webp"))
    parts, size = [[]], 0
    for i in order(len(frames)):
        data = frames[i].read_bytes()
        if size and size + len(data) > LIMIT:
            parts.append([])
            size = 0
        parts[-1].append(struct.pack(">HI", i, len(data)) + data)
        size += len(data)
    for k, chunk in enumerate(parts):
        (out / f"{folder.name}-{k}.bin").write_bytes(b"".join(chunk))
    print(folder.name, "frames", len(frames), "parts", len(parts))
    return len(frames), len(parts)


if __name__ == "__main__":
    source, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    for folder in sorted(p for p in source.iterdir() if p.is_dir()):
        pack(folder, out)
