#!/usr/bin/env python3
"""Package the built JOURNEY ATLAS site into a clean static deploy directory.

Run scripts/build_site.py first. This packager intentionally excludes authoring
files, encoded source chunks, and the generic draft country route. Mature
schemaVersion=2 country pages are shipped for direct noindex review, while
atlasPublished=true still controls discovery, indexing and sitemap inclusion.
"""

from __future__ import annotations

import base64
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
DATA_DIR = ROOT / "data"
COUNTRY_DIR = DATA_DIR / "countries"
REGISTRY_PATHS = [
    DATA_DIR / "atlas-destinations.json",
]
ROOT_FILES = ["index.html", "404.html", "_redirects", "sitemap.xml", "robots.txt"]
STATIC_PAGE_DIRS = ["about", "faq", "privacy"]
RUNTIME_DATA_FILES = [
    "atlas-destinations.json",
    "region-taxonomy.json",
    "country-stats.json",
    "theme-taxonomy.json",
    "top-search-index.json",
    "top-season-index.json",
    "top-scene-index.json",
    "top-region-index.json",
    "map-data-sources.json",
    "scene-origins.json",
    "geo-facts.json",
]


def runtime_build_version() -> str:
    app_js = (ROOT / "assets" / "js" / "app.js").read_text(encoding="utf-8")
    match = re.search(r"const DATA_VERSION = '([^']+)';", app_js)
    if not match:
        raise ValueError("Built app.js DATA_VERSION marker missing")
    return match.group(1)


BUILD_VERSION = runtime_build_version()


def decode_parts_manifest(source: str) -> tuple[bytes, str]:
    """Reconstruct one approved image source from a generic chunk manifest."""
    manifest_path = ROOT / source
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    parts = manifest.get("parts") or []
    if not isinstance(parts, list) or not parts:
        raise ValueError(f"Image manifest has no parts: {source}")
    encoded = "".join(
        "".join((ROOT / str(part)).read_text(encoding="utf-8").split())
        for part in parts
    )
    signature = manifest.get("signature")
    if signature and not encoded.startswith(str(signature)):
        raise ValueError(f"Image manifest signature mismatch: {source}")
    payload = base64.b64decode(encoded, validate=True)
    output = manifest.get("output")
    if not isinstance(output, str) or not output.startswith("assets/images/"):
        raise ValueError(f"Image manifest output is missing/unsafe: {source}")
    if ".." in Path(output).parts:
        raise ValueError(f"Image manifest output escapes assets/images: {source}")
    return payload, output


def resolve_source_image_ref(value: str) -> str:
    if isinstance(value, str) and value.endswith(".parts.json"):
        _payload, output = decode_parts_manifest(value)
        return output
    return value


def resolve_runtime_image_refs(value: object) -> object:
    if isinstance(value, str):
        return resolve_source_image_ref(value)
    if isinstance(value, dict):
        return {key: resolve_runtime_image_refs(item) for key, item in value.items()}
    if isinstance(value, list):
        return [resolve_runtime_image_refs(item) for item in value]
    return value


def version_runtime_image_refs(value: object) -> object:
    """Version approved Country image URLs in deploy copies only."""
    if isinstance(value, str):
        if value.startswith("assets/images/") and "/approved/" in value:
            if "?v=" in value or "&v=" in value:
                return value
            separator = "&" if "?" in value else "?"
            return f"{value}{separator}v={BUILD_VERSION}"
        return value
    if isinstance(value, dict):
        return {key: version_runtime_image_refs(item) for key, item in value.items()}
    if isinstance(value, list):
        return [version_runtime_image_refs(item) for item in value]
    return value


def write_runtime_json(source: Path, destination: Path) -> None:
    payload = json.loads(source.read_text(encoding="utf-8"))
    payload = resolve_runtime_image_refs(payload)
    payload = version_runtime_image_refs(payload)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def published_slugs() -> list[str]:
    slugs: list[str] = []
    seen: set[str] = set()
    for path in REGISTRY_PATHS:
        registry = json.loads(path.read_text(encoding="utf-8"))
        for item in registry.get("destinations", []):
            if not item.get("atlasPublished"):
                continue
            slug = item.get("slug")
            if not slug:
                raise ValueError(f"Published destination without slug in {path.name}")
            if slug in seen:
                raise ValueError(f"Duplicate published slug: {slug}")
            seen.add(slug)
            slugs.append(slug)
    return slugs


def reviewable_slugs() -> list[str]:
    slugs: list[str] = []
    seen: set[str] = set()
    for path in REGISTRY_PATHS:
        registry = json.loads(path.read_text(encoding="utf-8"))
        for item in registry.get("destinations", []):
            slug = item.get("slug")
            if not slug or slug in seen:
                continue
            country_path = COUNTRY_DIR / f"{slug}.json"
            if not country_path.exists():
                continue
            data = json.loads(country_path.read_text(encoding="utf-8"))
            if data.get("schemaVersion") == 2:
                seen.add(slug)
                slugs.append(slug)
    return slugs


def ignore_asset_sources(_directory: str, names: list[str]) -> set[str]:
    ignored: set[str] = set()
    for name in names:
        if name.endswith(".b64") or name.endswith(".parts.json") or name.endswith("-parts"):
            ignored.add(name)
    return ignored


def copy_path(source: Path, destination: Path, *, ignore=None) -> None:
    if source.is_dir():
        shutil.copytree(source, destination, ignore=ignore)
    else:
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)


def collect_image_refs(value: object, refs: set[str]) -> None:
    if isinstance(value, str):
        if value.startswith("assets/images/"):
            refs.add(resolve_source_image_ref(value))
        return
    if isinstance(value, dict):
        for item in value.values():
            collect_image_refs(item, refs)
        return
    if isinstance(value, list):
        for item in value:
            collect_image_refs(item, refs)


def collect_manifest_refs(value: object, refs: set[str]) -> None:
    if isinstance(value, str):
        if value.startswith("assets/images/") and value.endswith(".parts.json"):
            refs.add(value)
        return
    if isinstance(value, dict):
        for item in value.values():
            collect_manifest_refs(item, refs)
        return
    if isinstance(value, list):
        for item in value:
            collect_manifest_refs(item, refs)


def reconstruct_manifest_assets(slugs: list[str]) -> None:
    refs: set[str] = set()
    for registry_path in REGISTRY_PATHS:
        collect_manifest_refs(json.loads(registry_path.read_text(encoding="utf-8")), refs)
    for slug in slugs:
        country_path = COUNTRY_DIR / f"{slug}.json"
        collect_manifest_refs(json.loads(country_path.read_text(encoding="utf-8")), refs)
    for source in sorted(refs):
        payload, output = decode_parts_manifest(source)
        destination = DIST / output
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(payload)


def production_image_paths(slugs: list[str]) -> set[str]:
    refs: set[str] = set()

    # Top-page visual assets are direct runtime dependencies.
    top_root = ROOT / "assets" / "images" / "top"
    if top_root.exists():
        for path in top_root.rglob("*"):
            if path.is_file():
                refs.add(path.relative_to(ROOT).as_posix())

    # Destination registries may reference card art before a Country Page is reviewable.
    for registry_path in REGISTRY_PATHS:
        collect_image_refs(json.loads(registry_path.read_text(encoding="utf-8")), refs)

    # Reviewable Country JSON is the source of truth for Hero, Scene and Map assets.
    for slug in slugs:
        country_path = COUNTRY_DIR / f"{slug}.json"
        collect_image_refs(json.loads(country_path.read_text(encoding="utf-8")), refs)

    # Reviewable Region pages need their approved images and geographic maps.
    for path in sorted((DATA_DIR / "regions").glob("*/*.json")):
        collect_image_refs(json.loads(path.read_text(encoding="utf-8")), refs)

    return refs


def prune_unreferenced_images(slugs: list[str]) -> set[str]:
    allowed = production_image_paths(slugs)
    image_root = DIST / "assets" / "images"
    if not image_root.exists():
        raise FileNotFoundError(f"Packaged image root missing: {image_root}")

    for path in sorted(image_root.rglob("*"), reverse=True):
        if path.is_file():
            relative = path.relative_to(DIST).as_posix()
            if relative not in allowed:
                path.unlink()
        elif path.is_dir():
            try:
                path.rmdir()
            except OSError:
                pass
    return allowed


def package_data(slugs: list[str]) -> None:
    target = DIST / "data"
    target.mkdir(parents=True, exist_ok=True)

    # Only browser/runtime data is shipped. Authoring-only source JSON and
    # map-generation inputs stay in the repository but never enter production.
    for name in RUNTIME_DATA_FILES:
        source = DATA_DIR / name
        if not source.exists():
            raise FileNotFoundError(f"Runtime data missing: {source}")
        if name == "atlas-destinations.json":
            write_runtime_json(source, target / source.name)
        else:
            copy_path(source, target / source.name)

    countries_target = target / "countries"
    countries_target.mkdir(parents=True, exist_ok=True)
    for slug in slugs:
        source = COUNTRY_DIR / f"{slug}.json"
        if not source.exists():
            raise FileNotFoundError(f"Reviewable country JSON missing: {source}")
        write_runtime_json(source, countries_target / source.name)


def package_country_pages(slugs: list[str]) -> None:
    for slug in slugs:
        source = ROOT / "countries" / slug
        if not (source / "index.html").exists():
            raise FileNotFoundError(f"Reviewable static country page missing: {source / 'index.html'}")
        shutil.copytree(source, DIST / "countries" / slug)


OG_SIZE = (1200, 630)
OG_DIR = "assets/og"
OG_IMAGE_META = re.compile(r'<meta\s+property="og:image"[^>]*\scontent="([^"]+)"[^>]*>')
OG_DETAIL_META = re.compile(r'\s*<meta\s+property="og:image:(?:type|width|height|secure_url)"[^>]*>')
TWITTER_IMAGE_META = re.compile(r'\s*<meta\s+name="twitter:image"[^>]*>')


def load_pillow():
    """Pillow renders the link-preview JPEGs. Cloudflare Pages installs requirements.txt;
    if a build image skipped it, install Pillow for this build and continue."""
    try:
        from PIL import Image
    except ImportError:
        import subprocess
        import sys

        subprocess.run(
            [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--quiet", "pillow>=10,<13"],
            check=True,
        )
        import importlib

        importlib.invalidate_caches()
        from PIL import Image
    return Image


def write_og_images() -> int:
    """Link previews (LINE, Slack, LinkedIn, Messenger...) often ignore WebP og:image.

    For every packaged page whose og:image is a WebP in the package, render a 1200x630
    JPEG (centre-cropped to 1.91:1) under assets/og/ and point og:image / twitter:image
    at it, with explicit type and size. Source images and on-page images are unchanged.
    """
    from urllib.parse import urlsplit

    Image = load_pillow()

    rendered: dict[str, str] = {}
    pages = 0
    for page in sorted(DIST.rglob("*.html")):
        html = page.read_text(encoding="utf-8")
        match = OG_IMAGE_META.search(html)
        if not match:
            continue
        source_url = match.group(1)
        parts = urlsplit(source_url)
        source = DIST / parts.path.lstrip("/")
        if not parts.path.endswith(".webp") or not source.is_file():
            continue
        relative = source.relative_to(DIST / "assets").with_suffix(".jpg").as_posix()
        if relative not in rendered:
            target = DIST / OG_DIR / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            with Image.open(source) as image:
                image = image.convert("RGB")
                width, height = image.size
                ratio = OG_SIZE[0] / OG_SIZE[1]
                if width / height > ratio:
                    crop_width = round(height * ratio)
                    left = (width - crop_width) // 2
                    image = image.crop((left, 0, left + crop_width, height))
                else:
                    crop_height = round(width / ratio)
                    top = (height - crop_height) // 2
                    image = image.crop((0, top, width, top + crop_height))
                image.resize(OG_SIZE, Image.Resampling.LANCZOS).save(
                    target, "JPEG", quality=84, optimize=True, progressive=True
                )
            rendered[relative] = f"{parts.scheme}://{parts.netloc}/{OG_DIR}/{relative}?v={BUILD_VERSION}"
        og_url = rendered[relative]
        html = OG_DETAIL_META.sub("", html)
        html = TWITTER_IMAGE_META.sub("", html)
        tag = match.group(0).replace(source_url, og_url)
        html = html.replace(
            match.group(0),
            tag
            + '\n  <meta property="og:image:type" content="image/jpeg">'
            + f'\n  <meta property="og:image:width" content="{OG_SIZE[0]}">'
            + f'\n  <meta property="og:image:height" content="{OG_SIZE[1]}">'
            + f'\n  <meta name="twitter:image" content="{og_url}">',
            1,
        )
        page.write_text(html, encoding="utf-8")
        pages += 1
    return pages


def write_cloudflare_headers() -> None:
    headers = """/*
  X-Content-Type-Options: nosniff
  Referrer-Policy: strict-origin-when-cross-origin
  Permissions-Policy: camera=(), microphone=(), geolocation=()

/*.html
  Cache-Control: public, max-age=0, must-revalidate

/countries/:parent/:region/
  Cache-Control: no-store

/data/*
  Cache-Control: public, max-age=0, must-revalidate

/assets/css/*
  Cache-Control: public, max-age=86400

/assets/js/*
  Cache-Control: public, max-age=86400

/assets/icons/*
  Cache-Control: public, max-age=86400

/assets/og/*
  Cache-Control: public, max-age=86400

/assets/images/top/*
  Cache-Control: public, max-age=86400

/assets/images/:country/approved/*
  Cache-Control: public, max-age=31536000, immutable

/assets/images/:country/:region/approved/*
  Cache-Control: public, max-age=31536000, immutable
"""
    (DIST / "_headers").write_text(headers, encoding="utf-8")


def assert_versioned_runtime_images(value: object, owner: str) -> None:
    if isinstance(value, str):
        if value.startswith("assets/images/") and "/approved/" in value:
            if f"v={BUILD_VERSION}" not in value:
                raise ValueError(f"Unversioned approved runtime image in {owner}: {value}")
        return
    if isinstance(value, dict):
        for item in value.values():
            assert_versioned_runtime_images(item, owner)
        return
    if isinstance(value, list):
        for item in value:
            assert_versioned_runtime_images(item, owner)


def validate_og_images() -> None:
    """Every packaged og:image must be a JPEG that exists in the package (no WebP previews)."""
    from urllib.parse import urlsplit

    problems = []
    for page in sorted(DIST.rglob("*.html")):
        match = OG_IMAGE_META.search(page.read_text(encoding="utf-8"))
        if not match:
            continue
        path = urlsplit(match.group(1)).path
        if path.endswith(".webp") or not (DIST / path.lstrip("/")).is_file():
            problems.append(f"{page.relative_to(DIST)}: {match.group(1)}")
    if problems:
        raise ValueError(f"og:image must be a packaged JPEG: {problems[:5]} ({len(problems)} page(s))")


def validate_package(slugs: list[str], allowed_images: set[str]) -> None:
    for relative in ROOT_FILES:
        if not (DIST / relative).exists():
            raise FileNotFoundError(f"Packaged root file missing: {relative}")
    for relative in STATIC_PAGE_DIRS:
        if not (DIST / relative / "index.html").exists():
            raise FileNotFoundError(f"Packaged static page missing: {relative}/index.html")
    if (DIST / "country.html").exists():
        raise ValueError("Generic draft country route must not be shipped to production")
    if (DIST / "scripts").exists() or (DIST / ".github").exists():
        raise ValueError("Authoring or CI files leaked into production package")

    allowed_data = set(RUNTIME_DATA_FILES) | {"countries"}
    unexpected_data = sorted(path.name for path in (DIST / "data").iterdir() if path.name not in allowed_data)
    if unexpected_data:
        raise ValueError(f"Unexpected production data file(s): {unexpected_data}")

    packaged_images = {
        path.relative_to(DIST).as_posix()
        for path in (DIST / "assets" / "images").rglob("*")
        if path.is_file()
    }
    if packaged_images != allowed_images:
        missing = sorted(allowed_images - packaged_images)
        unexpected = sorted(packaged_images - allowed_images)
        raise ValueError(
            f"Production image set mismatch. missing={missing}, unexpected={unexpected}"
        )

    packaged = sorted(path.stem for path in (DIST / "data" / "countries").glob("*.json"))
    if packaged != sorted(slugs):
        raise ValueError(f"Packaged country JSON mismatch: expected {sorted(slugs)}, found {packaged}")

    for registry_name in ("atlas-destinations.json",):
        payload = json.loads((DIST / "data" / registry_name).read_text(encoding="utf-8"))
        assert_versioned_runtime_images(payload, f"data/{registry_name}")
    for slug in slugs:
        payload = json.loads((DIST / "data" / "countries" / f"{slug}.json").read_text(encoding="utf-8"))
        assert_versioned_runtime_images(payload, f"data/countries/{slug}.json")
        source_payload = json.loads((COUNTRY_DIR / f"{slug}.json").read_text(encoding="utf-8"))
        hero = source_payload.get("hero", {}).get("image", "")
        if isinstance(hero, str):
            hero = resolve_source_image_ref(hero)
        if isinstance(hero, str) and hero.startswith("assets/images/") and "/approved/" in hero:
            expected = f"{hero}?v={BUILD_VERSION}"
            page = (DIST / "countries" / slug / "index.html").read_text(encoding="utf-8")
            if expected not in page:
                raise ValueError(f"Country Hero preload is not version-aligned for {slug}: {expected}")

    # The canonical Region page must reference the content-hashed CSS and JS.
    from build_region_pages import region_asset_version, region_runtime_assets
    region_version = region_asset_version()

    # Region pages are direct-URL reviews until their publication flag is true.
    for region_path in sorted((DATA_DIR / "regions").glob("*/*.json")):
        region = json.loads(region_path.read_text(encoding="utf-8"))
        parent, region_slug = region["parentSlug"], region["slug"]
        page_path = DIST / "countries" / parent / region_slug / "index.html"
        if not page_path.is_file():
            raise FileNotFoundError(f"Reviewable Region page missing: {page_path}")
        html_text = page_path.read_text(encoding="utf-8")
        for asset in region_runtime_assets():
            if f'{asset}?v={region_version}' not in html_text:
                raise ValueError(f'Region stale asset URL: {parent}/{region_slug} {asset}')
        expected_robots = "index,follow" if region.get("regionPublished") is True else "noindex,follow"
        if f'<meta name="robots" content="{expected_robots}">' not in html_text:
            raise ValueError(f"Region robots status mismatch: {parent}/{region_slug}")
        in_sitemap = f"/countries/{parent}/{region_slug}/" in (DIST / "sitemap.xml").read_text(encoding="utf-8")
        if in_sitemap != (region.get("regionPublished") is True):
            raise ValueError(f"Region sitemap publication mismatch: {parent}/{region_slug}")

    headers = (DIST / "_headers").read_text(encoding="utf-8")
    cache_rule = "/assets/images/:country/approved/*\n  Cache-Control: public, max-age=31536000, immutable"
    if cache_rule not in headers:
        raise ValueError("Approved Country image immutable cache rule missing")


def main() -> int:
    published = published_slugs()
    slugs = reviewable_slugs()
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True)

    for relative in ROOT_FILES:
        source = ROOT / relative
        if not source.exists():
            raise FileNotFoundError(f"Build output missing: {source}")
        shutil.copy2(source, DIST / relative)

    for relative in STATIC_PAGE_DIRS:
        source = ROOT / relative
        if not (source / "index.html").exists():
            raise FileNotFoundError(f"Static page missing: {source / 'index.html'}")
        copy_path(source, DIST / relative)

    copy_path(ROOT / "assets", DIST / "assets", ignore=ignore_asset_sources)
    reconstruct_manifest_assets(slugs)
    allowed_images = prune_unreferenced_images(slugs)
    package_data(slugs)
    package_country_pages(slugs)
    og_pages = write_og_images()
    write_cloudflare_headers()
    validate_package(slugs, allowed_images)
    validate_og_images()

    file_count = sum(1 for path in DIST.rglob("*") if path.is_file())
    size_bytes = sum(path.stat().st_size for path in DIST.rglob("*") if path.is_file())
    print(f"Link-preview JPEG og:image on {og_pages} page(s).")
    print(
        f"Packaged {len(slugs)} reviewable country page(s) "
        f"({len(published)} published) into dist/: "
        f"{file_count} files, {size_bytes / (1024 * 1024):.1f} MiB."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
