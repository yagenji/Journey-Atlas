#!/usr/bin/env python3
"""Build canonical sub-Country pages with the shared JOURNEY ATLAS Country layout.

Region data and approved image assets are outside the 200 canonical
Country Page count. Region pages remain noindex and undiscoverable until published.
"""
from __future__ import annotations

import html
import hashlib
import json
import math
import re
from pathlib import Path
from urllib.parse import urljoin
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / 'data' / 'regions'
TEMPLATE = ROOT / 'region.html'
ICON_IDS = frozenset(node.get('id') for node in
                     ET.parse(ROOT / 'assets/icons/atlas-icons.svg').iter()
                     if node.tag.endswith('}symbol'))


# Any Region CSS/JS edit must produce a new URL, even when the Country
# data version stays unchanged. This prevents a 24-hour stale visual/UI cache.
def region_runtime_assets() -> tuple[str, ...]:
    """Every asset region.html versions with {{ASSET_VERSION}}, so a new one is never left out."""
    template = (ROOT / 'region.html').read_text(encoding='utf-8')
    return tuple(dict.fromkeys(re.findall(r'(assets/[^"?\s]+)\?v=\{\{ASSET_VERSION\}\}', template)))


def region_asset_version() -> str:
    digest = hashlib.sha256()
    for relative in region_runtime_assets():
        digest.update(relative.encode('utf-8'))
        digest.update(b'\0')
        digest.update((ROOT / relative).read_bytes())
        digest.update(b'\0')
    return digest.hexdigest()[:16]




def region_theme_labels(parent_slug: str) -> list[str]:
    """Use the existing Country taxonomy as the source of Hero travel themes."""
    payload = json.loads((ROOT / 'data/theme-taxonomy.json').read_text(encoding='utf-8'))
    return [
        str(theme['label'])
        for theme in payload.get('themes', [])
        if parent_slug in (theme.get('examples') or []) and theme.get('label')
    ]


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def approved_image(value: str, version: str) -> str:
    if not re.fullmatch(r'assets/images/[a-z0-9/_-]+/approved/[a-z0-9_-]+\.webp', value):
        raise ValueError(f'Unsafe or non-approved image path: {value}')
    if not (ROOT / value).is_file():
        raise FileNotFoundError(value)
    return f'{esc(value)}?v={esc(version)}'


def phone_image(path: str) -> str:
    """The 1024px phone copy (scripts/build_mobile_scenes.py) when it exists, else the original."""
    phone_path = 'assets/images/top/mobile/' + path.removeprefix('assets/images/')
    return phone_path if path.startswith('assets/images/') and (ROOT / phone_path).is_file() else path


def render_image(path: str, alt: str, version: str, *, eager: bool = False, phone: bool = False) -> str:
    loading = 'eager' if eager else 'lazy'
    priority = ' fetchpriority="high"' if eager else ' fetchpriority="low"'
    img = (f'<img src="{approved_image(path, version)}" alt="{esc(alt)}" '
           f'loading="{loading}" decoding="async"{priority}>')
    # Phones get the 1024px copy from scripts/build_mobile_scenes.py when it exists.
    phone_path = phone_image(path)
    if phone and phone_path != path:
        return (f'<picture><source media="(max-width: 760px)" srcset="{approved_image(phone_path, version)}">'
                f'{img}</picture>')
    return img


def icon(name: str) -> str:
    if not re.fullmatch(r'[a-z0-9-]+', name):
        raise ValueError(f'Unsafe icon name: {name}')
    if name not in ICON_IDS:
        raise ValueError(f'Unknown atlas icon: {name}')
    return (f'<svg class="ui-icon" aria-hidden="true" viewBox="0 0 24 24">'
            f'<use href="assets/icons/atlas-icons.svg#{name}"></use></svg>')


def region_route_flag(route: dict) -> str:
    """Render a declared regional flag or the route's ordinary flag glyph.

    Regional SVGs must be explicitly supplied by data, never inferred from
    a country name. This is shared by all parent Countries.
    """
    asset = route.get('flagAsset')
    if asset:
        if not re.fullmatch(r'assets/icons/region-flags/[a-z0-9-]+\.svg', asset):
            raise ValueError('Invalid region flag asset')
        if not (ROOT / asset).is_file():
            raise FileNotFoundError(asset)
        return ('<span class="region-route-flag-wrap">'
                '<span class="region-route-flag__reference">🇮🇪</span>'
                f'<img class="region-route-flag" src="{esc(asset)}" '
                'alt="" width="21" height="21" decoding="async"></span>')
    return esc(route.get('flag', ''))

def polar_map_position(coords: dict, svg: str) -> tuple[float, float]:
    """Project WGS84 anchors onto a north-polar stereographic Region SVG.

    Parameters are stored on the SVG so each Region has its own calibrated
    geometry without an implicit UK map transform.
    """
    root = ET.fromstring(svg)
    if root.get('data-map-projection') != 'north-polar-stereographic-v1':
        raise ValueError('Not a polar Region map')
    if root.get('viewBox') != '0 0 1200 760':
        raise ValueError('Unexpected polar Region map canvas')
    lat = float(coords['latitude'])
    lon = float(coords['longitude'])
    if not (-90 < lat <= 90 and -180 <= lon <= 180):
        raise ValueError('Invalid polar map coordinates')
    center = float(root.attrib['data-central-longitude'])
    true_lat = float(root.attrib['data-true-scale-latitude'])
    radius = 6378137.0
    k = (1 + math.sin(math.radians(true_lat))) / 2
    rho = 2 * radius * k * math.tan(math.pi / 4 - math.radians(lat) / 2)
    dx = math.radians(lon - center)
    projected_x = rho * math.sin(dx)
    projected_y = -rho * math.cos(dx)
    scale = float(root.attrib['data-polar-scale'])
    x = float(root.attrib['data-polar-margin-x']) + (projected_x - float(root.attrib['data-polar-min-x'])) * scale
    y = float(root.attrib['data-polar-margin-y']) + (float(root.attrib['data-polar-max-y']) - projected_y) * scale
    if not (math.isfinite(x) and math.isfinite(y) and 0 <= x <= 1200 and 0 <= y <= 760):
        raise ValueError('Polar Region coordinates are outside the canvas')
    return x, y


def recorded_map_position(coords: dict, marker_id: str, svg: str,
                          bounds: dict | None) -> tuple[float, float] | None:
    """Validate geographic anchors and place the interactive dots on real points.

    New maps record real coordinates independently from label offsets. Retain
    the calibrated legacy Scotland projection for its existing approved map.
    """
    if 'data-map-projection="north-polar-stereographic-v1"' in svg:
        root = ET.fromstring(svg)
        node = root.find(f'.//*[@id="{marker_id}"]')
        if node is None:
            raise ValueError(f'Polar Region map is missing {marker_id}')
        lat, lon = coords['latitude'], coords['longitude']
        if any(not math.isfinite(float(node.get(key, 'nan')))
               or abs(float(node.get(key, 'nan')) - value) > .000001
               for key, value in [('data-latitude', lat), ('data-longitude', lon)]):
            raise ValueError(f'{marker_id}: polar SVG and source coordinates disagree')
        x, y = polar_map_position(coords, svg)
        if any(not math.isfinite(float(node.get(key, 'nan')))
               or abs(float(node.get(key, 'nan')) - value) > .02
               for key, value in [('data-x', x), ('data-y', y)]):
            raise ValueError(f'{marker_id}: projected marker position differs from source coordinates')
        return 100 * x / 1200, 100 * y / 760
    if 'data-map-projection="local-equirectangular-fit-v1"' not in svg:
        return None
    if not bounds:
        raise ValueError('Projected Region map requires geographic bounds')
    root = ET.fromstring(svg)
    if root.get('viewBox') != '0 0 1200 760':
        raise ValueError('Region map must use the shared 1200 by 760 canvas')
    node = root.find(f'.//*[@id="{marker_id}"]')
    if node is None:
        raise ValueError(f'Region map is missing {marker_id}')
    lat, lon = coords['latitude'], coords['longitude']
    if any(abs(float(node.get(key, 'nan')) - value) > 0.000001
           or not math.isfinite(float(node.get(key, 'nan')))
           for key, value in [('data-latitude', lat), ('data-longitude', lon)]):
        raise ValueError(f'{marker_id}: SVG and Region coordinates disagree')
    west, south, east, north = (bounds[key] for key in ('west', 'south', 'east', 'north'))
    if not (-180 <= west < east <= 180 and -90 < south < north < 90):
        raise ValueError('Invalid Region map bounds')
    cosine = math.cos(math.radians((south + north) / 2))
    scale = min(1200 / ((east - west) * cosine), 760 / (north - south))
    px = (1200 - (east - west) * cosine * scale) / 2 + (lon - west) * cosine * scale
    py = (760 - (north - south) * scale) / 2 + (north - lat) * scale
    for key, expected in [('data-x', px), ('data-y', py)]:
        recorded = float(node.get(key, 'nan'))
        if not math.isfinite(recorded) or abs(recorded - expected) > 0.01:
            raise ValueError(f'{marker_id}: SVG projection and real coordinates disagree')
    # Use the verified geographic point, never an old callout label offset.
    # The map no longer draws leader lines connecting those old offsets.
    x, y = px, py
    if not (math.isfinite(x) and math.isfinite(y) and 0 <= x <= 1200 and 0 <= y <= 760):
        raise ValueError(f'{marker_id}: map label is outside the canvas')
    return 100 * x / 1200, 100 * y / 760


def interactive_map_position(coords: dict, marker_index: int, svg: str,
                             bounds: dict | None = None) -> tuple[float, float]:
    """Calibrated placement over the approved map's numbered points.

    Check that each number embedded in the approved SVG still matches its
    source Scene coordinates. The overlay adds interaction, not geography.
    """
    recorded = recorded_map_position(coords, f'scene-marker-{marker_index}', svg, bounds)
    if recorded is not None:
        return recorded
    point = re.search(
        rf'<g id="text_{marker_index}"[^>]*>\s*<!--\s*{marker_index}\s*-->\s*<g[^>]*?'
        rf'transform="translate\(([0-9.]+) ([0-9.]+)\)',
        svg,
    )
    if point is None:
        raise ValueError(f'Approved map is missing Scene label {marker_index}')
    latitude, longitude = coords['latitude'], coords['longitude']
    mercator_y = math.log(math.tan(math.pi / 4 + math.radians(latitude) / 2))
    px = 42.04571769282578 * longitude + 588.6427115953087
    py = -2409.042178193165 * mercator_y + 3286.625337833689
    if abs(px - float(point.group(1))) > 1 or abs(py - float(point.group(2))) > 1:
        raise ValueError(f'Scene {marker_index}: approved SVG and real coordinates disagree')
    return 100 * (px + 2.7) / 864, 100 * (py - 2.8) / 547.2


def region_inset_position(pos: tuple[float, float], detail: dict, svg: str,
                          label: str) -> tuple[float, float]:
    """Move an overview position into a verified, uniformly scaled detail inset."""
    if 'data-map-inset-standard="true"' not in svg:
        raise ValueError('Region inset metadata exists without inset artwork')
    source, rect = detail['sourceRect'], detail['rect']
    # SVG uses a uniform fitted scale; the padding is symmetric in both axes.
    svg_id = detail.get('svgId', 'ni-north-coast-detail')
    node = ET.fromstring(svg).find(f'.//*[@id="{svg_id}"]')
    if node is None:
        raise ValueError('Inset artwork missing')
    scale = float(node.get('data-scale', 'nan'))
    # Remote single islands (e.g. Pitcairn on a 7-degree overview) need a
    # stronger zoom than coastal details; 40x keeps the check a sanity bound.
    if not (math.isfinite(scale) and 1 < scale <= 40):
        raise ValueError('Invalid inset magnification')
    sx = 1200 * pos[0] / 100
    sy = 760 * pos[1] / 100
    x = rect['x'] + (rect['width'] - source['width'] * scale) / 2 + (sx - source['x']) * scale
    y = rect['y'] + (rect['height'] - source['height'] * scale) / 2 + (sy - source['y']) * scale
    if not (rect['x'] <= x <= rect['x'] + rect['width']
            and rect['y'] <= y <= rect['y'] + rect['height']):
        raise ValueError(f"{label} is outside inset {detail['id']}")
    return 100 * x / 1200, 100 * y / 760


def region_scene_map_position(scene: dict, index: int, svg: str, map_data: dict) -> tuple[float, float]:
    """Keep real anchors, applying verified insets or bounded label-only offsets."""
    pos = interactive_map_position(scene['coordinates'], index, svg, map_data['bounds'])
    for detail in map_data.get('regions') or []:
        if scene['id'] not in detail.get('sceneIds', []):
            continue
        pos = region_inset_position(pos, detail, svg, f'Scene {index}')
        break
    offset = scene.get('mapOffset')
    if offset is None:
        return pos
    if not isinstance(offset, dict):
        raise ValueError('Region mapOffset must be an object')
    dx, dy = offset.get('x', 0), offset.get('y', 0)
    if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in (dx, dy)):
        raise ValueError('Region mapOffset must contain finite numbers')
    # Same percentage units and 60px maximum as the shared Country markers.
    if math.hypot(12 * dx, 7.6 * dy) > 60:
        raise ValueError('Region mapOffset exceeds 60 canvas pixels')
    x, y = pos[0] + dx, pos[1] + dy
    if not (0 <= x <= 100 and 0 <= y <= 100):
        raise ValueError('Region map label is outside the canvas')
    node = ET.fromstring(svg).find(f'.//*[@id="scene-marker-{index}"]')
    if node is None or any(
        not math.isfinite(float(node.get(key, 'nan')))
        or abs(float(node.get(key, 'nan')) - expected) > .01
        for key, expected in [('data-label-x', 12 * x), ('data-label-y', 7.6 * y)]
    ):
        raise ValueError('Region map callout and label coordinates disagree')
    return x, y


def region_hero_map_position(coords: dict, svg: str = '',
                             bounds: dict | None = None) -> tuple[float, float]:
    """Project the real Hero point using the same calibrated Scotland map transform."""
    recorded = recorded_map_position(coords, 'hero-marker', svg, bounds)
    if recorded is not None:
        return recorded
    latitude, longitude = coords['latitude'], coords['longitude']
    mercator_y = math.log(math.tan(math.pi / 4 + math.radians(latitude) / 2))
    px = 42.04571769282578 * longitude + 588.6427115953087
    py = -2409.042178193165 * mercator_y + 3286.625337833689
    return 100 * (px + 2.7) / 864, 100 * (py - 2.8) / 547.2



MAP_SOURCES = ROOT / 'data' / 'map-data-sources.json'


def region_map_credits(data: dict) -> list[str]:
    """Dataset ids the Region map is drawn from (data/map-data-sources.json regions)."""
    registry = json.loads(MAP_SOURCES.read_text(encoding='utf-8'))
    return registry.get('regions', {}).get(f'{data["parentSlug"]}/{data["slug"]}', [])


def region_osm_credit() -> str:
    """OpenStreetMap (ODbL) is credited inside the map, as on Country pages."""
    return ('<a class="map-osm-credit" href="https://www.openstreetmap.org/copyright" '
            'target="_blank" rel="noopener noreferrer">© OpenStreetMap contributors</a>')


def region_capital_label_style(capital: dict) -> str:
    """Mirror app.js renderCapitalMarker label offsets (clamped to ±80px)."""
    offset = capital.get('labelOffset') or {}
    rules = []
    x, y = offset.get('x'), offset.get('y')
    if isinstance(x, (int, float)) and x:
        x = max(-80, min(80, x))
        rules.append(f'margin-right:{-x}px' if capital.get('labelPosition') == 'left' else f'margin-left:{x}px')
    if isinstance(y, (int, float)) and y:
        rules.append(f'margin-top:{max(-80, min(80, y))}px')
    return f' style="{";".join(rules)}"' if rules else ''


def region_map_seats(data: dict) -> list[dict]:
    """Places with an official role shown on the map: the capital, or the
    seats of the regional institutions when a Region has no single capital."""
    if data.get('capital'):
        return [data['capital']]
    return list(data.get('officialSeats') or [])


def region_seat_legend(data: dict) -> str:
    if data.get('capital'):
        return data['capital'].get('labelJa', '首都')
    return data.get('officialSeatsLegendJa', '政府・議会などの所在地')


def region_seat_inset(seat: dict, data: dict) -> dict | None:
    """The detail inset a capital/seat is drawn in (insetId), or None for the overview."""
    inset_id = seat.get('insetId')
    if not inset_id:
        return None
    for detail in data['map'].get('regions') or []:
        if detail.get('id') == inset_id:
            return detail
    raise ValueError(f'Unknown capital/seat insetId: {inset_id}')


def region_seat_position(seat: dict, data: dict, svg: str) -> tuple[float, float]:
    detail = region_seat_inset(seat, data)
    if detail is None:
        return region_display_marker_position(seat, 'capital', svg, data['map']['bounds'])
    if seat.get('mapOffset') is not None:
        raise ValueError('Inset capital/seat markers use labelOffset, not mapOffset')
    pos = region_capital_map_position(seat['coordinates'], data['map']['bounds'], svg)
    return region_inset_position(pos, detail, svg, seat['nameJa'])


def region_seat_html(seat: dict, left: float, top: float) -> str:
    role = seat.get('roleJa') or seat.get('labelJa') or '首都'
    return ('<div class="map-capital-marker region-map-capital" role="img" '
            f'aria-label="{esc(role)}：{esc(seat["nameJa"])}" '
            f'style="left:{left:.5f}%;top:{top:.5f}%" '
            f'data-label-position="{esc(seat.get("labelPosition", "right"))}">'
            '<i aria-hidden="true"></i>'
            f'<span{region_capital_label_style(seat)}>{esc(seat["nameJa"])}</span></div>')


def region_seat_marker(seat: dict, data: dict, svg: str) -> str:
    x, y = region_seat_position(seat, data, svg)
    return region_seat_html(seat, x, y)


def region_capital_map_position(coords: dict, bounds: dict, svg: str = '') -> tuple[float, float]:
    """Project the verified capital coordinates onto the main regional map."""
    if 'data-map-projection="north-polar-stereographic-v1"' in svg:
        x, y = polar_map_position(coords, svg)
        return 100 * x / 1200, 100 * y / 760
    west, south, east, north = (bounds[key] for key in ('west', 'south', 'east', 'north'))
    lat, lon = coords['latitude'], coords['longitude']
    if not (west <= lon <= east and south <= lat <= north):
        raise ValueError('Region capital coordinates are outside map bounds')
    cosine = math.cos(math.radians((south + north) / 2))
    scale = min(1200 / ((east - west) * cosine), 760 / (north - south))
    x = (1200 - (east - west) * cosine * scale) / 2 + (lon - west) * cosine * scale
    y = (760 - (north - south) * scale) / 2 + (north - lat) * scale
    return 100 * x / 1200, 100 * y / 760


def region_display_marker_position(item: dict, marker_type: str, svg: str,
                                   bounds: dict) -> tuple[float, float]:
    """Separate a geographic anchor from an optional visual-only map label offset.

    Offsets use the existing shared Country percent units, limited to 60 canvas
    pixels, with the verified real anchor retained in the Region SVG metadata.
    """
    coords = item['coordinates']
    if marker_type == 'hero':
        position = region_hero_map_position(coords, svg, bounds)
    elif marker_type == 'capital':
        position = region_capital_map_position(coords, bounds, svg)
    else:
        raise ValueError('Unsupported Region marker type')
    offset = item.get('mapOffset')
    if offset is None:
        return position
    if not isinstance(offset, dict):
        raise ValueError('Region marker mapOffset must be an object')
    dx, dy = offset.get('x', 0), offset.get('y', 0)
    if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in (dx, dy)):
        raise ValueError('Region marker mapOffset must contain finite numbers')
    if math.hypot(12 * dx, 7.6 * dy) > 60:
        raise ValueError('Region marker mapOffset exceeds 60 canvas pixels')
    x, y = position[0] + dx, position[1] + dy
    if not (0 <= x <= 100 and 0 <= y <= 100):
        raise ValueError('Region marker label is outside the canvas')
    node = ET.fromstring(svg).find(f'.//*[@id="{marker_type}-marker"]')
    if node is None or any(
        not math.isfinite(float(node.get(key, 'nan')))
        or abs(float(node.get(key, 'nan')) - expected) > .015
        for key, expected in [('data-label-x', 12 * x), ('data-label-y', 7.6 * y)]
    ):
        raise ValueError('Region marker offset and SVG label coordinates disagree')
    return x, y


def mobile_region_detail(data: dict, svg: str, map_version: str) -> str:
    """Readable insets on narrow screens, preserving every verified island group."""
    details = data.get('map', {}).get('regions') or []
    if not details:
        return ''
    pieces = []
    for detail in details:
        rect = detail['rect']
        scene_ids = set(detail['sceneIds'])
        pieces.extend([
            f'<div class="region-map-detail-mobile" role="group" data-region-inset="{esc(detail.get("id", ""))}" '
            f'style="aspect-ratio:{rect["width"]}/{rect["height"]}" '
            f'aria-label="{esc(detail.get("label", "拡大図"))}の別枠拡大図：景色の地点番号">',
            f'<img class="region-map-detail-base" src="{esc(data["map"]["svg"])}?v={map_version}" '
            f'style="width:{120000 / rect["width"]:.8f}%;transform:translate(-{rect["x"] / 12:.8f}%,-{rect["y"] / 7.6:.8f}%)" '
            'alt="" aria-hidden="true" loading="eager" decoding="async">'
        ])
        for index, scene in enumerate(data['scenes'], 1):
            if scene['id'] not in scene_ids:
                continue
            x, y = region_scene_map_position(scene, index, svg, data['map'])
            left = 100 * (12 * x - rect['x']) / rect['width']
            top = 100 * (7.6 * y - rect['y']) / rect['height']
            pieces.append(
                '<button type="button" class="region-map-hit map-marker" '
                f'data-scene="{esc(scene["id"])}" '
                f'style="left:{left:.5f}%;top:{top:.5f}%" '
                f'aria-label="{index} {esc(scene["name"])}を選択" aria-pressed="false">'
                f'<b aria-hidden="true">{index}</b></button>'
            )
        for seat in region_map_seats(data):
            if seat.get('insetId') != detail.get('id'):
                continue
            x, y = region_seat_position(seat, data, svg)
            pieces.append(region_seat_html(
                seat, 100 * (12 * x - rect['x']) / rect['width'],
                100 * (7.6 * y - rect['y']) / rect['height']))
        pieces.append('</div>')
    return ''.join(pieces)

def render_region_detail_gallery(data: dict, version: str) -> str:
    """Show one Region map at a time: geographic overview or a selected island group."""
    details = (data.get('map') or {}).get('detailMaps') or []
    if not details:
        return ''
    if not isinstance(details, list) or len(details) > 5:
        raise ValueError('Region map detailMaps must contain at most five options')
    parent, slug = data['parentSlug'], data['slug']
    prefix = f'assets/images/{parent}/{slug}/'
    scene_names = {scene['id']: scene['name'] for scene in data['scenes']}
    output = [
        '<div class="region-map-switcher" role="group" aria-label="地図の表示範囲">',
        '<button class="region-map-switcher__button is-active" type="button" '
        'data-region-map-view="overview" aria-pressed="true">全域</button>',
    ]
    captions = [
        '<div class="region-map-switcher__captions" aria-live="polite">',
        '<p data-region-map-caption="overview">各島嶼群の位置関係は実際の緯度・経度に基づきます。'
        '拡大図は別縮尺で表示します。</p>',
    ]
    for index, detail in enumerate(details, 1):
        if not isinstance(detail, dict):
            raise ValueError('Invalid Region detail map')
        asset = detail.get('svg', '')
        if not (isinstance(asset, str) and asset.startswith(prefix)
                and re.fullmatch(r'assets/images/[a-z0-9-]+/[a-z0-9-]+/map-[a-z0-9-]+-detail\.svg', asset)
                and (ROOT / asset).is_file()):
            raise ValueError(f'Unsafe or missing Region detail map: {asset}')
        scene_ids = detail.get('sceneIds') or []
        if not isinstance(scene_ids, list) or not scene_ids or any(
                not isinstance(sid, str) or sid not in scene_names for sid in scene_ids):
            raise ValueError('Region detail map Scene IDs must refer to existing Scenes')
        label = esc(detail['label'])
        view = f'group-{index}'
        output.append(
            f'<button class="region-map-switcher__button" type="button" '
            f'data-region-map-view="{view}" data-region-map-src="{esc(asset)}?v={esc(version)}" '
            f'data-region-map-label="{label}" aria-pressed="false">{label}</button>'
        )
        captions.append(
            f'<p data-region-map-caption="{view}" hidden><strong>{label}</strong>を拡大表示中。'
            '全域図とは縮尺が異なります。景色：'
            + ' / '.join(f'<a href="#scene-{esc(sid)}">{esc(scene_names[sid])}</a>'
                         for sid in scene_ids)
            + '</p>'
        )
    return ''.join(output + ['</div>'] + captions + ['</div>'])



def render_region(data: dict, *, site_url: str, version: str) -> tuple[str, str, bool]:
    parent, slug = data['parentSlug'], data['slug']
    if not all(re.fullmatch(r'[a-z0-9-]+', value) for value in (parent, slug)):
        raise ValueError('Unsafe region/parent slug')
    if not (ROOT / 'data' / 'countries' / f'{parent}.json').is_file():
        raise ValueError(f'Region parent Country is missing: {parent}')
    if data['schemaVersion'] != 1 or len(data['scenes']) != 8 or len(data['taste']['items']) != 4:
        raise ValueError('Region requires schemaVersion=1, exactly 8 Scenes and 4 Taste')
    if len({s['id'] for s in data['scenes']}) != 8:
        raise ValueError('Duplicate Scene identifiers')
    for item in [data['hero'], *data['scenes']]:
        coords = item['coordinates']
        if not (-90 <= coords['latitude'] <= 90 and -180 <= coords['longitude'] <= 180):
            raise ValueError(f'Invalid coordinates: {item}')
    for item in [data['hero'], *data['scenes'], *data['taste']['items']]:
        approved_image(item['image'], version)
    if not (ROOT / data['map']['svg']).is_file():
        raise FileNotFoundError(data['map']['svg'])

    map_svg_text = (ROOT / data['map']['svg']).read_text(encoding='utf-8')
    map_version = hashlib.sha256(map_svg_text.encode('utf-8')).hexdigest()[:16]
    title = f"{data['nameJa']} | {data['nameEn']} — JOURNEY ATLAS"
    canonical = urljoin(site_url, f'countries/{parent}/{slug}/')
    published = data.get('regionPublished') is True
    hero = data['hero']
    # Use the existing Country title sizing, including its tablet breakpoint.
    title_length = len(re.sub(r'\s+', '', data['nameEn'].strip()))
    title_classes = 'hero-title--long' if title_length >= 12 else ''
    if title_length >= 18:
        title_classes += ' hero-title--very-long'
    result: list[str] = []

    # Hero uses the exact shared Country section hierarchy and typography.
    result.append('<article class="country-page region-country-page">')
    result.append('<section class="hero" aria-labelledby="region-title">'
        '<div class="hero-art media-slot has-image" role="img" '
        f'aria-label="表紙の景色：{esc(hero["name"])}">'
        + render_image(hero['image'], f'{hero["name"]}を描いた景観イメージ', version, eager=True, phone=True)
        + '</div><div class="hero-copy page-shell">'
        f'<p class="region">{esc(data["region"])}</p>'
        f'<h1 id="region-title" class="{title_classes}">{esc(data["nameEn"])}</h1>'
        f'<p class="country-ja">{esc(data["nameJa"])}</p>'
        f'<p class="hero-lead">{esc(hero["lead"])}</p>'
        '<div class="country-theme-context" id="country-theme-context">'
        '<span class="country-theme-context__label">TRAVEL THEMES</span>'
        '<div class="country-theme-context__list" id="country-theme-list">'
        + ''.join(f'<span class="country-theme-chip">{esc(label)}</span>'
                  for label in (data.get('travelThemes') or region_theme_labels(parent)))
        + '</div></div></div></section>')
    result.append('<aside class="hero-caption" id="hero-caption" aria-label="表紙の景色" '
        f'data-scene-types="{esc(",".join(hero.get("sceneTypes", [])))}" '
        f'data-scene-lat="{esc(str((hero.get("coordinates") or {}).get("latitude", "")))}">'
        '<div class="hero-caption__inner page-shell">'
        '<div class="hero-caption__body">'
        f'<p class="hero-caption__name">{esc(hero["name"])}</p>'
        f'<p class="hero-caption__local">{esc(hero["location"])}</p>'
        f'<p class="hero-caption__text">{esc(hero["description"])}</p>'
        '</div></div></aside>')
    result.append('<div class="atlas-body page-shell">')

    facts_icons = {
        '地域': 'globe', '位置づけ': 'globe', '首都': 'landmark', '首府': 'landmark',
        '人口': 'users', '面積': 'map', '言語': 'language', '公用語': 'language',
        '主な宗教': 'culture', '宗教': 'culture', '通貨': 'coin',
    }
    facts = ''.join('<div>' + icon(facts_icons.get(item['label'], 'info'))
        + f'<dt>{esc(item["label"])}</dt><dd>{esc(item["value"])}</dd></div>'
        for item in data['profile'])
    result.append('<section class="country-facts-strip" aria-labelledby="region-facts-title">'
        '<div class="country-facts-strip__head"><span class="section-kicker-en">REGION PROFILE</span>'
        '<h2 id="region-facts-title">基本情報</h2></div>'
        f'<dl class="fact-list">{facts}</dl></section>')

    history = data.get('historyContext') or {}
    if history.get('text'):
        result.append('<section class="region-history" aria-labelledby="region-history-title">'
            '<div class="country-facts-strip__head region-history__head"><span class="section-kicker-en">REGION &amp; COUNTRY</span>'
            '<h2 id="region-history-title">この地域の位置づけ</h2></div>'
            f'<p>{esc(history["text"])}</p></section>')

    # Distinctive numbers use the existing shared Signature Facts band.
    signature = data.get('signatureFacts', [])
    if signature:
        result.append('<section class="signature-facts" aria-labelledby="region-signature-title">'
            '<div class="signature-facts__head"><span class="section-kicker-en">SIGNATURE FACTS</span>'
            '<h2 id="region-signature-title">この地域を知る数字</h2></div>'
            '<div class="signature-facts__grid">')
        for item in signature:
            result.append('<article><div class="signature-fact__label">'
                + icon(item.get('icon', 'spark'))
                + f'<span>{esc(item["label"])}</span></div>'
                f'<strong>{esc(item["value"])}</strong><p>{esc(item["note"])}</p></article>')
        result.append('</div></section>')

    # Standard Country map-left / eight-Scene-right panel and card formatting.
    result.append('<section class="atlas-panel" aria-labelledby="region-scenery-title">'
        '<div class="map-column"><div class="panel-title-wrap"><div class="panel-title-copy">'
        '<span class="section-kicker-en">TRAVEL MAP</span>'
        '<h2 class="panel-title">旅の地図</h2></div></div>'
        + render_region_detail_gallery(data, map_version)
        + ('<div class="map-frame" data-single-map-mobile="true">' if data['map'].get('singleMapMobile') else '<div class="map-frame">')
        + '<div class="map-art has-map" id="country-map-art" '
        f'role="group" aria-label="{esc(data["nameJa"])}の景色の地図">'
        f'<img class="map-base" src="{esc(data["map"]["svg"])}?v={map_version}" '
        f'alt="{esc(data["nameJa"])}の実海岸線と島々を描いた地図" '
        'loading="lazy" decoding="async">'
        '<div class="region-map-hits" id="region-map-hits">'
        + ''.join(
            '<button type="button" class="region-map-hit map-marker" '
            f'data-scene="{esc(scene["id"])}" '
            f'data-map-inset="{str(any(scene["id"] in inset.get("sceneIds", []) for inset in data["map"].get("regions", []))).lower()}" '
            f'style="left:{region_scene_map_position(scene, index, map_svg_text, data["map"])[0]:.5f}%;'
            f'top:{region_scene_map_position(scene, index, map_svg_text, data["map"])[1]:.5f}%" '
            f'aria-label="{index} {esc(scene["name"])}を選択" aria-pressed="false">'
            f'<b aria-hidden="true">{index}</b></button>'
            for index, scene in enumerate(data['scenes'], 1)
        )
        + '</div>'
        + f'<div class="map-hero-marker region-map-hero" aria-hidden="true" '
          f'style="left:{region_display_marker_position(hero, "hero", map_svg_text, data["map"]["bounds"])[0]:.5f}%;'
          f'top:{region_display_marker_position(hero, "hero", map_svg_text, data["map"]["bounds"])[1]:.5f}%"><span></span></div>'
        + ''.join(region_seat_marker(seat, data, map_svg_text) for seat in region_map_seats(data))
        + (region_osm_credit() if 'osm' in region_map_credits(data) else '')
        + '</div>'
        + ('' if data['map'].get('singleMapMobile') else mobile_region_detail(data, map_svg_text, map_version))
        + '</div>'
        + '<div class="map-legend map-legend--below" aria-label="地図記号の説明">'
        '<span><i class="map-legend__scene" aria-hidden="true">1</i>景色の番号</span>'
        '<span><i class="map-legend__hero" aria-hidden="true"></i>上部の代表画像（Hero）の場所</span>'
        + ('<span class="map-legend__capital-item"><i class="map-legend__capital" aria-hidden="true"></i>'
           f'{esc(region_seat_legend(data))}</span>'
           if region_map_seats(data) else '')
        + '</div>'
        + (f'<p class="map-inset-note">{esc(data["map"]["insetNote"])}</p>'
           if data["map"].get("insetNote") else '')
        + '<div class="encounter-strip"><span class="section-kicker-en">ENCOUNTERS</span>'
        f'<h3>{esc(data["nameJa"])}で出会えるもの</h3><div class="encounter-list">'
        + ''.join('<article>' + icon(item.get('icon', 'compass')) + f'<b>{esc(item["title"])}</b></article>'
                  for item in data.get('encounters', []))
        + '</div></div>'
        '</div><div class="scenes-column">'
        '<div class="scenes-heading"><div class="scenes-title-wrap">'
        '<span class="section-kicker-en">SCENERY</span>'
        '<h2 id="region-scenery-title">この地域で見たい景色 <b>8</b>選</h2>'
        '</div><p class="scenes-intro">実在する場所を題材に制作した景観イメージです。現地写真ではありません。</p></div>'
        '<div class="scene-grid" id="scene-cards">')
    for i, scene in enumerate(data['scenes'], 1):
        number = str(i)
        result.append(f'<article class="scene-card region-scene" data-scene="{esc(scene["id"])}" '
            f'data-scene-types="{esc(",".join(scene.get("sceneTypes", [])))}" '
            f'data-scene-lat="{esc(str((scene.get("coordinates") or {}).get("latitude", "")))}" '
            f'id="scene-{esc(scene["id"])}" role="button" tabindex="0" aria-pressed="false" '
            f'aria-label="{number} {esc(scene["name"])}を選択">'
            '<div class="scene-image media-slot" role="img" '
            f'aria-label="景色 {number}：{esc(scene["name"])}">'
            + render_image(scene['image'], f'{scene["name"]}の景観イメージ', version, phone=True)
            + f'<b aria-hidden="true">{number}</b></div>'
            f'<div class="scene-copy"><strong>{number}</strong><div>'
            f'<h3>{esc(scene["name"])}</h3><small>{esc(scene["nameLocal"])}</small>'
            f'<p>{esc(scene["description"])}</p></div></div></article>')
    result.append('</div></div></section>')

    result.append('<section class="atlas-extras" aria-labelledby="region-culture-title">'
        '<div class="atlas-extras__head"><div>'
        '<p class="atlas-extras__kicker">BEYOND THE SCENERY</p>'
        '<h2 id="region-culture-title">景色の向こうへ</h2></div>'
        '<p class="atlas-extras__intro">景色だけでは見えない、この地域の暮らしや文化、歴史の輪郭をたどる。</p></div>'
        '<div class="atlas-extras__grid">')
    for item in data['culture']:
        result.append('<article class="atlas-extra"><span class="atlas-extra__theme">'
            + icon(item.get('icon', 'culture'))
            + f'{esc(item.get("themeEn", "CULTURE"))} / {esc(item.get("themeJa", "文化"))}</span>'
            f'<h3>{esc(item["title"])}</h3><p>{esc(item["text"])}</p>'
            + ('<ul>' + ''.join(f'<li>{esc(point)}</li>' for point in item.get('points', [])) + '</ul>'
               if item.get('points') else '')
            + '</article>')
    result.append('</div></section>')

    result.append('<section class="taste-section" aria-labelledby="region-taste-title">'
        f'<div class="taste-section__head"><div><span class="section-kicker-en">TASTE OF {esc(data["nameEn"])}</span>'
        f'<h2 id="region-taste-title">{esc(data["taste"]["title"])}</h2>'
        + (f'<p class="taste-section__intro">{esc(data["taste"]["intro"])}</p>' if data['taste'].get('intro') else '')
        + '</div></div>'
        '<div class="taste-grid">')
    for item in data['taste']['items']:
        # 800px copy from scripts/build_taste_thumbs.py when it exists.
        thumb = 'assets/images/top/taste/' + item['image'].removeprefix('assets/images/')
        taste_image = thumb if (ROOT / thumb).is_file() else item['image']
        result.append('<article class="taste-card region-taste"><div class="taste-card__image media-slot">'
            + render_image(taste_image, f'{item["name"]}の料理イメージ', version)
            .replace('<img ', '<img class="taste-card__img" ', 1)
            + '</div><div class="taste-card__copy">'
            f'<h3>{esc(item["name"])}</h3><small>{esc(item["nameLocal"])}</small>'
            f'<p>{esc(item["text"])}</p></div></article>')
    result.append('</div></section>')

    # 旅のひとこと: the same section as Country pages (assets/js/app.js renderPhrases).
    phrases = data.get('phrases') or {}
    if phrases.get('language') and phrases.get('items'):
        lang = esc(phrases.get('lang', ''))
        result.append('<section class="phrases-section" aria-labelledby="region-phrases-title">'
            '<div class="phrases-section__head"><div><span class="section-kicker-en">WORDS</span>'
            '<h2 id="region-phrases-title">旅のひとこと</h2></div>'
            f'<p class="phrases-section__intro">{esc(phrases["language"])}で。{esc(phrases.get("note", ""))}</p></div>'
            f'<div class="phrases-grid" data-count="{len(phrases["items"])}">')
        for item in phrases['items']:
            rtl = ' dir="rtl"' if any('\u0590' <= ch <= '\u08ff' for ch in item.get('local', '')) else ''
            result.append('<article class="phrase-card">'
                f'<h3>{esc(item["ja"])}</h3><p class="phrase-card__local" lang="{lang}"{rtl}>{esc(item["local"])}</p>'
                f'<p class="phrase-card__reading">{esc(item["reading"])}</p>'
                + (f'<p class="phrase-card__note">{esc(item["note"])}</p>' if item.get('note') else '')
                + '</article>')
        result.append('</div></section>')

    trivia = data.get('travelTrivia', [])
    if trivia:
        result.append('<section class="travel-trivia" aria-labelledby="region-trivia-title">'
            '<div class="travel-trivia__head"><div>'
            '<span class="travel-trivia__kicker">TRAVEL TRIVIA</span>'
            '<h2 id="region-trivia-title">知っていると旅が少し楽しくなること</h2></div>'
            '<p class="travel-trivia__intro">現地で見つけたり、試したり、人に話したくなる小さな知識を集めた。</p></div>'
            '<div class="travel-trivia__grid">')
        for item in trivia:
            result.append('<article class="travel-trivia__item"><div class="travel-trivia__meta">'
                + icon(item.get('icon', 'spark'))
                + f'<span>{esc(item["categoryEn"])} / {esc(item["categoryJa"])}</span></div>'
                f'<h3>{esc(item["title"])}</h3><p>{esc(item["text"])}</p></article>')
        result.append('</div></section>')

    result.append('<section class="travel-guidance" aria-label="旅のヒント">'
        '<section class="travel-guidance__block" aria-labelledby="region-for-whom-title">'
        '<span class="section-kicker-en">FOR WHOM</span>'
        '<h2 id="region-for-whom-title">こんな人に</h2><div class="persona-list">')
    for item in data['forWhom']:
        result.append('<article>' + icon('traveler')
            + f'<div><h3>{esc(item["title"])}</h3><p>{esc(item["text"])}</p></div></article>')
    result.append('</div></section><section class="travel-guidance__block" '
        'aria-labelledby="region-travel-notes-title">'
        '<span class="section-kicker-en">TRAVEL NOTES</span>'
        '<h2 id="region-travel-notes-title">知っておきたいこと</h2><div class="tip-list">')
    for item in data['notes']:
        result.append('<article>' + icon('note')
            + f'<div><h3>{esc(item["title"])}</h3><p>{esc(item["text"])}</p></div></article>')
    result.append('</div></section></section>')

    result.append('<section class="travel-planning" aria-labelledby="region-when-title">'
        '<div class="travel-planning__head"><span class="section-kicker-en">WHEN TO GO</span>'
        '<h2 id="region-when-title">旅するなら</h2></div>'
        '<div class="travel-planning__content">')
    travel_scale = data.get('travelScale', {})
    if travel_scale.get('items'):
        result.append('<section class="travel-scale travel-planning__block travel-planning__block--days" '
            'aria-labelledby="region-days-title"><div class="travel-scale__head"><span class="travel-planning__label">DURATION</span>'
            f'<h3 id="region-days-title">{esc(travel_scale.get("title", "旅の目安日程"))}</h3>'
            f'<p>{esc(travel_scale.get("intro", ""))}</p></div><div class="travel-scale__grid">')
        for item in travel_scale['items']:
            result.append('<article class="travel-scale__item"><span class="travel-scale__icon">'
                + icon(item.get('icon', 'calendar')) + '</span><div>'
                f'<strong>{esc(item["duration"])}</strong><h4>{esc(item["title"])}</h4>'
                f'<p>{esc(item["text"])}</p></div></article>')
        result.append('</div></section>')
    result.append('<section class="travel-planning__block travel-planning__block--season" '
        'aria-labelledby="region-season-title"><span class="travel-planning__label">SEASON</span>'
        '<h3 id="region-season-title">季節</h3>')
    windows = data.get('bestSeason', {}).get('windows', [])
    if windows:
        result.append('<div class="season-best"><span class="season-best__tag">おすすめの時期</span>'
            '<dl>' + ''.join(f'<div><dt>{esc(w["label"])}</dt><dd>{esc(w["reason"])}</dd></div>'
                             for w in windows) + '</dl></div>')
    result.append('<div class="season-list">')
    for item in data['seasons']:
        result.append('<article style="--season-color:' + esc(item.get('color', '#73966f')) + '">'
            + icon(item.get('icon', 'calendar'))
            + f'<div><b>{esc(item["months"])}</b><p>{esc(item["text"])}</p></div></article>')
    result.append('</div></section>')
    transport = data.get('transport') or {}
    if transport:
        result.append('<section class="travel-planning__block travel-planning__block--transport" '
            'aria-labelledby="region-transport-title">'
            '<span class="travel-planning__label">TRANSPORT</span>'
            '<h3 id="region-transport-title">移動</h3><div class="transport">'
            '<span class="transport-icon">' + icon(transport.get('icon', 'road')) + '</span>'
            '<div><small>移動</small>'
            f'<h4>{esc(transport["title"])}</h4><p>{esc(transport["text"])}</p></div></div></section>')
    result.append('</div></section>')


    if data.get('nextRoutes'):
        result.append('<section class="next-routes-section" aria-labelledby="region-routes-title">'
            '<div class="next-routes__head"><div>'
            '<span class="section-kicker-en">NEXT ROUTES</span>'
            '<h2 id="region-routes-title">隣国・隣の地域へ旅をつなぐ</h2></div>'
            f'<p>{esc(data.get("nextRoutesIntro", "隣国や近隣地域へ続く旅の方向。移動手段や出入境条件は出発前に確認を。"))}</p>'
            '</div><div class="next-routes__grid">')
        for route in data['nextRoutes']:
            result.append('<article class="next-route-card"><div class="next-route-card__country">'
                f'<span class="next-route-card__flag" aria-hidden="true">{region_route_flag(route)}</span><div>'
                f'<strong>{esc(route["countryEn"])}</strong>'
                f'<small>{esc(route["countryJa"])}</small></div></div>'
                f'<p class="next-route-card__path">{esc(route["path"])}</p>'
                f'<p class="next-route-card__description">{esc(route["description"])}</p></article>')
        result.append('</div></section>')

    # Match the shared Country journey footer: recommendations and wish side by side.
    related = data.get('relatedCountries') or []
    result.append('<section class="journey-footer region-journey-footer" aria-labelledby="region-related-title">')
    if related:
        result.append('<div class="related-wrap region-related">'
            '<span class="section-kicker-en">NEXT DESTINATIONS</span>'
            f'<h2 id="region-related-title">{esc(data["nameJa"])}が気になったら</h2>'
            '<div class="related-grid">')
        for item in related:
            href = item.get('href', '')
            if not re.fullmatch(r'countries/[a-z0-9-]+/', href):
                raise ValueError(f'Unsafe related Country URL: {href}')
            result.append(f'<a class="related-card is-open" href="{esc(href)}" '
                f'aria-label="{esc(item["nameJa"])}のJOURNEY ATLASを見る">'
                '<div class="related-country">'
                f'<span class="related-flag" aria-hidden="true">{esc(item.get("flag","◌"))}</span>'
                '<div class="related-copy">'
                f'<h3>{esc(item["nameEn"])}</h3><b>{esc(item["nameJa"])}</b>'
                f'<p>{esc(item.get("reason","国ページを見る"))}</p>'
                '<small class="related-status">EXPLORE →</small></div></div></a>')
        result.append('</div></div>')
    result.append('<div class="wish-wrap region-wish-wrap">'
        '<button class="wish-button" id="region-wish-button" type="button" aria-pressed="false">'
        '<span class="wish-icon" aria-hidden="true">♡</span>'
        '<strong>この地域に行きたい</strong>'
        '<small>このブラウザに保存します</small></button>'
        '<button class="wish-button visited-button" id="region-visited-button" type="button" aria-pressed="false">'
        '<span class="wish-icon" aria-hidden="true">○</span>'
        '<strong>この地域に行った</strong>'
        '<small>訪問の記録を残す</small></button>'
        '<p class="wish-status" id="region-wish-status" role="status"></p>'
        '</div></section>')

    # Two quiet paths: parent Country and next constituent Region.
    # An unpublished/missing Region is explicitly unavailable, never a dead link.
    parent_ja = data['parentNameJa']
    parent_en = data.get('parentNameEn', parent.replace('-', ' ').upper())
    parent_return_description = data.get('parentReturnDescription', '国ページの景色を見る')
    result.append(f'<nav class="region-return" aria-label="{esc(parent_ja)}の地域ナビゲーション">'
        f'<a href="countries/{esc(parent)}/" class="region-return__link">'
        '<span class="region-return__arrow" aria-hidden="true">←</span>'
        f'<span class="region-return__copy"><small>BACK TO {esc(parent_en)}</small>'
        f'<strong>{esc(parent_ja)}に戻る</strong>'
        f'<span>{esc(parent_return_description)}</span></span>'
        '</a>')
    next_region = data.get('nextRegion')
    if next_region:
        next_slug = next_region.get('slug', '')
        if not re.fullmatch(r'[a-z0-9-]+', next_slug) or next_slug == slug:
            raise ValueError('Invalid next Region slug')
        next_path = DATA_ROOT / parent / f'{next_slug}.json'
        next_published = False
        if next_path.is_file():
            next_data = json.loads(next_path.read_text(encoding='utf-8'))
            next_published = (
                next_data.get('regionPublished') is True
                and next_data.get('parentSlug') == parent
                and next_data.get('slug') == next_slug
            )
        next_name = esc(next_region['nameJa'])
        if next_published:
            result.append(
                f'<a class="region-return__link region-return__link--next" '
                f'href="countries/{esc(parent)}/{esc(next_slug)}/">'
                '<span class="region-return__copy"><small>NEXT REGION</small>'
                f'<strong>{next_name}へ</strong>'
                '<span>次の地域の景色を見る</span></span>'
                '<span class="region-return__arrow" aria-hidden="true">→</span></a>'
            )
        else:
            result.append(
                '<div class="region-return__link region-return__link--pending" '
                f'aria-label="次の地域：{next_name}。詳細ページは準備中">'
                '<span class="region-return__copy"><small>NEXT REGION</small>'
                f'<strong>{next_name}</strong>'
                '<span>詳細ページは準備中</span></span>'
                '<span class="region-return__pending" aria-hidden="true">COMING SOON</span>'
                '</div>'
            )
    result.append('</nav>')
    result.append('</div></article>')

    page = TEMPLATE.read_text(encoding='utf-8')
    replacements = {
        '{{ROBOTS}}': 'index,follow' if published else 'noindex,follow',
        '{{DESCRIPTION}}': esc(data['seo']['description']),
        '{{CANONICAL}}': esc(canonical),
        '{{TITLE}}': esc(title),
        '{{OG_IMAGE}}': esc(urljoin(site_url, f'{hero["image"]}?v={version}')),
        '{{HERO_PHONE_IMAGE}}': esc(urljoin(site_url, f'{phone_image(hero["image"])}?v={version}')),
        '{{ASSET_VERSION}}': esc(region_asset_version()),
        '{{CONTENT}}': '\n'.join(result),
    }
    for token, value in replacements.items():
        if token not in page:
            raise ValueError(f'Region HTML template field missing: {token}')
        page = page.replace(token, value)
    if '{{' in page or '}}' in page:
        raise ValueError('Unreplaced template tokens')
    return page, canonical, published


def generate_region_pages(*, site_url: str, version: str,
                          parents: set[str] | None = None) -> list[str]:
    published_urls: list[str] = []
    for path in sorted(DATA_ROOT.glob('*/*.json')):
        data = json.loads(path.read_text(encoding='utf-8'))
        if parents is not None and data['parentSlug'] not in parents:
            continue
        page, canonical, published = render_region(data, site_url=site_url, version=version)
        output = ROOT / 'countries' / data['parentSlug'] / data['slug'] / 'index.html'
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(page, encoding='utf-8')
        if published:
            published_urls.append(canonical)
    return published_urls


if __name__ == '__main__':
    for url in generate_region_pages(site_url='https://atlas.yagenji.com/', version='local'):
        print('Published:', url)
    print('Built reviewable Region pages')
