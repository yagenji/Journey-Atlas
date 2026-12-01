#!/usr/bin/env python3
"""Build smaller width variants of the seven top-page regional Hero montages.

The approved 1672px originals stay untouched and remain the largest srcset
candidate. Phones and tablets get a 640/960/1280px variant instead of the
full-size image (see the Hero srcset in index.html and assets/js/top.js).

Usage:
  python3 scripts/build_hero_variants.py          # (re)build variants
  python3 scripts/build_hero_variants.py --check  # fail if any are missing or stale
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIR = ROOT / "assets" / "images" / "top" / "regions"
OUT_DIR = SOURCE_DIR / "sizes"
MANIFEST = OUT_DIR / "manifest.json"
WIDTHS = (640, 960, 1280)
QUALITY = 82


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def render(source: Path, width: int) -> bytes:
    with Image.open(source) as image:
        image = image.convert("RGB")
        height = round(width * image.height / image.width)
        resized = image.resize((width, height), Image.LANCZOS)
    buffer = io.BytesIO()
    resized.save(buffer, "WEBP", quality=QUALITY, method=6)
    return buffer.getvalue()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()

    sources = sorted(SOURCE_DIR.glob("top-*.webp"))
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {}
    expected: dict[str, str] = {}
    problems: list[str] = []

    for source in sources:
        digest = sha(source)
        expected[source.name] = digest
        for width in WIDTHS:
            target = OUT_DIR / f"{source.stem}-{width}.webp"
            stale = manifest.get(source.name) != digest or not target.exists()
            if args.check:
                if stale:
                    problems.append(f"missing or stale: {target.relative_to(ROOT)}")
                continue
            if stale:
                OUT_DIR.mkdir(parents=True, exist_ok=True)
                target.write_bytes(render(source, width))
                print(f"wrote {target.relative_to(ROOT)} ({target.stat().st_size:,} bytes)")

    if args.check:
        if problems:
            print("\n".join(problems), file=sys.stderr)
            return 1
        print(f"Hero variants OK ({len(sources)} images x {len(WIDTHS)} widths)")
        return 0

    MANIFEST.write_text(json.dumps(expected, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
