// CampusTwin viewer entry point: loads the campus + a scenario replay, wires the UI.
import { createCampusScene, TYPE_COLORS } from "./scene.js";
import { Crowd, PURPOSE_COLORS, PURPOSE_LABELS } from "./agents.js";

const $ = (s) => document.querySelector(s);
const fmt = (n) => Number(n).toLocaleString("en-IN");
const hhmm = (sec) => `${String(Math.floor(sec / 3600)).padStart(2, "0")}:${String(Math.floor((sec % 3600) / 60)).padStart(2, "0")}`;
const toSec = (s) => s.split(":").reduce((h, m) => h * 3600 + m * 60);
const TYPE_LABELS = {
  academic: "Academic", library: "Library", admin: "Admin", canteen: "Canteen", hostel: "Hostel",
  staff_housing: "Staff housing", utility: "Utility", other: "Other",
};

// ---------- load data ----------
const params = new URLSearchParams(location.search);
const scenario = params.get("scenario") ?? "normal_day";
const campus = await (await fetch("../data/campus.json")).json();
const replay = await fetch(`../output/runs/${scenario}/replay.json`).then((r) => (r.ok ? r.json() : null)).catch(() => null);

const view = createCampusScene($("#stage"), campus);
$("#attrib").innerHTML = campus.meta.attribution.replace("OpenStreetMap contributors",
  '<a href="https://www.openstreetmap.org/copyright" target="_blank">OpenStreetMap contributors</a>');
setTimeout(() => $("#loader").classList.add("done"), 300);

const crowd = replay ? new Crowd(view.scene, replay) : null;
if (crowd) view.layers.people = crowd.mesh;

// ---------- layers ----------
const LAYERS = [
  ["people", "People"], ["buildings", "Campus buildings"], ["colorByUse", "Colour by use", false],
  ["labels", "Labels"], ["trees", "Trees"], ["context", "Surroundings"], ["roads", "Roads & paths"],
  ["green", "Green & sports"], ["gates", "Gates"], ["venues", "Food & clinic"], ["zones", "Assembly points & bus bay"],
];
for (const [key, name, initial = true] of LAYERS) {
  if (key === "people" && !crowd) continue;
  const el = document.createElement("div");
  el.className = `toggle ${initial ? "on" : ""}`;
  el.innerHTML = `<span>${name}</span><span class="switch"></span>`;
  el.onclick = () => {
    const on = el.classList.toggle("on");
    if (key === "colorByUse") return view.setColorMode(on ? "use" : "real");
    view.layers[key].visible = on;
    if (key === "labels") document.body.classList.toggle("labels-off", !on);
  };
  $("#layers").append(el);
}

// ---------- legends ----------
const counts = {};
for (const b of campus.buildings) counts[b.type] = (counts[b.type] ?? 0) + 1;
$("#legend").innerHTML = Object.entries(counts).sort((a, b) => b[1] - a[1]).map(([t, n]) =>
  `<li><span class="sw" style="background:${TYPE_COLORS[t]};color:${TYPE_COLORS[t]}"></span>${TYPE_LABELS[t] ?? t}<span class="n">${n}</span></li>`).join("");
$("#people-legend").innerHTML = crowd
  ? PURPOSE_LABELS.map((l, i) => `<li><span class="sw" style="background:${PURPOSE_COLORS[i]};color:${PURPOSE_COLORS[i]}"></span>${l}<span class="n" id="pl-${i}">0</span></li>`).join("") +
    `<li><span class="sw" style="background:#f4f1ea;color:#f4f1ea"></span>Standing outdoors<span class="n" id="pl-out">0</span></li>`
  : `<li style="color:var(--muted)">No replay found — run <span class="mono">scripts/run_normal_day.py</span></li>`;

// ---------- info panel ----------
const swatch = (t) => `<span class="sw" style="background:${TYPE_COLORS[t]}"></span>`;
const placeIndex = new Map((replay?.places ?? []).map((p, i) => [p.id, i]));
let panel = "summary", selectedBuilding = null;

function showSummary() {
  panel = "summary";
  const b = campus.buildings;
  $("#info").innerHTML = `
    <h2>${crowd ? "Normal day · live" : "Campus overview"}</h2>
    <div class="info-title">${campus.meta.name}</div>
    <div class="info-sub"><span class="chip">${campus.meta.schematic ? "Schematic layout" : "OSM footprints"}</span>
      <span class="chip warn">Synthetic agents</span></div>
    <div class="stats">
      <div class="stat"><div class="k">On campus</div><div class="v" id="s-on">–</div></div>
      <div class="stat"><div class="k">Walking now</div><div class="v" id="s-walk">–</div></div>
      <div class="stat"><div class="k">Indoors</div><div class="v" id="s-in">–</div></div>
      <div class="stat"><div class="k">Outdoors</div><div class="v" id="s-out">–</div></div>
    </div>
    <div class="chart"><div class="hd"><b>Today</b><span id="s-peak"></span></div>
      <div class="hd"><span><span class="key" style="--c:#7c9cff;margin:0">on campus</span><span class="key" style="--c:#4fe3c1">walking</span></span></div>
      <canvas id="day-chart"></canvas></div>
    <div class="list">${b.map((x, i) => `
      <div class="row" data-i="${i}">${swatch(x.type)}<div class="meta"><div style="display:flex;gap:8px">
        <span class="nm">${x.name}</span><span class="cap" id="occ-${i}">0 / ${fmt(x.capacity)}</span></div>
        <div class="bar" id="bar-${i}"><div style="width:0"></div></div></div></div>`).join("")}
    </div>
    <div class="foot"><b>*</b> ${campus.meta.note} ${replay ? replay.meta.note : ""}</div>`;
  $("#info").querySelectorAll(".row").forEach((r) => {
    const mesh = view.buildingMeshes[+r.dataset.i];
    r.onclick = () => select(mesh);
    r.onmouseenter = () => view.setHovered(mesh);
    r.onmouseleave = () => view.setHovered(null);
  });
  drawChart();
}

function showBuilding(b) {
  panel = "building";
  const a = new Set(b.assumed);
  const stat = (k, v, key, unit = "", id = "") => `<div class="stat ${a.has(key) || a.has("all") ? "assumed" : ""}">
    <div class="k">${k}</div><div class="v" ${id ? `id="${id}"` : ""}>${v}${unit ? `<small>${unit}</small>` : ""}</div></div>`;
  $("#info").innerHTML = `
    <button class="back" id="back">← Campus overview</button>
    <div class="info-title">${b.name}</div>
    <div class="info-sub">
      <span class="chip">${swatch(b.type)}${TYPE_LABELS[b.type] ?? b.type}</span>
      <span class="chip">${b.source === "schematic" ? "Schematic" : `OSM ${b.osm_id}`}</span>
      ${b.assumed.length ? `<span class="chip warn">Assumed: ${b.assumed.join(", ")}</span>` : ""}
    </div>
    <div class="stats">
      ${crowd ? stat("Inside now", "0", "", "", "b-occ") : ""}
      ${crowd ? stat("Load", "0", "capacity", "%", "b-load") : ""}
      ${stat("Storeys", b.levels, "levels")}
      ${stat("Height", b.height.toFixed(0), "levels", "m")}
      ${stat("Footprint", fmt(b.area_m2), "", "m²")}
      ${stat("Capacity", fmt(b.capacity), "capacity", "people")}
    </div>
    <div class="foot">Centre <span class="mono">x ${b.center[0]} · y ${b.center[1]} m</span>.
      Edit use, storeys or capacity in <span class="mono">data/campus_overrides.yaml</span>.</div>`;
  $("#back").onclick = () => select(null);
}

function select(mesh) {
  view.setSelected(mesh);
  selectedBuilding = mesh?.userData.building ?? null;
  if (mesh) { showBuilding(selectedBuilding); view.focusBuilding(selectedBuilding); }
  else showSummary();
}

// ---------- day chart ----------
let curve = null;
function drawChart() {
  const cv = $("#day-chart");
  if (!cv || !curve) return;
  const dpr = devicePixelRatio, w = cv.clientWidth, h = cv.clientHeight;
  if (cv.width !== w * dpr) { cv.width = w * dpr; cv.height = h * dpr; }
  const g = cv.getContext("2d");
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, w, h);
  const max = Math.max(...curve.on, 1), n = curve.on.length;
  const yOf = (v) => h - (v / max) * (h - 6);
  const area = (arr, color) => {
    const grad = g.createLinearGradient(0, 0, 0, h);
    grad.addColorStop(0, color + "88"); grad.addColorStop(1, color + "00");
    g.beginPath(); g.moveTo(0, h);
    arr.forEach((v, i) => g.lineTo((i / (n - 1)) * w, yOf(v)));
    g.lineTo(w, h); g.closePath(); g.fillStyle = grad; g.fill();
    g.beginPath();
    arr.forEach((v, i) => g[i ? "lineTo" : "moveTo"]((i / (n - 1)) * w, yOf(v)));
    g.strokeStyle = color; g.lineWidth = 1.5; g.setLineDash([]); g.stroke();
  };
  area(curve.on, "#7c9cff");
  area(curve.walk, "#4fe3c1");
  const x = ((T - curve.d0) / (curve.d1 - curve.d0)) * w;   // "now" marker
  g.strokeStyle = "rgba(255,255,255,.75)"; g.setLineDash([3, 3]); g.lineWidth = 1;
  g.beginPath(); g.moveTo(x, 0); g.lineTo(x, h); g.stroke();
  const peak = curve.on.indexOf(max);
  $("#s-peak").textContent = `peak ${fmt(max)} at ${hhmm(curve.d0 + peak * curve.bin)}`;
}

// ---------- live stats (4× per second) ----------
function occOf(b) {
  const pi = placeIndex.get(b.id);
  return pi === undefined ? 0 : crowd.occupancy[pi];
}
function refreshStats() {
  if (!crowd) return;
  const st = crowd.stats;
  PURPOSE_LABELS.forEach((_, i) => ($(`#pl-${i}`).textContent = fmt(st.byPurpose[i])));
  $("#pl-out").textContent = fmt(st.outdoors);
  if (panel === "summary") {
    $("#s-on").textContent = fmt(st.onCampus);
    $("#s-walk").textContent = fmt(st.walking);
    $("#s-in").textContent = fmt(st.inside);
    $("#s-out").textContent = fmt(st.outdoors);
    campus.buildings.forEach((b, i) => {
      const occ = occOf(b), pct = b.capacity ? Math.min(100, (occ / b.capacity) * 100) : 0;
      $(`#occ-${i}`).textContent = `${fmt(occ)} / ${fmt(b.capacity)}`;
      const bar = $(`#bar-${i}`);
      bar.firstElementChild.style.width = `${pct}%`;
      bar.classList.toggle("hot", pct > 85);
    });
    drawChart();
  } else if (selectedBuilding) {
    const occ = occOf(selectedBuilding);
    $("#b-occ").textContent = fmt(occ);
    $("#b-load").innerHTML = `${selectedBuilding.capacity ? Math.round((occ / selectedBuilding.capacity) * 100) : 0}<small>%</small>`;
  }
}

// ---------- player: clock, timeline, speed, population ----------
const [D0, D1] = replay?.meta.day ?? [6.5 * 3600, 19.5 * 3600];
let T = 8 * 3600, speed = 60, playing = false;
const scrub = $("#scrub");
Object.assign(scrub, { min: D0, max: D1 });

// teaching periods (blue) and lunch (amber) drawn above the timeline
const pct = (s) => ((s - D0) / (D1 - D0)) * 100;
if (replay) {
  const span = (a, b, cls = "") => `<span class="${cls}" style="left:${pct(toSec(a))}%;width:${pct(toSec(b)) - pct(toSec(a))}%"></span>`;
  $("#ticks").innerHTML = replay.meta.periods.map(([a, b]) => span(a, b)).join("") + span(...replay.meta.lunch, "lunch");
}

function phaseOf(t) {
  if (!replay) return "";
  const ps = replay.meta.periods.map(([a, b]) => [toSec(a), toSec(b)]);
  const [l0, l1] = replay.meta.lunch.map(toSec);
  const k = ps.findIndex(([a, b]) => t >= a && t < b);
  if (k >= 0) return `Period ${k + 1}`;
  if (t >= l0 && t < l1) return "Lunch";
  if (t < ps[0][0]) return "Arrivals";
  if (t >= ps.at(-1)[1]) return "Departures";
  return "Class change";
}

function setTime(t) {
  T = Math.min(D1, Math.max(D0, t));
  scrub.value = T;
  $("#clock").textContent = hhmm(T);
  $("#phase").textContent = phaseOf(T);
  view.setSunHour(T / 3600);
}
const setPlaying = (on) => { playing = on; document.body.classList.toggle("playing", on); };

$("#btn-play").onclick = () => { if (T >= D1) setTime(D0); setPlaying(!playing); };
scrub.oninput = () => setTime(+scrub.value);
addEventListener("keydown", (e) => {
  if (e.code === "Space" && e.target.tagName !== "INPUT") { e.preventDefault(); $("#btn-play").click(); }
});
$("#speed-seg").querySelectorAll("button").forEach((btn) => (btn.onclick = () => {
  $("#speed-seg").querySelectorAll("button").forEach((b) => b.classList.toggle("on", b === btn));
  speed = +btn.dataset.speed;
}));

const pop = $("#pop");
function setPopulation(n) {
  n = Math.min(n, replay.meta.agents);
  crowd.setCount(n);
  $("#pop-label").textContent = fmt(n);
  curve = crowd.dayCurve();
  drawChart();
}
if (crowd) {
  pop.max = replay.meta.agents;
  pop.value = crowd.n;
  pop.oninput = () => setPopulation(+pop.value);
  setPopulation(crowd.n);
} else pop.disabled = true;

// advance the simulation clock every frame
let lastStats = 0;
view.onFrame((dt, agentScale) => {
  if (playing) {
    setTime(T + dt * speed);
    if (T >= D1) setPlaying(false);
  }
  if (crowd) crowd.update(T, agentScale);
  const now = performance.now();
  if (now - lastStats > 250) { lastStats = now; refreshStats(); }
});

// ---------- pointer: hover tooltip, click select, coordinates ----------
const canvas = $("#stage canvas"), tip = $("#tooltip");
const { lat: LAT0, lon: LON0 } = campus.meta.origin;
const KY = (Math.PI / 180) * 6371008.8, KX = KY * Math.cos((LAT0 * Math.PI) / 180);
let downAt = null;

canvas.addEventListener("pointermove", (ev) => {
  const { building, ground } = view.pick(ev);
  view.setHovered(building);
  if (ground) {
    $("#coords").textContent = `x ${ground.x.toFixed(1)} · y ${ground.y.toFixed(1)} m   ·   ` +
      `${(LAT0 + ground.y / KY).toFixed(5)}°N ${(LON0 + ground.x / KX).toFixed(5)}°E`;
  }
  if (building) {
    const b = building.userData.building;
    const occ = crowd ? ` · ${fmt(occOf(b))} inside` : "";
    tip.innerHTML = `<b>${b.name}</b><span>${TYPE_LABELS[b.type] ?? b.type} · ${b.levels} storeys · cap. ${fmt(b.capacity)}*${occ}</span>`;
    tip.style.left = `${ev.clientX}px`; tip.style.top = `${ev.clientY}px`; tip.style.opacity = 1;
  } else tip.style.opacity = 0;
});
canvas.addEventListener("pointerdown", (ev) => (downAt = [ev.clientX, ev.clientY]));
canvas.addEventListener("pointerup", (ev) => {
  if (!downAt || Math.hypot(ev.clientX - downAt[0], ev.clientY - downAt[1]) > 4) return; // was a drag
  select(view.pick(ev).building);
});

// ---------- view controls ----------
$("#view-seg").querySelectorAll("button").forEach((btn) => (btn.onclick = () => {
  $("#view-seg").querySelectorAll("button").forEach((b) => b.classList.toggle("on", b === btn));
  view.setTopDown(btn.dataset.view === "top");
}));
$("#btn-reset").onclick = () => view.resetView();
$("#btn-rotate").onclick = (e) => view.setAutoRotate(e.currentTarget.classList.toggle("on"));

// ---------- start (URL options: ?t=12:05 &view=top &play &scenario=normal_day) ----------
showSummary();
setTime(params.has("t") ? toSec(params.get("t")) : T);
if (params.get("view") === "top") $('#view-seg [data-view="top"]').click();
if (params.has("play")) setPlaying(true);
