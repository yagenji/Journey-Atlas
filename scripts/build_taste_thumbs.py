#!/usr/bin/env python3
"""800px copies of the TASTE OF food images for Country and Region pages.

The approved food images are 1200 px wide (about 150 KB each), but a taste card is
shown at most ~350 CSS px wide. The copy keeps the source aspect ratio (the card
framing checks the image's 3:2 / 4:3 shape) and mirrors the source path:

    assets/images/{slug}/approved/food-x.webp
 -> assets/images/top/taste/{slug}/approved/food-x.webp

manifest.json records the SHA-1 of each source, so a changed food image is redone.

    python3 scripts/build_taste_thumbs.py          # create / refresh
    python3 scripts/build_taste_thumbs.py --check  # exit 1 if any copy is missing or stale
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_ROOT = ROOT / "assets" / "images" / "top" / "taste"
MANIFEST = OUT_ROOT / "manifest.json"
PREFIX = "assets/images/"
WIDTH = 800
QUALITY = 82


def thumb_ref(image: str) -> str:
    """Taste thumbnail path for an approved food image path (query string dropped)."""
    clean = image.split("?", 1)[0]
    return "assets/images/top/taste/" + clean[len(PREFIX):]


def taste_sources() -> list[str]:
    files = sorted((ROOT / "data" / "countries").glob("*.json")) + sorted((ROOT / "data" / "regions").glob("*/*.json"))
    refs: set[str] = set()
    for path in files:
        data = json.loads(path.read_text(encoding="utf-8"))
        for item in (data.get("taste") or {}).get("items") or []:
            image = item.get("image")
            if isinstance(image, str):
                clean = image.split("?", 1)[0]
                if clean.startswith(PREFIX) and clean.endswith(".webp") and "/approved/" in clean:
                    refs.add(clean)
    return sorted(refs)


def sha1(path: Path) -> str:
    return hashlib.sha1(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()

    manifest = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {}
    wanted: dict[str, str] = {}
    todo: list[tuple[str, str]] = []
    missing_sources: list[str] = []
    for ref in taste_sources():
        source = ROOT / ref
        if not source.exists():
            missing_sources.append(ref)
            continue
        digest = sha1(source)
        wanted[ref] = digest
        if manifest.get(ref) != digest or not (ROOT / thumb_ref(ref)).exists():
            todo.append((ref, digest))
    stale = sorted(set(manifest) - set(wanted))

    if missing_sources:
        print("missing source:\n  " + "\n  ".join(missing_sources), file=sys.stderr)
        return 1
    if args.check:
        if todo or stale:
            print(f"Taste thumbnails: {len(todo)} to build, {len(stale)} to remove. "
                  "Run python3 scripts/build_taste_thumbs.py", file=sys.stderr)
            return 1
        print(f"Taste thumbnails up to date ({len(wanted)}).")
        return 0

    from PIL import Image

    for ref, digest in todo:
        target = ROOT / thumb_ref(ref)
        target.parent.mkdir(parents=True, exist_ok=True)
        with Image.open(ROOT / ref) as image:
            height = round(WIDTH * image.height / image.width)
            image.convert("RGB").resize((WIDTH, height), Image.LANCZOS).save(target, "WEBP", quality=QUALITY, method=6)
        manifest[ref] = digest
    for ref in stale:
        (ROOT / thumb_ref(ref)).unlink(missing_ok=True)
        manifest.pop(ref, None)
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps(dict(sorted(manifest.items())), indent=0) + "\n", encoding="utf-8")
    print(f"Taste thumbnails: {len(todo)} built, {len(stale)} removed, {len(wanted)} total.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
