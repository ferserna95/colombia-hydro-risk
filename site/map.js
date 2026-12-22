// Interactive reservoir map: relief, rivers and real reservoir outlines, with one tank per reservoir filled to its level.
// Loaded only when the reader gets near it. If anything fails, the drawing from app.js stays in place.
const LIB = "https://cdn.jsdelivr.net/npm/maplibre-gl@5.24.2/dist/maplibre-gl";
const LIB_JS = "sha384-X6kbdejl82fAIaiA17OIV7LfhWyT6rQvwuUjE6h1+vcrMM+DMjVkzy6lgHDrNksF";
const LIB_CSS = "sha384-uTttxo/aOKbdE5RlD/SPzSDoDmNvGlUYPjONi2MN/b7c9HPSvW07OIuyP7uL6jxK";
const RELIEF = {
  type: "raster-dem", encoding: "terrarium", tileSize: 256, maxzoom: 12,
  tiles: ["https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"],
  attribution: 'Relief: <a href="https://registry.opendata.aws/terrain-tiles/">Terrain Tiles</a>, SRTM courtesy of USGS',
};

function addAsset(tag, attributes) {
  return new Promise((resolve, reject) => {
    const node = Object.assign(document.createElement(tag), attributes, { crossOrigin: "anonymous", onload: resolve, onerror: reject });
    document.head.append(node);
  });
}

function mapStyle() {
  const base = (id, type, layer, paint, more = {}) => ({ id, type, source: "base", "source-layer": layer, paint, ...more });
  const onLand = (level) => ["all", ["==", ["get", "admin_level"], level], ["!=", ["get", "maritime"], 1]];
  const font = { "text-font": ["Noto Sans Regular"], "text-field": ["coalesce", ["get", "name:es"], ["get", "name"]] };
  const halo = { "text-color": "#3d6480", "text-halo-color": "#ffffff", "text-halo-width": 1.4 };
  return {
    version: 8,
    glyphs: "https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf",
    sources: { base: { type: "vector", url: "https://tiles.openfreemap.org/planet" }, relief: RELIEF, ground: RELIEF },
    layers: [
      { id: "land", type: "background", paint: { "background-color": "#e4eff7" } },
      { id: "relief", type: "hillshade", source: "relief", paint: {
        "hillshade-shadow-color": "#3f7ba6", "hillshade-highlight-color": "#ffffff", "hillshade-accent-color": "#7fb0d2", "hillshade-exaggeration": 0.55 } },
      base("sea", "fill", "water", { "fill-color": "#8fbfde" }, { filter: ["==", ["get", "class"], "ocean"] }),
      base("rivers", "line", "waterway", { "line-color": "#3f94c6", "line-opacity": 0.8,
        "line-width": ["interpolate", ["linear"], ["zoom"], 5, 0.6, 9, 1.4, 13, 3] }, { filter: ["==", ["get", "class"], "river"] }),
      base("lakes", "fill", "water", { "fill-color": "#0b66a8", "fill-outline-color": "#084f8c" }, { filter: ["!=", ["get", "class"], "ocean"] }),
      base("departments", "line", "boundary", { "line-color": "#5f8fae", "line-width": 0.8, "line-dasharray": [3, 2] }, { filter: onLand(4) }),
      base("countries", "line", "boundary", { "line-color": "#2d5f80", "line-width": 1.6 }, { filter: onLand(2) }),
      base("roads", "line", "transportation", { "line-color": "#ffffff", "line-width": 1.2, "line-opacity": 0.8 },
        { minzoom: 9, filter: ["match", ["get", "class"], ["motorway", "trunk", "primary"], true, false] }),
      base("cities", "symbol", "place", halo, { filter: ["all", ["==", ["get", "class"], "city"], ["<=", ["get", "rank"], 6]], layout: { ...font, "text-size": 12 } }),
      base("towns", "symbol", "place", halo, { minzoom: 9.5, filter: ["==", ["get", "class"], "town"], layout: { ...font, "text-size": 11.5 } }),
    ],
  };
}

// The names that still fit on a phone.
const MAIN = ["Penol", "Agregado Bogota", "El Quimbo", "Urra1"];

// A round tank: the water line is at the level, and the shade follows the same scale as the legend.
function tank(d, radius, color, id) {
  const size = radius * 2;
  const top = size * (1 - Math.min(1, d.level));
  const wave = `M0 ${top} q${size / 8} ${-size / 14} ${size / 4} 0 t${size / 4} 0 t${size / 4} 0 t${size / 4} 0 V${size} H0 Z`;
  const node = document.createElement("button");
  node.type = "button";
  node.className = "tank";
  node.innerHTML = `<svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" aria-hidden="true">
    <circle cx="${radius}" cy="${radius}" r="${radius}" fill="#ffffff" fill-opacity="0.92"/>
    <clipPath id="${id}"><circle cx="${radius}" cy="${radius}" r="${radius - 1}"/></clipPath>
    <path d="${wave}" fill="${color}" clip-path="url(#${id})"/>
    <circle cx="${radius}" cy="${radius}" r="${radius - 1}" fill="none" stroke="#084f8c" stroke-width="2"/></svg><span class="tag"></span>`;
  node.querySelector(".tag").textContent = `${label(d)} ${pct0(d.level)}`;
  node.setAttribute("aria-label", `${label(d)}: ${pct0(d.level)} full. Zoom in.`);
  return node;
}

async function liveMap(data, places) {
  await Promise.all([
    addAsset("link", { rel: "stylesheet", href: `${LIB}.css`, integrity: LIB_CSS }),
    addAsset("script", { src: `${LIB}.js`, integrity: LIB_JS }),
  ]);
  const box = byId("live");
  const rows = data.reservoirs.filter((d) => places[d.name]).map((d) => ({ ...d, at: places[d.name] }));
  const bounds = rows.reduce((b, d) => b.extend(d.at), new maplibregl.LngLatBounds(rows[0].at, rows[0].at));
  const home = { padding: { top: 34, bottom: 40, left: 90, right: 60 }, pitch: 0, bearing: 0 };
  const map = new maplibregl.Map({
    container: box, style: mapStyle(), bounds, fitBoundsOptions: home, minZoom: 4, maxZoom: 14, maxPitch: 65,
    maxBounds: [[-88, -8], [-62, 16]], cooperativeGestures: true, attributionControl: { compact: true },
  });
  map.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), "top-right");
  map.addControl(new maplibregl.FullscreenControl(), "top-right");
  map.addControl(new maplibregl.ScaleControl(), "bottom-left");
  await new Promise((resolve, reject) => { map.once("load", resolve); setTimeout(() => reject(new Error("map timed out")), 20000); })
    .catch((error) => { map.remove(); throw error; });
  map.setTerrain({ source: "ground", exaggeration: 1.3 });

  const color = d3.scaleThreshold(STEPS, BLUES.with(0, "#8cc3e3"));
  const radius = d3.scaleSqrt([0, d3.max(rows, (d) => d.capacity_gwh)], [8, box.clientWidth < 500 ? 22 : 34]);
  const chosen = byId("chosen");
  const pick = byId("pick");
  const open = (d) => {
    pick.value = d.name;
    chosen.hidden = false;
    chosen.replaceChildren(...[
      ["strong", `${label(d)}, ${d.region}`], ["span", `${pct(d.level)} full`],
      ["span", d.level_year_ago == null ? "" : `${pct(d.level_year_ago)} a year ago`],
      ["span", `Stores up to ${d3.format(",.0f")(d.capacity_gwh)} GWh`],
    ].filter(([, text]) => text).map(([tag, text]) => Object.assign(document.createElement(tag), { textContent: text })));
    map.flyTo({ center: d.at, zoom: 11, pitch: 50, bearing: -15, duration: 2600 });
  };
  const back = () => { pick.value = ""; chosen.hidden = true; map.fitBounds(bounds, { ...home, duration: 1800 }); };

  d3.sort(rows, (d) => -d.capacity_gwh).forEach((d, i) => {
    const node = tank(d, radius(d.capacity_gwh), color(d.level), `tank-${i}`);
    if (d.name in LABELS) node.classList.add("named", LABELS[d.name] < 0 ? "left" : "right");
    node.classList.toggle("main", MAIN.includes(d.name));
    node.style.zIndex = i + 1;
    node.addEventListener("click", () => open(d));
    new maplibregl.Marker({ element: node }).setLngLat(d.at).addTo(map);
  });
  const names = () => box.classList.toggle("near", map.getZoom() >= 7.6);
  map.on("zoom", names);
  names();

  pick.append(...d3.sort(rows, (d) => label(d)).map((d) => new Option(label(d), d.name)));
  pick.addEventListener("change", () => { const d = rows.find((r) => r.name === pick.value); if (d) open(d); else back(); });
  byId("home").addEventListener("click", back);
  byId("map").hidden = true;
  say("map-text", "Each tank is a reservoir, filled to its level today. The larger the tank, the more energy it can store. Choose one to fly to it.");
  byId("map-tools").hidden = false;
  box.querySelector(".maplibregl-ctrl-attrib")?.classList.remove("maplibregl-compact-show"); // still one tap away, and in the footer
  box.classList.add("ready");
  return map;
}

// Called by app.js once the data is ready.
function watchMap(data, places) {
  const box = byId("live");
  const seen = new IntersectionObserver((entries) => {
    if (!entries.some((e) => e.isIntersecting)) return;
    seen.disconnect();
    liveMap(data, places).catch((error) => { console.warn("Interactive map not available:", error); box.remove(); });
  }, { rootMargin: "600px" });
  seen.observe(byId("map-area"));
}
