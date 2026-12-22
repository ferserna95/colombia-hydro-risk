// Draws data.json (ADR 0019). Rules and numbers come from Gold; this file only presents them.
const DAY = 86400000;
const STALE_DAYS = 4;
const C = { water: "#0072b2", fill: "#cfe4f1", forecast: "#c44f00", band: "#f7d9c4", high: "#a85a00", critical: "#a3300b" };
// Fuller is darker. The first step ends at 40%, where the risk level turns high.
const BLUES = ["#f5fafd", "#b3d6ec", "#74b3da", "#2f86bd", "#084f8c"];
const STEPS = [0.4, 0.55, 0.7, 0.85];
// The source writes names without accents.
const NAMES = {
  "Penol": "Peñol", "Agregado Bogota": "Bogotá system", "Urra1": "Urrá", "Calima1": "Calima", "Muna": "Muña", "Punchina": "Punchiná",
  "Riogrande2": "Riogrande II", "Amani": "Amaní", "Altoanchicaya": "Alto Anchicayá",
};
const label = (d) => NAMES[d.name] ?? d.name;
// Reservoirs named on the map, and the side the name goes on (-1 left, 1 right).
const LABELS = { "Penol": -1, "Agregado Bogota": -1, "Topocoro": -1, "El Quimbo": 1, "Salvajina": -1, "Urra1": 1, "Ituango": -1, "Esmeralda": 1 };
let years = 0;

const parse = d3.utcParse("%Y-%m-%d");
const long = d3.utcFormat("%-d %B %Y");
const short = d3.utcFormat("%-d %b %Y");
const pct = d3.format(".1%");
const pct0 = d3.format(".0%");
const signed = d3.format("+.1f");
const byId = (id) => document.getElementById(id);
const say = (id, text) => { byId(id).textContent = text; };
const sentence = (t) => t.charAt(0).toUpperCase() + t.slice(1);
const tip = byId("tip");

function showTip(event, text) {
  tip.textContent = text;
  tip.hidden = false;
  const box = tip.getBoundingClientRect();
  tip.style.left = `${Math.max(8, Math.min(event.clientX + 14, innerWidth - box.width - 8))}px`;
  tip.style.top = `${Math.max(8, event.clientY - box.height - 12)}px`;
}
const hideTip = () => { tip.hidden = true; };

function frame(id, height, margin, label) {
  const width = byId(id).clientWidth;
  const root = d3.select(`#${id}`);
  root.selectAll("svg").remove();
  const svg = root.append("svg").attr("viewBox", `0 0 ${width} ${height}`).attr("role", "img").attr("aria-label", label);
  return { svg, width, height, left: margin.left, right: width - margin.right, top: margin.top, bottom: height - margin.bottom };
}

function axes(f, x, y, yFormat, xFormat) {
  f.svg.append("g").attr("class", "grid").attr("transform", `translate(${f.left},0)`)
    .call(d3.axisLeft(y).ticks(5).tickSize(f.left - f.right).tickFormat(yFormat));
  f.svg.append("g").attr("transform", `translate(0,${f.bottom})`)
    .call(d3.axisBottom(x).ticks(Math.max(3, Math.floor(f.width / 110))).tickSizeOuter(0).tickFormat(xFormat));
}

function threshold(f, y, value, text, color) {
  f.svg.append("line").attr("x1", f.left).attr("x2", f.right).attr("y1", y(value)).attr("y2", y(value))
    .attr("stroke", color).attr("stroke-dasharray", "6 4").attr("stroke-width", 1.5);
  f.svg.append("text").attr("x", f.left + 6).attr("y", y(value) - 6).style("fill", color).text(text);
}

// A vertical line that follows the pointer and reads the nearest point.
function crosshair(f, x, points, text, y) {
  const rule = f.svg.append("line").attr("y1", f.top).attr("y2", f.bottom).attr("stroke", "#51626e").attr("display", "none");
  const dot = f.svg.append("circle").attr("r", 4.5).attr("fill", C.water).attr("stroke", "#fff").attr("stroke-width", 2).attr("display", "none");
  const nearest = d3.bisector((d) => d.date).center;
  f.svg.append("rect").attr("x", f.left).attr("y", f.top).attr("width", f.right - f.left).attr("height", f.bottom - f.top)
    .attr("fill", "transparent").style("touch-action", "pan-y")
    .on("pointermove pointerdown", (event) => {
      const d = points[nearest(points, x.invert(d3.pointer(event)[0]))];
      rule.attr("x1", x(d.date)).attr("x2", x(d.date)).attr("display", null);
      dot.attr("cx", x(d.date)).attr("cy", y(d.value)).attr("fill", d.color || C.water).attr("display", null);
      showTip(event, text(d));
    })
    .on("pointerleave", () => { rule.attr("display", "none"); dot.attr("display", "none"); hideTip(); });
}

function drawForecast(data, history) {
  const f = frame("forecast", 320, { top: 14, right: 16, bottom: 28, left: 44 }, byId("forecast-text").textContent);
  const start = history.at(-1);
  const past = history.filter((d) => d.date > start.date - 365 * DAY);
  const ahead = [
    { date: start.date, value: start.value, p10: start.value, p90: start.value },
    ...data.forecast.map((d) => ({ date: parse(d.day), value: d.p50, p10: d.p10, p90: d.p90, days: d.horizon_days, color: C.forecast })),
  ];
  const x = d3.scaleUtc([past[0].date, ahead.at(-1).date], [f.left, f.right]);
  const y = d3.scaleLinear([0, 1], [f.bottom, f.top]);
  axes(f, x, y, pct0, d3.utcFormat("%b %Y"));
  threshold(f, y, 0.4, "Below 40%: high risk", C.high);
  threshold(f, y, 0.3, "Below 30%: critical", C.critical);
  f.svg.append("path").datum(ahead).attr("fill", C.band).attr("d", d3.area((d) => x(d.date), (d) => y(d.p10), (d) => y(d.p90)));
  const line = d3.line((d) => x(d.date), (d) => y(d.value));
  f.svg.append("path").datum(past).attr("fill", "none").attr("stroke", C.water).attr("stroke-width", 2.5).attr("d", line);
  f.svg.append("path").datum(ahead).attr("fill", "none").attr("stroke", C.forecast).attr("stroke-width", 2.5).attr("stroke-dasharray", "7 5").attr("d", line);
  f.svg.append("g").selectAll("circle").data(ahead.slice(1)).join("circle").attr("cx", (d) => x(d.date)).attr("cy", (d) => y(d.value)).attr("r", 4).attr("fill", C.forecast);
  crosshair(f, x, [...past, ...ahead.slice(1)], (d) => d.days
    ? `${short(d.date)}, ${d.days} days ahead\nForecast ${pct0(d.value)} (${pct0(d.p10)} to ${pct0(d.p90)})`
    : `${short(d.date)}\nStorage ${pct(d.value)}`, y);
}

function drawSeason(data, history) {
  const f = frame("season", 320, { top: 14, right: 16, bottom: 28, left: 44 }, byId("season-text").textContent);
  const year = history.at(-1).date.getUTCFullYear();
  // Every year is drawn on the same leap-year calendar, so 29 February has a place.
  const place = d3.utcFormat("%m-%d");
  const on = (key) => parse(`2024-${key}`);
  const range = Object.entries(data.season.days).map(([key, v]) => ({ date: on(key), v }));
  const of = (y) => history.filter((d) => d.date.getUTCFullYear() === y).map((d) => ({ date: on(place(d.date)), value: d.value }));
  const [current, previous] = [of(year), of(year - 1)];
  const x = d3.scaleUtc([on("01-01"), on("12-31")], [f.left, f.right]);
  const y = d3.scaleLinear([0, 1], [f.bottom, f.top]);
  axes(f, x, y, pct0, d3.utcFormat("%b"));
  const path = (rows) => f.svg.append("path").datum(rows);
  const band = (lo, hi, color) => path(range).attr("fill", color).attr("d", d3.area((d) => x(d.date), (d) => y(d.v[lo]), (d) => y(d.v[hi])));
  band(0, 4, "#dcebf5");
  band(1, 3, "#a9d0e8");
  path(range).attr("fill", "none").attr("stroke", BLUES[4]).attr("stroke-width", 1.5).attr("stroke-dasharray", "5 4").attr("d", d3.line((d) => x(d.date), (d) => y(d.v[2])));
  const line = d3.line((d) => x(d.date), (d) => y(d.value));
  path(previous).attr("fill", "none").attr("stroke", "#6b7f8c").attr("stroke-width", 1.5).attr("d", line);
  path(current).attr("fill", "none").attr("stroke", C.water).attr("stroke-width", 3).attr("d", line);
  const end = current.at(-1);
  f.svg.append("circle").attr("cx", x(end.date)).attr("cy", y(end.value)).attr("r", 5).attr("fill", C.water).attr("stroke", "#fff").attr("stroke-width", 2);
  const find = (rows, date) => rows.find((d) => +d.date === +date)?.value;
  crosshair(f, x, range.map((d) => ({ ...d, value: find(current, d.date) ?? d.v[2] })), (d) => {
    const [a, b] = [find(current, d.date), find(previous, d.date)];
    return [d3.utcFormat("%-d %B")(d.date), a == null ? "" : `${year}: ${pct(a)}`, b == null ? "" : `${year - 1}: ${pct(b)}`,
      `Median: ${pct(d.v[2])}`, `Range: ${pct0(d.v[0])} to ${pct0(d.v[4])}`].filter(Boolean).join("\n");
  }, y);
}

function drawMap(data, map) {
  const width = byId("map").clientWidth;
  if (!width) return; // the interactive map has taken its place
  const side = Math.min(width, 480);
  const f = frame("map", width < 500 ? 460 : 560, { top: 0, right: 0, bottom: 0, left: 0 }, "Map of Colombia's reservoirs by storage level and size");
  const rows = data.reservoirs.filter((d) => map.reservoirs[d.name]).map((d) => ({ ...d, at: map.reservoirs[d.name] }));
  const shape = (rings) => ({ type: "MultiPolygon", coordinates: rings.map((r) => [r]) });
  const all = { type: "FeatureCollection", features: map.departments.map((d) => ({ type: "Feature", properties: { name: d.name }, geometry: shape(d.rings) })) };
  // Near the equator plain longitude and latitude are already close to true shape.
  const points = { type: "MultiPoint", coordinates: rows.map((d) => d.at) };
  const main = d3.geoIdentity().reflectY(true).fitExtent([[width * 0.13, 46], [width * 0.86, f.height - 46]], points);
  const color = d3.scaleThreshold(STEPS, BLUES);
  const radius = d3.scaleSqrt([0, d3.max(rows, (d) => d.capacity_gwh)], [3, side * 0.075]);
  f.svg.style("overflow", "hidden").style("border-radius", "12px");
  const land = (g, projection, stroke) => g.selectAll("path").data(all.features).join("path").attr("d", d3.geoPath(projection)).attr("fill", "#d9e9f4").attr("stroke", stroke);
  f.svg.append("rect").attr("width", width).attr("height", f.height).attr("fill", "#f1f5f7");
  land(f.svg.append("g"), main, "#ffffff");

  const spot = f.svg.append("g").selectAll("circle").data(d3.sort(rows, (d) => -d.capacity_gwh)).join("circle")
    .attr("cx", (d) => main(d.at)[0]).attr("cy", (d) => main(d.at)[1]).attr("r", (d) => radius(d.capacity_gwh))
    .attr("fill", (d) => color(d.level)).attr("fill-opacity", 0.92).attr("stroke", BLUES[4]).attr("stroke-width", 1.2);
  spot.on("pointermove pointerdown", function (event, d) {
    spot.attr("stroke-width", 1.2);
    d3.select(this).attr("stroke-width", 3);
    showTip(event, `${label(d)}, ${d.region}\n${pct(d.level)} full\nCapacity ${d3.format(",.0f")(d.capacity_gwh)} GWh`);
  }).on("pointerleave", () => { spot.attr("stroke-width", 1.2); hideTip(); });

  f.svg.append("g").selectAll("text").data(rows.filter((d) => LABELS[d.name])).join("text").attr("class", "strong halo")
    .attr("x", (d) => main(d.at)[0] + LABELS[d.name] * (radius(d.capacity_gwh) + 5)).attr("y", (d) => main(d.at)[1]).attr("dy", ".35em")
    .attr("text-anchor", (d) => (LABELS[d.name] < 0 ? "end" : "start")).text(label);

  // Where this view sits in the country.
  const w = side * 0.2;
  const h = w * 1.35;
  const inset = f.svg.append("g").attr("transform", `translate(${width - w - 10},${f.height - h - 10})`);
  inset.append("rect").attr("width", w).attr("height", h).attr("rx", 6).attr("fill", "#fff").attr("stroke", "#b9cfdd");
  const small = d3.geoIdentity().reflectY(true).fitExtent([[5, 5], [w - 5, h - 5]], all);
  inset.append("g").selectAll("path").data(all.features).join("path").attr("d", d3.geoPath(small)).attr("fill", BLUES[1]).attr("stroke", BLUES[1]);
  const [x0, y0] = small(main.invert([0, 0]));
  const [x1, y1] = small(main.invert([width, f.height]));
  inset.append("rect").attr("x", x0).attr("y", y0).attr("width", x1 - x0).attr("height", y1 - y0).attr("fill", "none").attr("stroke", BLUES[4]).attr("stroke-width", 1.5);

  const names = ["Below 40%", "40 to 55%", "55 to 70%", "70 to 85%", "Above 85%"];
  const key = d3.select("#map-scale").selectAll("li").data(names).join("li").text("");
  key.append("i").style("background", (d, i) => BLUES[i]);
  key.append("span").text(String);
}

function drawHistory(data, all) {
  const from = years ? d3.utcYear.offset(all.at(-1).date, -years) : all[0].date;
  const history = all.filter((d) => d.date >= from);
  const f = frame("history", 320, { top: 14, right: 16, bottom: 28, left: 44 }, byId("history-text").textContent);
  const x = d3.scaleUtc(d3.extent(history, (d) => d.date), [f.left, f.right]);
  const y = d3.scaleLinear([0, 1], [f.bottom, f.top]);
  axes(f, x, y, pct0, d3.utcFormat(years === 1 ? "%b %Y" : "%Y"));
  // Leave a gap where the source has no usable data for more than a week.
  const series = history.flatMap((d, i) => (i && d.date - history[i - 1].date > 7 * DAY ? [{ date: d.date, value: null }, d] : [d]));
  const known = (d) => d.value != null;
  f.svg.append("path").datum(series).attr("fill", C.fill).attr("d", d3.area((d) => x(d.date), y(0), (d) => y(d.value)).defined(known));
  f.svg.append("path").datum(series).attr("fill", "none").attr("stroke", C.water).attr("stroke-width", 1.4).attr("d", d3.line((d) => x(d.date), (d) => y(d.value)).defined(known));
  threshold(f, y, 0.4, "", C.high);
  threshold(f, y, 0.3, "", C.critical);
  const low = d3.least(history, (d) => d.value);
  f.svg.append("circle").attr("cx", x(low.date)).attr("cy", y(low.value)).attr("r", 5).attr("fill", C.critical).attr("stroke", "#fff").attr("stroke-width", 2);
  const flip = x(low.date) > f.width / 2;
  f.svg.append("text").attr("class", "strong").attr("x", x(low.date) + (flip ? -10 : 10)).attr("y", y(low.value) + 20).attr("text-anchor", flip ? "end" : "start")
    .text(`${pct(low.value)}, ${short(low.date)}`);
  crosshair(f, x, history, (d) => `${short(d.date)}\nStorage ${pct(d.value)}`, y);
}

function drawReservoirs(data) {
  const rows = data.reservoirs.slice(0, 12).sort((a, b) => a.level - b.level);
  const f = frame("reservoirs", rows.length * 27 + 34, { top: 4, right: 44, bottom: 26, left: 128 }, "Storage of the twelve largest reservoirs, lowest first");
  const x = d3.scaleLinear([0, Math.max(1, d3.max(rows, (d) => Math.max(d.level, d.level_year_ago ?? 0)))], [f.left, f.right]);
  const y = d3.scaleBand(rows.map((d) => d.name), [f.top, f.bottom]).padding(0.32);
  f.svg.append("g").attr("transform", `translate(0,${f.bottom})`).call(d3.axisBottom(x).ticks(4).tickSizeOuter(0).tickFormat(pct0));
  const row = f.svg.append("g").selectAll("g").data(rows).join("g").attr("transform", (d) => `translate(0,${y(d.name)})`);
  const h = y.bandwidth();
  row.append("rect").attr("x", f.left).attr("width", (d) => Math.max(1, x(d.level) - f.left)).attr("height", h).attr("rx", 2).attr("fill", (d) => (d.level < 0.4 ? C.forecast : C.water));
  row.filter((d) => d.level_year_ago != null).append("rect").attr("x", (d) => x(d.level_year_ago) - 1.5).attr("y", -3).attr("width", 3).attr("height", h + 6).attr("fill", "#14242f");
  row.append("text").attr("x", f.left - 8).attr("y", h / 2).attr("dy", ".35em").attr("text-anchor", "end").text(label);
  row.append("text").attr("class", "strong").attr("x", f.right + 8).attr("y", h / 2).attr("dy", ".35em").text((d) => pct0(d.level));
  row.append("rect").attr("width", f.width).attr("y", -4).attr("height", h + 8).attr("fill", "transparent")
    .on("pointermove pointerdown", (event, d) => showTip(event, `${label(d)}, ${d.region}\nNow ${pct(d.level)}${d.level_year_ago == null ? "" : `, a year ago ${pct(d.level_year_ago)}`}\nCapacity ${d3.format(",.0f")(d.capacity_gwh)} GWh`))
    .on("pointerleave", hideTip);
}

function drawPrices(data) {
  const rows = data.prices.map((d) => ({ date: parse(d.month), value: d.spot, scarcity: d.scarcity }));
  const f = frame("prices", 330, { top: 14, right: 14, bottom: 28, left: 46 }, "Monthly average spot price against the scarcity price since 2013");
  const x = d3.scaleUtc(d3.extent(rows, (d) => d.date), [f.left, f.right]);
  const y = d3.scaleLinear([0, d3.max(rows, (d) => Math.max(d.value, d.scarcity ?? 0))], [f.bottom, f.top]).nice();
  axes(f, x, y, d3.format(","), d3.utcFormat("%Y"));
  f.svg.append("path").datum(rows.filter((d) => d.scarcity != null)).attr("fill", "none").attr("stroke", C.forecast).attr("stroke-width", 2).attr("stroke-dasharray", "6 4").attr("d", d3.line((d) => x(d.date), (d) => y(d.scarcity)));
  f.svg.append("path").datum(rows).attr("fill", "none").attr("stroke", C.water).attr("stroke-width", 2).attr("d", d3.line((d) => x(d.date), (d) => y(d.value)));
  const n = d3.format(",.0f");
  crosshair(f, x, rows, (d) => `${d3.utcFormat("%B %Y")(d.date)}\nSpot ${n(d.value)} COP/kWh${d.scarcity == null ? "" : `\nScarcity ${n(d.scarcity)} COP/kWh`}`, y);
}

function drawReasons(data) {
  const all = data.reasons.map((d) => ({ name: d.input.replace("Nino", "Niño"), value: d.contribution * 100 }));
  const rows = all.slice(0, 5);
  if (all.length > 5) rows.push({ name: "All other inputs", value: d3.sum(all.slice(5), (d) => d.value) });
  const f = frame("reasons", rows.length * 50 + 6, { top: 2, right: 48, bottom: 4, left: 48 }, "Contribution of each input to the 56-day forecast, in percentage points");
  const x = d3.scaleLinear([Math.min(0, d3.min(rows, (d) => d.value)), Math.max(0, d3.max(rows, (d) => d.value))], [f.left, f.right]);
  const row = f.svg.append("g").selectAll("g").data(rows).join("g").attr("transform", (d, i) => `translate(0,${f.top + i * 50})`);
  row.append("text").attr("y", 14).text((d) => d.name);
  row.append("rect").attr("x", (d) => Math.min(x(0), x(d.value))).attr("y", 21).attr("height", 16).attr("rx", 2)
    .attr("width", (d) => Math.max(1, Math.abs(x(d.value) - x(0)))).attr("fill", (d) => (d.value < 0 ? C.forecast : C.water));
  row.append("text").attr("class", "strong").attr("y", 33).attr("x", (d) => x(d.value) + (d.value < 0 ? -6 : 6)).attr("text-anchor", (d) => (d.value < 0 ? "end" : "start")).text((d) => signed(d.value));
  f.svg.append("line").attr("x1", x(0)).attr("x2", x(0)).attr("y1", 18).attr("y2", f.bottom).attr("stroke", "#51626e");
}

function table(id, head, rows) {
  const t = d3.select(`#${id}`);
  t.append("thead").append("tr").selectAll("th").data(head).join("th").attr("scope", "col").text(String);
  t.append("tbody").selectAll("tr").data(rows).join("tr").selectAll("td").data((r) => r).join("td")
    .attr("class", (c) => c.best ? "best" : null).text((c) => c.text ?? c);
}

function fill(data, history) {
  const { now } = data;
  const asOf = parse(now.as_of);
  byId("risk").dataset.level = now.risk_level;
  say("risk-level", sentence(now.risk_level));
  const lower = now.percentile == null ? "" : ` That is lower than on the same date in ${pct0(1 - now.percentile)} of earlier years.`;
  say("context", `On ${long(asOf)} the country's reservoirs were at ${pct(now.level)} of capacity.${lower}`);
  say("drivers", now.risk_drivers ? `What raises the risk: ${now.risk_drivers.replaceAll(", ", "; ")}.` : "No risk factor is active.");

  const price = data.prices.at(-1);
  const kpis = [
    ["Storage", pct(now.level), "", now.level_year_ago == null ? "" : `${pct(now.level_year_ago)} a year earlier`],
    ["River inflows, last 30 days", pct0(now.inflow_ratio_30d), "of normal", "Against the historical mean"],
    ["El Niño index (ONI)", d3.format("+.2f")(now.oni), "°C", now.oni >= 0.5 ? "El Niño starts at +0.5" : now.oni <= -0.5 ? "La Niña conditions" : "Neutral"],
    ["Spot price this month", d3.format(",.0f")(price.spot), "COP/kWh", `Average to ${short(parse(price.last_day))}`],
  ];
  const card = d3.select("#kpis").selectAll("div").data(kpis).join("div");
  card.append("dt").text((d) => d[0]);
  card.append("dd").attr("class", "value").text((d) => `${d[1]} `).append("small").text((d) => d[2]);
  card.append("dd").attr("class", "note").text((d) => d[3]);

  const last = data.forecast.at(-1);
  say("forecast-text", `Storage is expected to be near ${pct0(last.p50)} by ${long(parse(last.day))}, most likely between ${pct0(last.p10)} and ${pct0(last.p90)}.`);
  say("history-text", `The lowest point was ${pct(data.lowest.level)} on ${long(parse(data.lowest.day))}. Dashed lines mark 40% (high risk) and 30% (critical). The gap in early 2002 has incomplete data.`);
  const key = now.as_of.slice(5);
  const usual = (data.season.days[key] ?? data.season.days["02-28"])[2];
  const gap = (now.level - usual) * 100;
  say("season-text", `On ${d3.utcFormat("%-d %B")(asOf)} storage is usually near ${pct(usual)}. This year it is ${Math.abs(gap).toFixed(1)} points ${gap < 0 ? "lower" : "higher"}. Earlier years: ${data.season.first_year} to ${data.season.last_year}.`);
  say("season-this", asOf.getUTCFullYear());
  say("season-last", asOf.getUTCFullYear() - 1);
  say("reasons-text", `Percentage points each input adds to or takes from the forecast for ${long(parse(last.day))}.`);

  const pp = (v) => (v * 100).toFixed(1);
  table("skill", ["Days ahead", "This model", "Usual for the season", "No change"], data.skill.map((d) => [
    String(d.horizon_days), { text: pp(d.mae_model), best: true }, pp(d.mae_climatology), pp(d.mae_persistence)]));
  table("sources", ["Source", "Newest data", "Usual delay, at most", "Status"], data.sources.map((d) => [
    d.source.replace("NOAA ONI", "NOAA El Niño index"), short(parse(d.latest_date)), `${d.max_delay_days} days`, d.status === "fresh" ? "On time" : "Late"]));
  say("built", `Page built ${short(new Date(data.generated_at))}.`);

  const age = Math.floor((Date.now() - asOf) / DAY);
  if (age > STALE_DAYS) {
    say("notice", `The newest data here is ${age} days old. The daily update may have stopped, so read this as the situation on ${long(asOf)}.`);
    byId("notice").hidden = false;
  }
}

function saveCsv(name, data, history) {
  const rows = name === "history" ? history.map((d) => ({ day: d3.utcFormat("%Y-%m-%d")(d.date), level: d.value })) : data[name];
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([d3.csvFormat(rows)], { type: "text/csv" }));
  link.download = `colombia-hydro-risk-${name}-${data.now.as_of}.csv`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

function connect(data, history) {
  d3.selectAll("[data-csv]").on("click", (event) => saveCsv(event.currentTarget.dataset.csv, data, history));
  const periods = d3.selectAll("[data-years]");
  periods.on("click", (event) => {
    years = Number(event.currentTarget.dataset.years);
    periods.attr("aria-pressed", function () { return this === event.currentTarget; });
    drawHistory(data, history);
  });
}

function draw(data, history, map) {
  drawForecast(data, history);
  drawSeason(data, history);
  drawMap(data, map);
  drawHistory(data, history);
  drawReservoirs(data);
  drawPrices(data);
  drawReasons(data);
}

async function main() {
  const [data, map] = await Promise.all(["data.json", "map.json"].map(async (file) => {
    const response = await fetch(file, { cache: "no-cache" });
    if (!response.ok) throw new Error(`${file}: HTTP ${response.status}`);
    return response.json();
  }));
  const first = parse(data.history.start);
  const history = data.history.levels.map((value, i) => ({ date: new Date(+first + i * DAY), value })).filter((d) => d.value != null);
  fill(data, history);
  draw(data, history, map);
  connect(data, history);
  watchMap(data, map.reservoirs);
  let width = innerWidth;
  addEventListener("resize", () => { if (innerWidth !== width) { width = innerWidth; draw(data, history, map); } });
}

main().catch((error) => {
  console.error(error);
  say("risk-level", "No data");
  say("notice", "The data could not be loaded. Reload the page, or see the latest charts in the GitHub repository.");
  byId("notice").hidden = false;
});
