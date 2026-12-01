#!/usr/bin/env python3
"""Small copies of the Hero images for top-page cards, and of the theme photos.

The top page shows up to 250 Country/Region cards and the Hero tiles of 景色から探す.
They used the approved full-size Hero images (about 380 KB each) for a card that is
only ~100 px tall. This builds 480 px wide WebP copies (the source aspect ratio is
kept, so CSS cover cropping frames them exactly like the originals):

    assets/images/top/cards/{slug}.webp    one per registry destination and Region page
    assets/images/top/themes/{theme}.webp  the eight テーマから探す photos (192 px wide)

manifest.json in each folder records the SHA-1 of the source, so a changed Hero
image is redone.

    python3 scripts/build_card_thumbs.py          # create / refresh
    python3 scripts/build_card_thumbs.py --check  # exit 1 if any copy is missing or stale
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "data" / "atlas-destinations.json"
REGION_DIR = ROOT / "data" / "regions"
CARD_ROOT = ROOT / "assets" / "images" / "top" / "cards"
THEME_ROOT = ROOT / "assets" / "images" / "top" / "themes"
CARD_WIDTH = 480
THEME_WIDTH = 192
QUALITY = 72

# テーマから探す photos (index.html #themes). Keep in step with the theme cards there.
THEME_SOURCES = {
    "earth": "assets/images/iceland/approved/hero-seljalandsfoss.webp",
    "city": "assets/images/morocco/approved/scene-1-chefchaouen-medina.webp",
    "history": "assets/images/greece/approved/acropolis-athens.webp",
    "life": "assets/images/vietnam/approved/cai-rang-floating-market.webp",
    "wildlife": "assets/images/costarica/approved/la-selva-red-eyed-tree-frog.webp",
    "sea": "assets/images/palau/approved/scene-02-blue-corner.webp",
    "food": "assets/images/italy/approved/food-pizza-napoletana.webp",
    "road": "assets/images/norway/approved/atlantic-road.webp",
}


def strip(ref: str) -> str:
    return ref.split("?", 1)[0]


def card_sources() -> dict[str, Path]:
    sources: dict[str, Path] = {}
    for item in json.loads(REGISTRY.read_text(encoding="utf-8")).get("destinations", []):
        if item.get("slug") and isinstance(item.get("image"), str):
            sources[item["slug"]] = ROOT / strip(item["image"])
    for path in sorted(REGION_DIR.glob("*/*.json")):
        region = json.loads(path.read_text(encoding="utf-8"))
        image = (region.get("hero") or {}).get("image")
        if region.get("slug") and isinstance(image, str):
            sources[region["slug"]] = ROOT / strip(image)
    return sources


def sha1(path: Path) -> str:
    return hashlib.sha1(path.read_bytes()).hexdigest()


def sync(root: Path, sources: dict[str, Path], width: int, check: bool) -> list[str]:
    manifest_path = root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    wanted: dict[str, str] = {}
    todo = []
    problems: list[str] = []
    for key, source in sorted(sources.items()):
        if not source.exists():
            problems.append(f"missing source: {source.relative_to(ROOT)}")
            continue
        digest = sha1(source)
        wanted[key] = digest
        if manifest.get(key) != digest or not (root / f"{key}.webp").exists():
            todo.append((key, source, digest))
    stale = sorted(set(manifest) - set(wanted))
    if check:
        if todo or stale:
            problems.append(f"{root.relative_to(ROOT)}: {len(todo)} to build, {len(stale)} to remove. "
                            "Run python3 scripts/build_card_thumbs.py")
        return problems

    from PIL import Image

    root.mkdir(parents=True, exist_ok=True)
    for key, source, digest in todo:
        with Image.open(source) as image:
            height = round(width * image.height / image.width)
            image = image.convert("RGB").resize((width, height), Image.LANCZOS)
            image.save(root / f"{key}.webp", "WEBP", quality=QUALITY, method=6)
        manifest[key] = digest
    for key in stale:
        (root / f"{key}.webp").unlink(missing_ok=True)
        manifest.pop(key, None)
    manifest_path.write_text(json.dumps(dict(sorted(manifest.items())), indent=0) + "\n", encoding="utf-8")
    print(f"{root.relative_to(ROOT)}: {len(todo)} built, {len(stale)} removed, {len(wanted)} total.")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    problems = sync(CARD_ROOT, card_sources(), CARD_WIDTH, args.check)
    problems += sync(THEME_ROOT, {k: ROOT / v for k, v in THEME_SOURCES.items()}, THEME_WIDTH, args.check)
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1
    if args.check:
        print("Card and theme thumbnails up to date.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
