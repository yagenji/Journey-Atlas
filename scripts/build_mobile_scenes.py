#!/usr/bin/env python3
"""Phone-size copies of the Hero and 景色8選 images for Country and Region pages.

Phones (viewport up to 760 px) get a 1024 px wide, quality-80 copy instead of the
approved original; tablets, desktops and the full-screen scene view keep the
original. The copy keeps the source aspect ratio and mirrors the source path:

    assets/images/{slug}/approved/x.webp
 -> assets/images/top/mobile/{slug}/approved/x.webp

manifest.json records the SHA-1 of each source, so a changed image is redone.

    python3 scripts/build_mobile_scenes.py          # create / refresh
    python3 scripts/build_mobile_scenes.py --check  # exit 1 if any copy is missing or stale
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_ROOT = ROOT / "assets" / "images" / "top" / "mobile"
MANIFEST = OUT_ROOT / "manifest.json"
PREFIX = "assets/images/"
WIDTH = 1024
QUALITY = 80


def mobile_ref(image: str) -> str:
    """Phone copy path for an approved image path (query string dropped)."""
    clean = image.split("?", 1)[0]
    return "assets/images/top/mobile/" + clean[len(PREFIX):]


def usable(ref: object) -> bool:
    if not isinstance(ref, str):
        return False
    clean = ref.split("?", 1)[0]
    return clean.startswith(PREFIX) and clean.endswith(".webp") and "/approved/" in clean


def sources() -> list[str]:
    files = sorted((ROOT / "data" / "countries").glob("*.json")) + sorted((ROOT / "data" / "regions").glob("*/*.json"))
    refs: set[str] = set()
    for path in files:
        data = json.loads(path.read_text(encoding="utf-8"))
        images = [(data.get("hero") or {}).get("image")]
        images += [scene.get("image") for scene in data.get("scenes") or [] if isinstance(scene, dict)]
        refs.update(ref.split("?", 1)[0] for ref in images if usable(ref))
    return sorted(refs)


def sha1(path: Path) -> str:
    return hashlib.sha1(path.read_bytes()).hexdigest()


def render(ref: str) -> str:
    from PIL import Image

    target = ROOT / mobile_ref(ref)
    target.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(ROOT / ref) as image:
        image = image.convert("RGB")
        if image.width > WIDTH:
            image = image.resize((WIDTH, round(WIDTH * image.height / image.width)), Image.LANCZOS)
        image.save(target, "WEBP", quality=QUALITY, method=6)
    return ref


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()

    manifest = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {}
    wanted: dict[str, str] = {}
    todo: list[str] = []
    missing: list[str] = []
    for ref in sources():
        source = ROOT / ref
        if not source.exists():
            missing.append(ref)
            continue
        digest = sha1(source)
        wanted[ref] = digest
        if manifest.get(ref) != digest or not (ROOT / mobile_ref(ref)).exists():
            todo.append(ref)
    stale = sorted(set(manifest) - set(wanted))

    if missing:
        print("missing source:\n  " + "\n  ".join(missing), file=sys.stderr)
        return 1
    if args.check:
        if todo or stale:
            print(f"Phone image copies: {len(todo)} to build, {len(stale)} to remove. "
                  "Run python3 scripts/build_mobile_scenes.py", file=sys.stderr)
            return 1
        print(f"Phone image copies up to date ({len(wanted)}).")
        return 0

    with ProcessPoolExecutor(max_workers=os.cpu_count() or 2) as pool:
        for ref in pool.map(render, todo, chunksize=8):
            manifest[ref] = wanted[ref]
    for ref in stale:
        (ROOT / mobile_ref(ref)).unlink(missing_ok=True)
        manifest.pop(ref, None)
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps(dict(sorted(manifest.items())), indent=0) + "\n", encoding="utf-8")
    print(f"Phone image copies: {len(todo)} built, {len(stale)} removed, {len(wanted)} total.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
