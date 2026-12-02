const app = document.querySelector('#app');
const countryTemplate = document.querySelector('#country-template');
const embeddedSlug = document.documentElement.dataset.country;
const querySlug = new URLSearchParams(window.location.search).get('country');
const slug = embeddedSlug || querySlug || 'iceland';
const safeSlug = /^[a-z0-9-]+$/.test(slug) ? slug : 'iceland';
const DATA_VERSION = '6259b70cff88f1d6';
const ICON_SPRITE = 'assets/icons/atlas-icons.svg';
const SITE_ORIGIN = 'https://atlas.yagenji.com/';
const LENS_RSS_URL = 'https://journey.yagenji.com/rss.xml';
const LENS_LINK_PATTERN = /^https:\/\/journey\.yagenji\.com\/([a-z]+)(\d+)\/$/;

const countryRequest = fetch(`data/countries/${safeSlug}.json?v=${DATA_VERSION}`, { cache: 'no-cache' })
  .then((response) => {
    if (!response.ok) throw new Error('Country data not found');
    return response.json();
  });

const registryRequest = fetch(`data/atlas-destinations.json?v=${DATA_VERSION}`, { cache: 'no-cache' })
  .then((response) => response.ok ? response.json() : { destinations: [] })
  .catch(() => ({ destinations: [] }));

// Country content and Hero should not wait for the shared destination registry.
// The related-country links below the fold are populated when that registry arrives.
countryRequest
  .then((data) => {
    renderCountry(data, []);
    registryRequest.then((registry) => {
      renderRelated(document, data.relatedCountries || [], registry.destinations || []);
    });
  })
  .catch(() => {
    app.innerHTML = '<div class="error"><p>PAGE NOT FOUND</p><h1>旅のページを見つけられませんでした。</h1><a href="./">トップへ戻る</a></div>';
  });

function getValue(source, path) {
  return path.split('.').reduce((value, key) => value?.[key], source);
}

function escapeHtml(value = '') {
  return String(value)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#039;');
}

const ICON_ALIASES = new Map([
  ['地域', 'globe'], ['首都', 'landmark'], ['人口', 'users'], ['面積', 'map'], ['言語', 'language'], ['主な宗教', 'culture'], ['通貨', 'coin'],
  ['人口密度', 'users'], ['氷河', 'ice'], ['再生可能電力', 'energy'],
  ['火山', 'volcano'], ['滝', 'waterfall'], ['黒砂海岸', 'shore'], ['地熱', 'geothermal'], ['温泉', 'hot-spring'], ['オーロラ', 'aurora'], ['ロードトリップ', 'road'],
  ['景色のために旅する人', 'landscape'], ['ロードトリップが好きな人', 'road'], ['写真を撮る人', 'camera'], ['歩くことが好きな人', 'hike'], ['静かな場所が好きな人', 'quiet'],
  ['昼と夜が大きく変わる', 'sun'], ['道路は旅の一部', 'road'], ['火山と氷河が隣り合う', 'volcano']
]);

const backgroundObserver = 'IntersectionObserver' in window
  ? new IntersectionObserver((entries, observer) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) return;
        observer.unobserve(entry.target);
        const source = entry.target.dataset.lazyBackground;
        delete entry.target.dataset.lazyBackground;
        if (source) applyBackground(entry.target, source);
      });
    }, { rootMargin: '700px 0px' })
  : null;

function iconName(item, fallback = 'compass') {
  if (item?.icon) return item.icon;
  return ICON_ALIASES.get(item?.label) || ICON_ALIASES.get(item?.title) || fallback;
}

function iconSvg(name, className = 'ui-icon') {
  const safeName = /^[a-z0-9-]+$/.test(name || '') ? name : 'compass';
  return `<svg class="${className}" aria-hidden="true" viewBox="0 0 24 24"><use href="${ICON_SPRITE}#${safeName}"></use></svg>`;
}

function renderCountry(data, registry) {
  const fragment = countryTemplate.content.cloneNode(true);
  fragment.querySelectorAll('[data-field]').forEach((element) => {
    const key = element.dataset.field;
    const value = key === 'sceneCount' ? (data.scenes || []).length : getValue(data, key);
    element.textContent = value ?? '';
  });

  // Hong Kong and Macau retain their canonical Country URLs and saved destination IDs.
  const isChinaRegion = data.parentSlug === 'china' && ['hong-kong', 'macau'].includes(data.slug);

  const heroTitle = fragment.querySelector('.hero h1');
  if (heroTitle) {
    const normalizedTitle = (data.nameEn || '').trim();
    const titleLength = Array.from(normalizedTitle.replace(/\s+/g, '')).length;
    if (titleLength >= 12) heroTitle.classList.add('hero-title--long');
    if (titleLength >= 18) heroTitle.classList.add('hero-title--very-long');
    if (!/\s/.test(normalizedTitle) && titleLength >= 8) {
      heroTitle.classList.add('hero-title--unbroken-long');
    }
  }

  const heroArt = fragment.querySelector('[data-image-field="hero.image"]');
  if (heroArt) {
    const heroLabel = data.hero?.location || data.nameJa || data.nameEn || '代表風景';
    heroArt.setAttribute('aria-label', `代表風景: ${heroLabel}`);
  }
  setBackground(heroArt, data.hero?.image);
  renderHeroCaption(fragment, data.hero);
  renderMapBase(fragment, data.map, data.slug);
  renderCapitalMarker(fragment, data.capital, data.map);
  renderScenes(fragment, data.scenes, data.map);
  renderHeroMarker(fragment, data.hero, data.map);
  renderEncounters(fragment, data.encounters);
  renderSignatureFacts(fragment, data.signatureFacts);
  renderAtlasExtras(fragment, data.atlasExtras);
  renderTaste(fragment, data.taste);
  renderPhrases(fragment, data.phrases);
  renderTravelTrivia(fragment, data.travelTrivia);
  renderSeasons(fragment, data.seasons, data.bestSeason);
  renderTransport(fragment, data.transport);
  renderPersonas(fragment, data.personas);
  renderFacts(fragment, data.facts);
  renderTips(fragment, data.tips);
  renderTravelScale(fragment, data.travelScale);
  renderNextRoutes(fragment, data.nextRoutes);
  if (registry?.length) renderRelated(fragment, data.relatedCountries, registry);
  if (isChinaRegion) harmonizeChinaRegionLayout(fragment, data);
  renderPhotoCredits(fragment, data.photoCredits);

  app.classList.toggle('region-page', isChinaRegion);
  app.replaceChildren(fragment);
  updatePageMetadata(data);
  initWishButton(data.slug, isChinaRegion);
  initVisitedButton(data.slug, isChinaRegion);
  initCountryLensBridge(data);
  // Personal atlas enhancements read the same final Country data after rendering.
  window.journeyAtlasCurrentCountry = data;
  window.dispatchEvent(new CustomEvent('journeyatlas:countryready', { detail: data }));

  const scenes = data.scenes || [];
  const linkedScene = getSceneFromHash(scenes);
  setActiveScene(linkedScene || scenes[0]?.id, false);
  // A shared scene link opens at that scene; the page is rendered after load, so the
  // browser's own anchor jump cannot reach it.
  if (linkedScene) requestAnimationFrame(() => document.querySelector(`.scene-card[data-scene="${linkedScene}"]`)?.scrollIntoView({ block: 'center' }));
  else if (window.location.hash === '#hero-caption') requestAnimationFrame(() => document.querySelector('#hero-caption')?.scrollIntoView({ block: 'center' }));

  window.addEventListener('hashchange', () => {
    const sceneId = getSceneFromHash(scenes);
    if (sceneId) setActiveScene(sceneId, true);
  });
}

// Shared history component for the existing China detail routes.
function renderRegionHistory(fragment, history) {
  if (!history?.text) return;
  const section = document.createElement('section');
  section.className = 'region-history';
  section.setAttribute('aria-labelledby', 'region-history-title');
  section.innerHTML = `<div class="country-facts-strip__head region-history__head"><span class="section-kicker-en">REGION &amp; COUNTRY</span><h2 id="region-history-title">この地域の位置づけ</h2></div><p>${escapeHtml(history.text)}</p>`;
  fragment.querySelector('.country-facts-strip')?.after(section);
}

function harmonizeChinaRegionLayout(fragment, data) {
  const article = fragment.querySelector('.country-page');
  article?.classList.add('region-country-page');
  renderRegionHistory(fragment, data.historyContext);
  fragment.querySelector('.journey-footer')?.classList.add('region-journey-footer');
  fragment.querySelector('.wish-wrap')?.classList.add('region-wish-wrap');

  const profileKicker = fragment.querySelector('.country-facts-strip__head .section-kicker-en');
  if (profileKicker) profileKicker.textContent = 'REGION PROFILE';
  const signatureTitle = fragment.querySelector('#signature-facts-title');
  if (signatureTitle) signatureTitle.textContent = 'この地域を知る数字';
  const sceneryTitle = fragment.querySelector('.scenes-heading h2');
  if (sceneryTitle?.firstChild?.nodeType === Node.TEXT_NODE) {
    sceneryTitle.firstChild.nodeValue = 'この地域で見たい景色 ';
  }
  const extrasIntro = fragment.querySelector('.atlas-extras__intro');
  if (extrasIntro) extrasIntro.textContent = '景色だけでは見えない、この地域の暮らしや文化、歴史の輪郭をたどる。';
  const routesTitle = fragment.querySelector('#next-routes-title');
  if (routesTitle) routesTitle.textContent = '隣国・隣の地域へ旅をつなぐ';
  const routesIntro = fragment.querySelector('#next-routes-section .next-routes__head > p');
  if (routesIntro) routesIntro.textContent = '隣国や近隣地域へ続く旅の方向。移動手段や出入境条件は出発前に確認を。';
  const relatedTitle = fragment.querySelector('#next-title');
  if (relatedTitle?.lastChild?.nodeType === Node.TEXT_NODE) {
    relatedTitle.lastChild.nodeValue = 'が気になったら';
  }
  const wishLabel = fragment.querySelector('#wish-button strong');
  if (wishLabel) wishLabel.textContent = 'この地域に行きたい';

  // Same two-card, responsive parent/next navigation used on UK Region pages.
  // Sibling pages intentionally retain their original /countries/{slug}/ URLs.
  const sibling = data.slug === 'hong-kong'
    ? {slug: 'macau', name: 'マカオ'}
    : {slug: 'hong-kong', name: '香港'};
  const nav = document.createElement('nav');
  nav.className = 'region-return';
  nav.setAttribute('aria-label', '中国の地域ナビゲーション');
  nav.innerHTML = `
    <a href="countries/china/" class="region-return__link">
      <span class="region-return__arrow" aria-hidden="true">←</span>
      <span class="region-return__copy">
        <small>BACK TO CHINA</small>
        <strong>中国に戻る</strong>
        <span>中国の8つの景色を見る</span>
      </span>
    </a>
    <a href="countries/${sibling.slug}/" class="region-return__link region-return__link--next">
      <span class="region-return__copy">
        <small>NEXT REGION</small>
        <strong>${sibling.name}へ</strong>
        <span>次の地域の景色を見る</span>
      </span>
      <span class="region-return__arrow" aria-hidden="true">→</span>
    </a>`;
  fragment.querySelector('.journey-footer')?.after(nav);
}

function setMeta(selector, value, attribute = 'content') {
  const element = document.querySelector(selector);
  if (element && value) element.setAttribute(attribute, value);
}

function updatePageMetadata(data) {
  const title = `${data.nameJa} | ${data.nameEn} — JOURNEY ATLAS`;
  const description = data.seo?.description || data.hero?.lead || `${data.nameJa}を景色と地図からめぐるJOURNEY ATLAS。`;
  const canonical = `${SITE_ORIGIN}countries/${data.slug}/`;
  const heroImage = data.seo?.ogImage || data.hero?.image;
  const absoluteImage = heroImage && !heroImage.endsWith('.parts.json') && !heroImage.endsWith('.b64')
    ? new URL(heroImage, SITE_ORIGIN).href
    : `${SITE_ORIGIN}assets/icons/favicon.svg`;

  document.title = title;
  setMeta('#meta-description', description);
  setMeta('#canonical-link', canonical, 'href');
  setMeta('#og-title', title);
  setMeta('#og-description', description);
  setMeta('#og-url', canonical);
  setMeta('#og-image', absoluteImage);
}

function resolveImageSource(source) {
  if (!source || typeof source !== 'string') return Promise.reject(new Error('Image source missing'));
  if (source.endsWith('.parts.json')) {
    return fetch(`${source}?v=${DATA_VERSION}`, { cache: 'no-store' })
      .then((response) => {
        if (!response.ok) throw new Error('Image manifest missing');
        return response.json();
      })
      .then((manifest) => {
        const parts = Array.isArray(manifest.parts) ? manifest.parts : [];
        if (!parts.length) throw new Error('Image manifest has no parts');
        return Promise.all(parts.map((part) =>
          fetch(`${part}${part.includes('?') ? '&' : '?'}v=${manifest.version || DATA_VERSION}`, { cache: 'no-store' })
            .then((response) => {
              if (!response.ok) throw new Error(`Image part missing: ${part}`);
              return response.text();
            })
        )).then((chunks) => {
          const encoded = chunks.join('').replace(/\s+/g, '');
          if (manifest.signature && !encoded.startsWith(manifest.signature)) throw new Error('Encoded image signature mismatch');
          return `data:${manifest.mime || 'image/webp'};base64,${encoded}`;
        });
      });
  }
  if (!source.endsWith('.b64')) return Promise.resolve(source);
  return fetch(`${source}?v=${DATA_VERSION}`, { cache: 'no-store' })
    .then((response) => {
      if (!response.ok) throw new Error('Encoded image missing');
      return response.text();
    })
    .then((encoded) => {
      const clean = encoded.trim();
      if (!clean.startsWith('UklGR')) throw new Error('Encoded image is not WebP');
      return `data:image/webp;base64,${clean}`;
    });
}

const MAP_SOURCES_URL = `data/map-data-sources.json?v=${DATA_VERSION}`;
let mapSourcesRequest = null;

// OpenStreetMap (ODbL) must be credited on or next to the map itself, so maps
// drawn from OSM data get a small credit in the map's bottom-right corner.
// Every other dataset is credited on the About page (data/map-data-sources.json).
function renderMapCredits(fragment, slug) {
  const mapArt = fragment.querySelector('#country-map-art');
  if (!slug || !mapArt) return;
  mapSourcesRequest = mapSourcesRequest || fetch(MAP_SOURCES_URL, { cache: 'no-store' })
    .then((response) => (response.ok ? response.json() : Promise.reject(new Error('Map sources unavailable'))));
  mapSourcesRequest.then((registry) => {
    const ids = registry?.countries?.[slug];
    if (!Array.isArray(ids) || !ids.includes('osm')) return;
    const credit = document.createElement('a');
    credit.className = 'map-osm-credit';
    credit.href = 'https://www.openstreetmap.org/copyright';
    credit.target = '_blank';
    credit.rel = 'noopener noreferrer';
    credit.textContent = '© OpenStreetMap contributors';
    mapArt.append(credit);
  }).catch(() => {});
}

function renderMapBase(fragment, mapData, slug) {
  if (!mapData?.svg) return;
  const mapArt = fragment.querySelector('#country-map-art');
  const placeholder = mapArt.querySelector('.map-placeholder');
  const grid = mapArt.querySelector('.map-grid');
  const image = document.createElement('img');
  image.className = 'map-base';
  image.alt = '';
  image.decoding = 'async';
  image.loading = 'lazy';
  image.fetchPriority = 'low';
  image.addEventListener('load', () => {
    placeholder.hidden = true;
    grid.hidden = true;
    mapArt.classList.add('has-map');
  });
  image.addEventListener('error', () => {
    image.remove();
    placeholder.hidden = false;
    grid.hidden = false;
  });
  resolveImageSource(mapData.svg).then((resolvedSource) => { image.src = resolvedSource; }).catch(() => image.dispatchEvent(new Event('error')));
  mapArt.prepend(image);
  if (typeof mapData.japanAreaComparison === 'string' && mapData.japanAreaComparison.trim()) {
    const legend = fragment.querySelector('.map-legend--below');
    if (legend) {
      const comparison = document.createElement('span');
      comparison.className = 'map-legend__area-comparison';
      comparison.textContent = mapData.japanAreaComparison;
      legend.prepend(comparison);
    }
  }
  if (typeof mapData.insetNote === "string" && mapData.insetNote.trim()) {
    const legend = fragment.querySelector(".map-legend--below");
    if (legend) {
      const note = document.createElement("span");
      note.className = "map-legend__inset-note";
      note.textContent = mapData.insetNote;
      note.style.flexBasis = "100%";
      note.style.textAlign = "left";
      note.style.whiteSpace = "pre-line";
      note.style.minWidth = "0";
      legend.append(note);
      legend.setAttribute("aria-label", "地図記号と別枠表示の説明");
    }
  }
  renderMapCredits(fragment, slug);
}

// Phones get the 1024px copy from scripts/build_mobile_scenes.py; tablets and
// desktops keep the approved original.
const phoneImageQuery = window.matchMedia ? window.matchMedia('(max-width: 760px)') : null;

function phoneImage(image) {
  if (!phoneImageQuery?.matches) return '';
  return /^assets\/images\/[^?]+\/approved\/[^?]+\.webp(\?.*)?$/.test(image)
    ? image.replace(/^assets\/images\//, 'assets/images/top/mobile/')
    : '';
}

function showBackground(element, source) {
  element.style.backgroundImage = `url("${source}")`;
  element.classList.add('has-image');
  element.querySelectorAll('.art-placeholder, .scene-placeholder').forEach((placeholder) => { placeholder.hidden = true; });
}

function applyBackground(element, image) {
  const showOriginal = () => resolveImageSource(image)
    .then((resolvedSource) => showBackground(element, resolvedSource))
    .catch(() => {});
  const phone = phoneImage(image);
  if (!phone) {
    showOriginal();
    return;
  }
  const probe = new Image();
  probe.decoding = 'async';
  probe.onload = () => showBackground(element, phone);
  probe.onerror = showOriginal;
  probe.src = phone;
}

function setBackground(element, image, options = {}) {
  if (!element || !image) return;
  if (options.lazy && backgroundObserver) {
    element.dataset.lazyBackground = image;
    backgroundObserver.observe(element);
    return;
  }
  applyBackground(element, image);
}

function mapRegionContains(region, coordinates) {
  const bounds = region?.bounds;
  if (!bounds || !coordinates) return false;
  const { latitude, longitude } = coordinates;
  return Number.isFinite(latitude)
    && Number.isFinite(longitude)
    && latitude >= bounds.south
    && latitude <= bounds.north
    && longitude >= bounds.west
    && longitude <= bounds.east;
}

function resolveMapRegion(mapData, coordinates, regionId) {
  const regions = Array.isArray(mapData?.regions) ? mapData.regions : [];
  if (!regions.length) return null;
  if (regionId) {
    const explicit = regions.find((region) => region.id === regionId);
    if (explicit) return explicit;
  }
  return regions.find((region) => mapRegionContains(region, coordinates)) || null;
}

function projectPointToRect(coordinates, bounds, rect, offset = {}) {
  if (!coordinates || !bounds) return null;
  const longitudeRange = bounds.east - bounds.west;
  const latitudeRange = bounds.north - bounds.south;
  if (longitudeRange <= 0 || latitudeRange <= 0) return null;

  const mapWidth = 1200;
  const mapHeight = 760;
  const rectX = Number(rect?.x) || 0;
  const rectY = Number(rect?.y) || 0;
  const rectWidth = Number(rect?.width) || mapWidth;
  const rectHeight = Number(rect?.height) || mapHeight;
  const midpointLatitude = (bounds.south + bounds.north) / 2;
  const longitudeScale = Math.cos((midpointLatitude * Math.PI) / 180);
  const projectedWidth = longitudeRange * longitudeScale;
  const projectedHeight = latitudeRange;
  const canvasScale = Math.min(rectWidth / projectedWidth, rectHeight / projectedHeight);
  const drawWidth = projectedWidth * canvasScale;
  const drawHeight = projectedHeight * canvasScale;
  const offsetX = rectX + (rectWidth - drawWidth) / 2;
  const offsetY = rectY + (rectHeight - drawHeight) / 2;

  const xPx = offsetX + (coordinates.longitude - bounds.west) * longitudeScale * canvasScale;
  const yPx = offsetY + (bounds.north - coordinates.latitude) * canvasScale;
  const x = (xPx / mapWidth) * 100 + (Number(offset.x) || 0);
  const y = (yPx / mapHeight) * 100 + (Number(offset.y) || 0);
  return { x: Math.max(0, Math.min(100, x)), y: Math.max(0, Math.min(100, y)) };
}

function projectPoint(coordinates, mapDataOrBounds, offset = {}, regionId = '') {
  if (!coordinates || !mapDataOrBounds) return null;
  const mapData = (mapDataOrBounds.bounds || mapDataOrBounds.regions)
    ? mapDataOrBounds
    : { bounds: mapDataOrBounds };
  const region = resolveMapRegion(mapData, coordinates, regionId);
  if (region) return projectPointToRect(coordinates, region.bounds, region.rect, offset);
  return projectPointToRect(
    coordinates,
    mapData.bounds,
    { x: 0, y: 0, width: 1200, height: 760 },
    offset
  );
}

function renderCapitalMarker(fragment, capital, mapData) {
  const markers = fragment.querySelector('#map-markers');
  const point = projectPoint(capital?.coordinates, mapData, capital?.mapOffset, capital?.mapRegion);
  if (!markers || !point) {
    fragment.querySelector('.map-legend__capital-item')?.remove();
    return;
  }
  const marker = document.createElement('div');
  marker.className = 'map-capital-marker';
  marker.style.left = `${point.x}%`;
  marker.style.top = `${point.y}%`;
  marker.dataset.labelPosition = capital.labelPosition || 'right';
  marker.setAttribute('role', 'img');
  marker.setAttribute('aria-label', `首都: ${capital.nameJa || capital.nameEn || ''}`);
  marker.innerHTML = `<i aria-hidden="true"></i><span>${escapeHtml(capital.nameJa || capital.nameEn || '')}</span>`;
  const label = marker.querySelector('span');
  const labelOffsetX = Number(capital?.labelOffset?.x);
  const labelOffsetY = Number(capital?.labelOffset?.y);
  if (label) {
    if (Number.isFinite(labelOffsetX) && labelOffsetX !== 0) {
      const offsetX = Math.max(-80, Math.min(80, labelOffsetX));
      if (capital.labelPosition === 'left') label.style.marginRight = `${-offsetX}px`;
      else label.style.marginLeft = `${offsetX}px`;
    }
    if (Number.isFinite(labelOffsetY) && labelOffsetY !== 0) label.style.marginTop = `${Math.max(-80, Math.min(80, labelOffsetY))}px`;
  }
  markers.append(marker);
}

function renderSceneName(element, name, preferredBreaks = []) {
  const characters = Array.from(name || '');
  const breakPositions = new Set((Array.isArray(preferredBreaks) ? preferredBreaks : []).filter((position) => Number.isInteger(position) && position > 0 && position < characters.length));
  characters.forEach((character, index) => {
    if (breakPositions.has(index)) element.append(document.createElement('wbr'));
    element.append(document.createTextNode(character));
  });
}

function renderScenes(fragment, scenes = [], mapData) {
  const cards = fragment.querySelector('#scene-cards');
  const markers = fragment.querySelector('#map-markers');
  scenes.forEach((scene, index) => {
    const number = String(index + 1);
    const card = document.createElement('article');
    card.className = 'scene-card';
    card.dataset.scene = scene.id;
    card.id = `scene-${scene.id}`;
    card.tabIndex = 0;
    // Retain the established Scene keyboard/pressed-state contract while the
    // independent favorite and explanation controls stop activation propagation.
    card.setAttribute('role', 'button');
    card.setAttribute('aria-pressed', 'false');
    card.setAttribute('aria-label', `${number} ${scene.name}を選択`);
    card.innerHTML = `<div class="scene-image media-slot"><span class="scene-placeholder">SCENE ${number}<small>実景イラスト差し替え領域</small></span><b>${number}</b></div><div class="scene-copy"><strong>${number}</strong><div><h3></h3><small>${escapeHtml(scene.nameLocal)}</small><p>${escapeHtml(scene.description)}</p></div></div>`;
    renderSceneName(card.querySelector('h3'), scene.name, scene.nameBreaks);
    const sceneImage = card.querySelector('.scene-image');
    sceneImage.setAttribute('role', 'img');
    sceneImage.setAttribute('aria-label', `景色 ${number}: ${scene.name}`);
    setBackground(sceneImage, scene.image, { lazy: true });
    const point = projectPoint(scene.coordinates, mapData, scene.mapOffset, scene.mapRegion);
    if (point) {
      const marker = document.createElement('button');
      marker.type = 'button';
      marker.className = 'map-marker';
      marker.dataset.scene = scene.id;
      marker.style.left = `${point.x}%`;
      marker.style.top = `${point.y}%`;
      marker.setAttribute('aria-label', `${number} ${scene.name}を見る`);
      marker.setAttribute('aria-pressed', 'false');
      if (scene.labelPosition) marker.dataset.labelPosition = scene.labelPosition;
      marker.innerHTML = `<b>${number}</b><span>${escapeHtml(scene.mapLabel)}</span>`;
      bindSceneActivation(marker, scene.id, true);
      markers.append(marker);
    }
    bindSceneActivation(card, scene.id, false);
    cards.append(card);
  });
}

function renderHeroCaption(fragment, hero) {
  const caption = fragment.querySelector('#hero-caption');
  if (!caption || !hero?.name || !hero?.description) return;
  caption.querySelector('.hero-caption__name').textContent = hero.name;
  caption.querySelector('.hero-caption__local').textContent = hero.location || '';
  caption.querySelector('.hero-caption__text').textContent = hero.description;
  caption.hidden = false;
  fragment.querySelector('.hero-location')?.remove();
  const heroArt = fragment.querySelector('[data-image-field="hero.image"]');
  if (heroArt) heroArt.setAttribute('aria-label', `表紙の景色: ${hero.name}（${hero.location || ''}）`);
}

function renderHeroMarker(fragment, hero, mapData) {
  const markers = fragment.querySelector('#map-markers');
  const point = projectPoint(hero?.coordinates, mapData, hero?.mapOffset, hero?.mapRegion);
  if (!markers || !point) return;
  const marker = document.createElement('div');
  marker.className = 'map-hero-marker';
  marker.style.left = `${point.x}%`;
  marker.style.top = `${point.y}%`;
  marker.setAttribute('role', 'img');
  marker.setAttribute('aria-label', `代表画像の場所: ${hero.location || ''}`);
  marker.innerHTML = '<span aria-hidden="true"></span>';
  markers.append(marker);
}

function bindSceneActivation(element, id, scrollOnClick) {
  element.addEventListener('mouseenter', () => setActiveScene(id, false));
  element.addEventListener('focus', () => setActiveScene(id, false));
  element.addEventListener('click', () => {
    setActiveScene(id, scrollOnClick);
    history.replaceState(null, '', `${window.location.pathname}${window.location.search}#${id}`);
  });
  element.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      setActiveScene(id, scrollOnClick);
      history.replaceState(null, '', `${window.location.pathname}${window.location.search}#${id}`);
    }
  });
}

function setActiveScene(id, shouldScroll = false) {
  if (!id) return;
  document.querySelectorAll('[data-scene]').forEach((element) => {
    const active = element.dataset.scene === id;
    element.classList.toggle('is-active', active);
    if (element.hasAttribute('aria-pressed')) element.setAttribute('aria-pressed', String(active));
  });
  if (shouldScroll) document.querySelector(`.scene-card[data-scene="${id}"]`)?.scrollIntoView({ behavior: 'smooth', block: 'center' });
}

function getSceneFromHash(scenes = []) {
  // #{id} (scene taps) and #scene-{id} (shared links, same form as Region pages).
  const hash = decodeURIComponent(window.location.hash.replace(/^#/, ''));
  const id = scenes.some((scene) => scene.id === hash) ? hash : hash.replace(/^scene-/, '');
  return scenes.some((scene) => scene.id === id) ? id : null;
}

function renderEncounters(fragment, items = []) {
  const container = fragment.querySelector('#encounters');
  items.forEach((item) => {
    const article = document.createElement('article');
    article.innerHTML = `${iconSvg(iconName(item, 'compass'))}<b>${escapeHtml(item.title)}</b>`;
    container.append(article);
  });
}

function renderSignatureFacts(fragment, items = []) {
  const section = fragment.querySelector('#signature-facts-section');
  const container = fragment.querySelector('#signature-facts');
  if (!section || !container || !items.length) {
    if (section) section.hidden = true;
    return;
  }
  items.forEach((item) => {
    const article = document.createElement('article');
    article.innerHTML = `<div class="signature-fact__label">${iconSvg(iconName(item, 'spark'))}<span>${escapeHtml(item.label)}</span></div><strong>${escapeHtml(item.value)}</strong><p>${escapeHtml(item.note || '')}</p>`;
    container.append(article);
  });
  section.hidden = false;
}

function renderAtlasExtras(fragment, items = []) {
  const section = fragment.querySelector('#atlas-extras-section');
  const grid = fragment.querySelector('#atlas-extras-grid');
  if (!section || !grid || !items.length) {
    if (section) section.hidden = true;
    return;
  }
  const themeIcons = { CITY: 'city', HISTORY: 'history', LIFE: 'home', WILDLIFE: 'wildlife', FOOD: 'food', ROAD: 'road', SEA: 'sea', EARTH: 'landscape' };
  items.forEach((item) => {
    const points = Array.isArray(item.points) ? item.points.filter(Boolean) : [];
    const article = document.createElement('article');
    article.className = 'atlas-extra';
    article.innerHTML = `<span class="atlas-extra__theme">${iconSvg(item.icon || themeIcons[item.themeEn] || 'compass', 'ui-icon ui-icon--small')}${escapeHtml(item.themeEn)} / ${escapeHtml(item.themeJa)}</span><h3>${escapeHtml(item.title)}</h3><p>${escapeHtml(item.text)}</p>${points.length ? `<ul>${points.map((point) => `<li>${escapeHtml(point)}</li>`).join('')}</ul>` : ''}`;
    grid.append(article);
  });
  section.hidden = false;
}


// 旅のひとこと: こんにちは・ありがとう・おいしい in the language a traveller is most likely to
// be understood in, with the local script and a katakana reading.
function renderPhrases(fragment, data = {}) {
  const section = fragment.querySelector('#phrases-section');
  const grid = fragment.querySelector('#phrases-grid');
  const items = Array.isArray(data.items) ? data.items : [];
  if (!section || !grid || !items.length || !data.language) {
    if (section) section.hidden = true;
    return;
  }
  fragment.querySelector('#phrases-intro').textContent = `${data.language}で。${data.note || ''}`;
  grid.dataset.count = String(items.length);
  items.forEach((item) => {
    const card = document.createElement('article');
    card.className = 'phrase-card';
    const rtl = /[\u0590-\u08ff]/.test(item.local || '');
    card.innerHTML = `<h3>${escapeHtml(item.ja || '')}</h3><p class="phrase-card__local" lang="${escapeHtml(data.lang || '')}"${rtl ? ' dir="rtl"' : ''}>${escapeHtml(item.local || '')}</p><p class="phrase-card__reading">${escapeHtml(item.reading || '')}</p>${item.note ? `<p class="phrase-card__note">${escapeHtml(item.note)}</p>` : ''}`;
    grid.append(card);
  });
  section.hidden = false;
}

function renderTaste(fragment, data = {}) {
  const section = fragment.querySelector('#taste-section');
  const grid = fragment.querySelector('#taste-grid');
  const items = Array.isArray(data.items) ? data.items : [];
  if (!section || !grid || !items.length || items.some((item) => !item.image)) {
    if (section) section.hidden = true;
    return;
  }
  fragment.querySelector('#taste-kicker').textContent = data.kicker || 'TASTE';
  fragment.querySelector('#taste-title').textContent = data.title || '';
  fragment.querySelector('#taste-intro').textContent = data.intro || '';
  items.forEach((item) => {
    const article = document.createElement('article');
    article.className = 'taste-card';
    article.innerHTML = `<div class="taste-card__image media-slot"><img class="taste-card__img" alt="${escapeHtml(item.name || '')}" loading="lazy" decoding="async" fetchpriority="low"></div><div class="taste-card__copy"><h3>${escapeHtml(item.name || '')}</h3><small>${escapeHtml(item.nameLocal || '')}</small><p>${escapeHtml(item.text || '')}</p></div>`;
    const image = article.querySelector('.taste-card__img');
    image.addEventListener('load', () => {
      // New Country assets opt in; unchanged legacy Country images keep the
      // exact approved framing rather than inheriting a global visual change.
      if (item.imageFraming === 'SOURCE_ASPECT' && image.naturalWidth > 0 &&
          image.naturalHeight > 0 &&
          Math.abs(image.naturalWidth / image.naturalHeight - 3 / 2) < 0.005) {
        article.querySelector('.taste-card__image').classList.add('taste-card__image--source-3x2');
        image.classList.add('taste-card__img--source-3x2');
      }
      // Match approved 4:3 artwork with integral paper ground to its own frame.
      if (image.naturalWidth > 0 && image.naturalHeight > 0 &&
          Math.abs(image.naturalWidth / image.naturalHeight - 4 / 3) < 0.005) {
        const frame = article.querySelector('.taste-card__image');
        frame.classList.add('taste-card__image--source-4x3');
        image.classList.add('taste-card__img--source-4x3');
      }
    }, { once: true });
    const original = new URL(item.image, document.baseURI).href;
    // 800px copy from scripts/build_taste_thumbs.py; fall back to the approved image.
    const thumb = /^assets\/images\/[^?]+\/approved\/[^?]+\.webp(\?.*)?$/.test(item.image)
      ? new URL(item.image.replace(/^assets\/images\//, 'assets/images/top/taste/'), document.baseURI).href
      : '';
    image.addEventListener('error', () => {
      if (thumb && image.src === thumb) {
        image.src = original;
        return;
      }
      article.classList.add('taste-card--image-error');
    });
    if (!item.image.endsWith('.parts.json') && !item.image.endsWith('.b64')) {
      image.src = thumb || original;
    } else {
      resolveImageSource(item.image)
        .then((resolvedSource) => {
          image.src = resolvedSource;
        })
        .catch(() => {
          article.classList.add('taste-card--image-error');
        });
    }
    grid.append(article);
  });
  section.hidden = false;
}

function renderTravelScale(fragment, data = {}) {
  const section = fragment.querySelector('#travel-scale-section');
  const grid = fragment.querySelector('#travel-scale-grid');
  if (!section || !grid || !Array.isArray(data.items) || !data.items.length) {
    if (section) section.hidden = true;
    return;
  }
  fragment.querySelector('#travel-scale-kicker').textContent = data.kicker || 'TRAVEL SCALE';
  fragment.querySelector('#travel-scale-title').textContent = data.title || '';
  const intro = fragment.querySelector('#travel-scale-intro');
  if (intro) {
    intro.textContent = data.intro || '';
    intro.hidden = !data.intro;
  }
  data.items.forEach((item) => {
    const article = document.createElement('article');
    article.className = 'travel-scale__item';
    article.innerHTML = `<span class="travel-scale__icon">${iconSvg(item.icon || 'calendar')}</span><div><strong>${escapeHtml(item.duration || '')}</strong><h4>${escapeHtml(item.title || '')}</h4><p>${escapeHtml(item.text || '')}</p></div>`;
    grid.append(article);
  });
  section.hidden = false;
}

function renderTravelTrivia(fragment, items = []) {
  const section = fragment.querySelector('#travel-trivia-section');
  const grid = fragment.querySelector('#travel-trivia-grid');
  if (!section || !grid || !items.length) {
    if (section) section.hidden = true;
    return;
  }
  items.slice(0, 6).forEach((item) => {
    const article = document.createElement('article');
    article.className = 'travel-trivia__item';
    article.innerHTML = `<div class="travel-trivia__meta">${iconSvg(item.icon || 'spark')}<span>${escapeHtml(item.categoryEn || 'TRIVIA')} / ${escapeHtml(item.categoryJa || '')}</span></div><h3>${escapeHtml(item.title)}</h3><p>${escapeHtml(item.text)}</p>`;
    grid.append(article);
  });
  section.hidden = false;
}

function renderSeasons(fragment, items = [], best = null) {
  const container = fragment.querySelector('#seasons');
  const defaults = ['sun', 'aurora', 'snow', 'leaf'];
  const windows = Array.isArray(best?.windows) ? best.windows.filter((window) => Array.isArray(window?.months) && window.label) : [];
  if (windows.length) {
    // Recommended season (data key: bestSeason): one quiet line above the season bands, scenery first.
    const summary = document.createElement('div');
    summary.className = 'season-best';
    summary.innerHTML = `<span class="season-best__tag">おすすめの時期</span><dl>${windows
      .map((window) => `<div><dt>${escapeHtml(window.label)}</dt><dd>${escapeHtml(window.reason || '')}</dd></div>`)
      .join('')}</dl>`;
    container.before(summary);
  }
  items.forEach((item, index) => {
    const article = document.createElement('article');
    article.style.setProperty('--season-color', item.color || '#75824e');
    article.innerHTML = `${iconSvg(item.icon || defaults[index] || 'calendar')}<div><b>${escapeHtml(item.months)}</b><p>${escapeHtml(item.text)}</p></div>`;
    container.append(article);
  });
}

function renderTransport(fragment, item = {}) {
  const container = fragment.querySelector('#transport');
  container.innerHTML = `<span class="transport-icon">${iconSvg(item.icon || 'road')}</span><div><small>移動</small><h4>${escapeHtml(item.title || '')}</h4><p>${escapeHtml(item.text || '')}</p></div>${item.distance ? `<b>${escapeHtml(item.distance)}<small>km</small></b>` : ''}`;
}

function renderPersonas(fragment, items = []) {
  const container = fragment.querySelector('#personas');
  items.forEach((item) => {
    const article = document.createElement('article');
    article.innerHTML = `${iconSvg(iconName(item, 'traveler'))}<div><h3>${escapeHtml(item.title)}</h3><p>${escapeHtml(item.text)}</p></div>`;
    container.append(article);
  });
}

function renderFacts(fragment, facts = []) {
  const container = fragment.querySelector('#facts');
  facts
    .filter((fact) => fact?.label !== '地域')
    .forEach((fact) => {
      const group = document.createElement('div');
      group.innerHTML = `${iconSvg(iconName(fact, 'info'))}<dt>${escapeHtml(fact.label)}</dt><dd>${escapeHtml(fact.value)}</dd>`;
      container.append(group);
    });
}

function renderTips(fragment, tips = []) {
  const container = fragment.querySelector('#tips');
  tips.forEach((tip) => {
    const article = document.createElement('article');
    article.innerHTML = `${iconSvg(iconName(tip, 'note'))}<div><h3>${escapeHtml(tip.title)}</h3><p>${escapeHtml(tip.text)}</p></div>`;
    container.append(article);
  });
}

function renderNextRoutes(fragment, routes = []) {
  const section = fragment.querySelector('#next-routes-section');
  const grid = fragment.querySelector('#next-routes-grid');
  const items = Array.isArray(routes) ? routes.slice(0, 3) : [];
  if (!section || !grid || !items.length) return;

  section.hidden = false;
  items.forEach((route) => {
    const article = document.createElement('article');
    article.className = 'next-route-card';
    article.innerHTML = `
      <div class="next-route-card__country">
        <span class="next-route-card__flag" aria-hidden="true">${escapeHtml(route.flag || '')}</span>
        <div>
          <strong>${escapeHtml(route.countryEn || '')}</strong>
          <small>${escapeHtml(route.countryJa || '')}</small>
        </div>
      </div>
      <p class="next-route-card__path">${escapeHtml(route.path || '')}</p>
      <p class="next-route-card__description">${escapeHtml(route.description || '')}</p>
    `;
    grid.append(article);
  });
}

function renderRelated(fragment, countries = [], registry = []) {
  const container = fragment.querySelector('#related');
  const published = new Map(registry.filter((item) => item?.slug && item?.atlasPublished && item?.href).map((item) => [item.slug, item]));
  countries.forEach((country) => {
    const destination = published.get(country.slug);
    const article = document.createElement(destination ? 'a' : 'article');
    article.className = `related-card${destination ? ' is-open' : ' is-coming'}`;
    if (destination) {
      article.href = destination.href;
      article.setAttribute('aria-label', `${country.nameJa}のJOURNEY ATLASを見る`);
    }
    article.innerHTML = `<div class="related-country"><span class="related-flag" aria-hidden="true">${country.flag || '◌'}</span><div class="related-copy"><h3>${escapeHtml(country.nameEn)}</h3><b>${escapeHtml(country.nameJa)}</b><p>${escapeHtml(country.reason)}</p><small class="related-status">${destination ? 'EXPLORE →' : 'COMING SOON'}</small></div></div>`;
    container.append(article);
  });
}

function parseCountryLensFeed(xmlText, countrySlug) {
  const xml = new DOMParser().parseFromString(xmlText, 'application/xml');
  if (xml.querySelector('parsererror')) throw new Error('Invalid JOURNEY LENS RSS XML');
  return [...xml.querySelectorAll('item')].flatMap((item) => {
    const link = (item.querySelector('link')?.textContent || '').trim();
    const match = link.match(LENS_LINK_PATTERN);
    if (!match || match[1] !== countrySlug) return [];
    const title = (item.querySelector('title')?.textContent || '').trim();
    const titleParts = title.split('｜');
    const subtitle = titleParts.length > 1 ? titleParts.slice(1).join('｜').trim() : title;
    const image = (item.querySelector('enclosure')?.getAttribute('url') || '').trim();
    return [{
      link,
      sequence: Number(match[2]),
      subtitle,
      image,
    }];
  }).sort((a, b) => a.sequence - b.sequence);
}

function initCountryLensBridge(data) {
  const section = document.querySelector('#country-lens-bridge');
  if (!section || !data?.slug) return;

  fetch(LENS_RSS_URL, { cache: 'no-store' })
    .then((response) => {
      if (!response.ok) throw new Error('JOURNEY LENS RSS not found');
      return response.text();
    })
    .then((xmlText) => {
      const stories = parseCountryLensFeed(xmlText, data.slug);
      if (!stories.length) return;

      const first = stories[0];
      const link = section.querySelector('#country-lens-link');
      const thumb = section.querySelector('#country-lens-thumb');
      const title = section.querySelector('#country-lens-title');
      const description = section.querySelector('#country-lens-description');
      const meta = section.querySelector('#country-lens-meta');

      if (link) {
        link.href = first.link;
        link.setAttribute('aria-label', `JOURNEY LENSで${data.nameJa}の写真と物語を見る`);
      }
      if (thumb && first.image) {
        thumb.style.backgroundImage = `url("${first.image.replaceAll('"', '%22')}")`;
        thumb.classList.add('has-image');
      }
      if (title) title.textContent = `写真と物語で見る${data.nameJa}`;
      if (description) {
        description.textContent = `実際に訪れた${data.nameJa}を、写真と物語で。`;
      }
      if (meta) meta.textContent = stories.length > 1 ? `${stories.length} STORIES　写真と物語を見る →` : '1 STORY　写真と物語を見る →';
      section.hidden = false;
    })
    .catch(() => {
      section.hidden = true;
    });
}

function renderPhotoCredits(fragment, items = []) {
  const section = fragment.querySelector('#photo-credits');
  const list = fragment.querySelector('#photo-credit-list');
  if (!section || !list || !Array.isArray(items) || !items.length) return;
  items.forEach((item) => {
    const li = document.createElement('li');
    const label = escapeHtml(item.label || 'Photo');
    const author = escapeHtml(item.author || '');
    const license = escapeHtml(item.license || '');
    if (item.url) {
      li.innerHTML = `<a href="${escapeHtml(item.url)}" target="_blank" rel="noopener noreferrer">${label}</a><span>${author}${author && license ? ' / ' : ''}${license}</span>`;
    } else {
      li.innerHTML = `<span>${label}${author ? ` — ${author}` : ''}${license ? ` / ${license}` : ''}</span>`;
    }
    list.append(li);
  });
  section.hidden = false;
}

function initVisitedButton(countrySlug, isRegion = false) {
  const button = document.querySelector('#visited-button');
  const status = document.querySelector('#wish-status');
  if (!button) return;
  // Same key and true/absent semantics as the TOP "わたしの地図" controls.
  const storageKey = `journey-atlas:visited:${countrySlug}`;
  const read = () => {
    try { return localStorage.getItem(storageKey) === 'true'; }
    catch { return false; }
  };
  const render = () => {
    const done = read();
    button.classList.toggle('is-saved', done);
    button.setAttribute('aria-pressed', String(done));
    button.querySelector('strong').textContent = done
      ? (isRegion ? 'この地域に行きました' : 'ここに行きました')
      : (isRegion ? 'この地域に行った' : 'ここに行った');
    button.querySelector('.wish-icon').textContent = done ? '✓' : '○';
  };
  render();
  button.addEventListener('click', () => {
    try {
      if (read()) localStorage.removeItem(storageKey);
      else localStorage.setItem(storageKey, 'true');
      render();
      if (status) status.textContent = read() ? '訪問の記録を保存しました。' : '訪問の記録を解除しました。';
    } catch {
      if (status) status.textContent = 'このブラウザには保存できませんでした。';
    }
  });
  window.addEventListener('pageshow', render);
  window.addEventListener('focus', render);
  window.addEventListener('storage', event => {
    if (event.key === storageKey || event.key === null) render();
  });
}

function initWishButton(countrySlug, isRegion = false) {
  const button = document.querySelector('#wish-button');
  const status = document.querySelector('#wish-status');
  if (!button) return;
  const storageKey = `journey-atlas:wish:${countrySlug}`;
  let wished = false;
  try { wished = localStorage.getItem(storageKey) === 'true'; } catch { if (status) status.textContent = 'このブラウザでは保存機能を利用できません。'; }
  const update = () => {
    button.classList.toggle('is-saved', wished);
    button.querySelector('.wish-icon').textContent = wished ? '♥' : '♡';
    button.querySelector('strong').textContent = wished
      ? (isRegion ? '行きたい地域に保存しました' : '行きたい旅先に保存しました')
      : (isRegion ? 'この地域に行きたい' : 'ここに行きたい');
    button.setAttribute('aria-pressed', String(wished));
  };
  update();
  button.addEventListener('click', () => {
    wished = !wished;
    try {
      localStorage.setItem(storageKey, String(wished));
      if (status) status.textContent = wished ? 'このブラウザに保存しました。' : '保存を解除しました。';
    } catch {
      wished = !wished;
      if (status) status.textContent = 'このブラウザでは保存機能を利用できません。';
    }
    update();
  });
}
