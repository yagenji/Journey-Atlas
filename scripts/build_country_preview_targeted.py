#!/usr/bin/env python3
"""Build a fast local preview package for specific JOURNEY ATLAS Country pages.

This script is intentionally CI/review-only. It does NOT replace the production
Cloudflare build. It generates only the requested Country pages, packages only
their Country JSON plus referenced Country imagery, and copies shared runtime
assets needed by the browser QA.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import unicodedata
from pathlib import Path
from typing import Any

import build_site
import package_site
from build_region_pages import generate_region_pages

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
COUNTRY_DIR = ROOT / "data" / "countries"
RUNTIME_DATA_FILES = [
    "atlas-destinations.json",
    "region-taxonomy.json",
    "theme-taxonomy.json",
    "map-data-sources.json",
    "scene-origins.json",
    "geo-facts.json",
]
STATIC_PAGE_DIRS = ["about", "faq", "privacy"]


def parse_slugs(raw: str) -> list[str]:
    slugs = []
    seen: set[str] = set()
    for value in raw.replace(" ", ",").split(","):
        slug = value.strip()
        if slug and slug not in seen:
            seen.add(slug)
            slugs.append(slug)
    if not slugs:
        raise ValueError("At least one target slug is required")
    return slugs


def collect_image_refs(value: object, refs: set[str]) -> None:
    if isinstance(value, str):
        clean = value.split("?", 1)[0].split("#", 1)[0]
        if clean.startswith("assets/images/"):
            refs.add(clean)
        return
    if isinstance(value, dict):
        for item in value.values():
            collect_image_refs(item, refs)
        return
    if isinstance(value, list):
        for item in value:
            collect_image_refs(item, refs)


def include_pager_neighbors(slugs: list[str]) -> list[str]:
    """Package the adjacent pages and Heroes rendered/prefetched by atlas-pager.js.

    Keep the requested QA targets separate from these runtime dependencies. Order
    follows atlas-order.js: taxonomy chapters, then English names within each.
    """
    registry = json.loads((ROOT / "data/atlas-destinations.json").read_text(encoding="utf-8"))
    taxonomy = json.loads((ROOT / "data/region-taxonomy.json").read_text(encoding="utf-8"))
    # The live atlas-order.js excludes China detail pages from the 200-page
    # Country pager. Match its order so every actual previous/next Hero is packed.
    detail_slugs = set(registry.get("detailRegionSlugs") or ["hong-kong", "macau"])
    by_iso = {
        item["iso2"]: item for item in registry.get("destinations", [])
        if item.get("atlasPublished") and item.get("href")
        and item.get("slug") not in detail_slugs
    }
    pages: list[str] = []
    used: set[str] = set()
    for region in taxonomy.get("regions", []):
        for group in region.get("subregions") or [region]:
            items = [by_iso[iso] for iso in group.get("iso2", [])
                     if iso in by_iso and by_iso[iso]["slug"] not in used]
            items.sort(key=lambda item: "".join(
                char for char in unicodedata.normalize("NFKD", item["nameEn"]).casefold()
                if not unicodedata.combining(char)
            ))
            for item in items:
                pages.append(item["slug"])
                used.add(item["slug"])
    expanded = list(slugs)
    for slug in slugs:
        if slug in pages and len(pages) > 1:
            at = pages.index(slug)
            for neighbor in (pages[(at - 1) % len(pages)], pages[(at + 1) % len(pages)]):
                if neighbor not in expanded:
                    expanded.append(neighbor)
    return expanded


def version_runtime_image_refs(value: object) -> object:
    if isinstance(value, str):
        clean = value.split("?", 1)[0]
        if clean.startswith("assets/images/"):
            resolved = package_site.resolve_source_image_ref(clean)
            if "/approved/" in resolved:
                return build_site.versioned_approved_image(resolved)
            return resolved
        return value
    if isinstance(value, dict):
        return {key: version_runtime_image_refs(item) for key, item in value.items()}
    if isinstance(value, list):
        return [version_runtime_image_refs(item) for item in value]
    return value


def copy_file(source: Path, destination: Path) -> None:
    if not source.exists():
        raise FileNotFoundError(f"Required preview file missing: {source.relative_to(ROOT)}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)


def copy_tree(source: Path, destination: Path) -> None:
    if not source.exists():
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, destination)


def write_json(payload: object, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def target_destinations(slugs: list[str]) -> tuple[list[dict[str, Any]], set[str]]:
    registries = build_site.load_registries()
    destinations = {item["slug"]: item for item in build_site.all_destinations(registries)}
    published = {item["slug"] for item in build_site.published_destinations(registries)}
    selected: list[dict[str, Any]] = []
    for slug in slugs:
        item = destinations.get(slug)
        if item is None:
            raise ValueError(f"Unknown target slug: {slug}")
        country_path = COUNTRY_DIR / f"{slug}.json"
        if not country_path.exists():
            raise FileNotFoundError(f"Country JSON missing: {country_path.relative_to(ROOT)}")
        data = json.loads(country_path.read_text(encoding="utf-8"))
        if data.get("schemaVersion") != 2:
            raise ValueError(f"Target Country is not schemaVersion=2: {slug}")
        selected.append(item)
    return selected, published


def build_target_pages(slugs: list[str]) -> None:
    selected, published = target_destinations(slugs)
    build_site.clean_generated_country_pages()
    build_site.bundle_css("assets/css/country.css", build_site.COUNTRY_CSS_SOURCES)
    build_site.prepare_app_js()
    build_site.prepare_generic_country_page()

    urls: list[str] = []
    for item in selected:
        canonical = build_site.generate_country_page(item, published=item["slug"] in published)
        if item["slug"] in published:
            urls.append(canonical)
    urls.extend(generate_region_pages(site_url=build_site.SITE_URL, version=build_site.BUILD_VERSION, parents=set(slugs)))
    build_site.generate_sitemap(urls)


def package_shared_runtime() -> None:
    for name in ("index.html", "404.html", "_redirects", "sitemap.xml", "robots.txt"):
        copy_file(ROOT / name, DIST / name)
    for page in STATIC_PAGE_DIRS:
        source = ROOT / page
        if (source / "index.html").exists():
            copy_tree(source, DIST / page)

    assets = ROOT / "assets"
    for child in assets.iterdir():
        if child.name == "images":
            continue
        destination = DIST / "assets" / child.name
        if child.is_dir():
            copy_tree(child, destination)
        else:
            copy_file(child, destination)


def package_runtime_data(slugs: list[str]) -> set[str]:
    refs: set[str] = set()
    for name in RUNTIME_DATA_FILES:
        source = ROOT / "data" / name
        payload = json.loads(source.read_text(encoding="utf-8"))
        write_json(version_runtime_image_refs(payload), DIST / "data" / name)

    # A targeted preview needs real, matching recommendations from at least six
    # other Country families. Keeping only the target Countries in this index
    # leaves Region pages with too few cards (and gives misleading browser QA).
    # Include a small, image-complete subset of published matching Scenes instead
    # of copying the entire global index and its >1,000 thumbnails.
    scene_index = json.loads((ROOT / "data" / "top-scene-index.json").read_text(encoding="utf-8"))
    registry = json.loads((ROOT / "data" / "atlas-destinations.json").read_text(encoding="utf-8"))
    published = {item["slug"] for item in registry["destinations"]
                 if item.get("atlasPublished") and item.get("href")}
    # Select preview support scenes by the cover subject and approximate
    # geographic context, rather than by alphabetical first-match families.
    # The live recommender is allowed to return fewer than six cards.
    page_focuses: list[tuple[set[str], float | None]] = []
    for slug in slugs:
        country = json.loads((COUNTRY_DIR / f"{slug}.json").read_text(encoding="utf-8"))
        family_pages = [country] + [
            json.loads(path.read_text(encoding="utf-8"))
            for path in sorted((ROOT / "data" / "regions" / slug).glob("*.json"))
        ]
        for page in family_pages:
            hero = page.get("hero") or {}
            primary = hero if hero.get("sceneTypes") else next(
                (item for item in page.get("scenes", []) if item.get("sceneTypes")), {}
            )
            types = set(primary.get("sceneTypes", []))
            lat = (primary.get("coordinates") or {}).get("latitude")
            if isinstance(lat, (int, float)) and abs(lat) >= 50 and types.intersection(
                {"fjord", "island", "peak", "cliff"}
            ) and any((scene.get("sceneTypes") or [None])[0] == "glacier"
                      for scene in page.get("scenes", [])):
                types.add("glacier")
            if types:
                page_focuses.append((types, lat))

    latitude_sensitive = {
        "fjord", "island", "bay", "harbor", "beach", "lagoon", "reef", "cliff",
        "forest", "rainforest", "grassland", "wetland", "dune", "oasis",
        "rock", "cave", "lake", "river", "waterfall", "birds", "wildlife",
        "marine", "village", "oldtown", "colorful",
    }
    support: dict[str, list] = {}
    for focus_types, focus_lat in page_focuses:
        eligible: list[tuple[float, str, list]] = []
        for candidate_slug, rows in scene_index.get("countries", {}).items():
            if candidate_slug in slugs or candidate_slug not in published:
                continue
            for row in rows:
                matches = focus_types.intersection(row[2])
                if not matches:
                    continue
                scene_lat = row[4] if len(row) > 4 else None
                delta = (abs(abs(scene_lat) - abs(focus_lat))
                         if isinstance(scene_lat, (int, float)) and
                            isinstance(focus_lat, (int, float)) else None)
                if delta is not None and all(
                    kind in latitude_sensitive and delta > (24 if kind in {
                        "island", "bay", "harbor", "rock", "cliff", "birds",
                        "beach", "lake", "river", "village"
                    } else 30) for kind in matches
                ):
                    continue
                eligible.append((len(matches) * 5 - (delta or 0) / 20,
                                 candidate_slug, row))
        eligible.sort(key=lambda value: (-value[0], value[1], value[2][0]))
        selected_families: set[str] = set()
        for _, candidate_slug, row in eligible:
            if candidate_slug in selected_families:
                continue
            selected_families.add(candidate_slug)
            selected = support.setdefault(candidate_slug, [])
            if row not in selected:
                selected.append(row)
            if len(selected_families) >= 10:
                break
    scene_index["countries"] = {
        **{slug: rows for slug, rows in scene_index.get("countries", {}).items() if slug in slugs},
        **support,
    }
    for key in ("heroes", "heroTypes"):
        scene_index[key] = {slug: value for slug, value in scene_index.get(key, {}).items() if slug in slugs}
    scene_index["regionHeroes"] = [row for row in scene_index.get("regionHeroes", []) if row.get("parentSlug") in slugs]
    write_json(scene_index, DIST / "data" / "top-scene-index.json")
    write_json({"version": 1, "regionHeroes": scene_index["regionHeroes"]}, DIST / "data" / "top-region-index.json")
    for slug, rows in scene_index["countries"].items():
        if slug in support:
            for scene_id, *_ in rows:
                copy_file(
                    ROOT / "assets" / "images" / "top" / "scenes" / slug / f"{scene_id}.webp",
                    DIST / "assets" / "images" / "top" / "scenes" / slug / f"{scene_id}.webp",
                )
        else:
            scene_dir = ROOT / "assets" / "images" / "top" / "scenes" / slug
            if scene_dir.is_dir():
                copy_tree(scene_dir, DIST / "assets" / "images" / "top" / "scenes" / slug)

    # Hero thumbnails used by the page-turn and similar-scenery cards (scripts/build_card_thumbs.py).
    copy_tree(ROOT / "assets" / "images" / "top" / "cards", DIST / "assets" / "images" / "top" / "cards")

    for slug in slugs:
        source = COUNTRY_DIR / f"{slug}.json"
        payload = json.loads(source.read_text(encoding="utf-8"))
        collect_image_refs(payload, refs)
        write_json(version_runtime_image_refs(payload), DIST / "data" / "countries" / source.name)
        copy_tree(ROOT / "countries" / slug, DIST / "countries" / slug)
        # Country-style regional links reference a sibling Country's approved Hero.
        # Include only that image, not the sibling's entire page or image set.
        for region in payload.get("regionDiscoveries", []):
            if region.get("kind") != "country":
                continue
            child_slug = region.get("slug", "")
            if not isinstance(child_slug, str) or not child_slug.replace("-", "").isalnum():
                continue
            child_path = COUNTRY_DIR / f"{child_slug}.json"
            if child_path.exists():
                child_data = json.loads(child_path.read_text(encoding="utf-8"))
                collect_image_refs(child_data.get("hero", {}), refs)
        # Region imagery is a separate editorial layer, not part of Country JSON.
        for region_path in sorted((ROOT / "data" / "regions" / slug).glob("*.json")):
            collect_image_refs(json.loads(region_path.read_text(encoding="utf-8")), refs)
    return refs


def package_target_images(refs: set[str]) -> None:
    for relative in sorted(refs):
        if relative.endswith(".parts.json"):
            payload, output = package_site.decode_parts_manifest(relative)
            destination = DIST / output
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(payload)
            continue
        copy_file(ROOT / relative, DIST / relative)
        # TASTE OF cards and phone-size Hero / Scene copies (build_taste_thumbs.py, build_mobile_scenes.py).
        for copy_root in ("assets/images/top/taste/", "assets/images/top/mobile/"):
            thumb = copy_root + relative.removeprefix("assets/images/")
            if (ROOT / thumb).is_file():
                copy_file(ROOT / thumb, DIST / thumb)


def write_preview_metadata(slugs: list[str]) -> None:
    (DIST / "_headers").write_text(
        "/*\n  X-Content-Type-Options: nosniff\n  Referrer-Policy: strict-origin-when-cross-origin\n",
        encoding="utf-8",
    )
    write_json(
        {
            "mode": "TARGETED_COUNTRY_PREVIEW",
            "targets": slugs,
            "buildVersion": build_site.BUILD_VERSION,
            "siteUrl": build_site.SITE_URL,
        },
        DIST / "preview-build-meta.json",
    )


def validate_preview(slugs: list[str], refs: set[str]) -> None:
    packaged_country_json = sorted(path.stem for path in (DIST / "data" / "countries").glob("*.json"))
    if packaged_country_json != sorted(slugs):
        raise ValueError(
            f"Targeted preview packaged unexpected Country JSON: expected={sorted(slugs)} found={packaged_country_json}"
        )
    packaged_pages = sorted(path.parent.name for path in (DIST / "countries").glob("*/index.html"))
    if packaged_pages != sorted(slugs):
        raise ValueError(
            f"Targeted preview generated unexpected Country pages: expected={sorted(slugs)} found={packaged_pages}"
        )
    resolved_refs = {package_site.resolve_source_image_ref(relative) for relative in refs}
    missing = [relative for relative in sorted(resolved_refs) if not (DIST / relative).exists()]
    if missing:
        raise FileNotFoundError(f"Targeted preview image set incomplete: {missing}")

    for slug in slugs:
        # All requested Region reviews must be present and carry their referenced assets.
        for region_path in sorted((ROOT / "data" / "regions" / slug).glob("*.json")):
            region = json.loads(region_path.read_text(encoding="utf-8"))
            region_page = DIST / "countries" / slug / region["slug"] / "index.html"
            if not region_page.is_file():
                raise FileNotFoundError(f"Target Region preview page missing: {region_page}")
        page = DIST / "countries" / slug / "index.html"
        if not page.exists():
            raise FileNotFoundError(f"Target Country preview page missing: {slug}")
        payload = json.loads((DIST / "data" / "countries" / f"{slug}.json").read_text(encoding="utf-8"))
        hero = payload.get("hero", {}).get("image", "")
        if isinstance(hero, str) and hero.startswith("assets/images/"):
            clean = hero.split("?", 1)[0]
            if not (DIST / clean).exists():
                raise FileNotFoundError(f"Target Country Hero missing from preview: {slug}: {clean}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Build only the requested Country preview package")
    parser.add_argument(
        "--slugs",
        default=os.environ.get("TARGET_SLUGS", ""),
        help="Comma-separated Country slugs (defaults to TARGET_SLUGS)",
    )
    args = parser.parse_args()
    slugs = parse_slugs(args.slugs)
    packaged_slugs = include_pager_neighbors(slugs)

    if DIST.exists():
        shutil.rmtree(DIST)
    build_target_pages(packaged_slugs)
    # Refresh the schema-7 scene index, including geography, for truthful preview QA.
    build_site.build_top_scene_index()
    DIST.mkdir(parents=True, exist_ok=True)
    package_shared_runtime()
    refs = package_runtime_data(packaged_slugs)
    package_target_images(refs)
    write_preview_metadata(slugs)
    validate_preview(packaged_slugs, refs)

    file_count = sum(1 for path in DIST.rglob("*") if path.is_file())
    size_bytes = sum(path.stat().st_size for path in DIST.rglob("*") if path.is_file())
    print(
        f"Targeted Country preview ready: {', '.join(slugs)}; "
        f"{len(refs)} referenced image(s); {file_count} files; {size_bytes / (1024 * 1024):.1f} MiB."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
