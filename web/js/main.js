// CampusTwin viewer core: loads the campus + a scenario run, builds the scene and the shared UI
// (layers, info panel, player, picking). Scenario-specific parts live in js/modes/*.js.
import { CSS2DObject } from "three/addons/renderers/CSS2DRenderer.js";
import { createCampusScene, TYPE_COLORS, v3 } from "./scene.js";
import * as P from "./plain.js";
import { setupWhatIf } from "./whatif.js";
import { setupLive } from "./live.js";
import { setupUncertainty } from "./uncertainty.js";

const $ = (s) => document.querySelector(s);
const fmt = (n) => Number(n).toLocaleString("en-IN");
const hhmm = (sec) => `${String(Math.floor(sec / 3600) % 24).padStart(2, "0")}:${String(Math.floor((sec % 3600) / 60)).padStart(2, "0")}`;
const toSec = (s) => s.split(":").reduce((h, m) => h * 3600 + m * 60);
const swatch = (t) => `<span class="sw" style="background:${TYPE_COLORS[t]}"></span>`;
const TYPE_LABELS = {
  academic: "Academic", library: "Library", admin: "Admin", canteen: "Canteen", hostel: "Hostel",
  staff_housing: "Staff housing", utility: "Utility", other: "Other",
};

/** Area chart on a canvas: series = [[values, colour], ...], marker = 0..1 position of "now". */
function drawArea(cv, series, max, marker) {
  const dpr = devicePixelRatio, w = cv.clientWidth, h = cv.clientHeight;
  if (cv.width !== w * dpr) { cv.width = w * dpr; cv.height = h * dpr; }
  const g = cv.getContext("2d");
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, w, h);
  const yOf = (v) => h - (v / max) * (h - 6);
  for (const [arr, color] of series) {
    const n = arr.length, xOf = (i) => (i / Math.max(1, n - 1)) * w;
    const grad = g.createLinearGradient(0, 0, 0, h);
    grad.addColorStop(0, color + "77"); grad.addColorStop(1, color + "00");
    g.beginPath(); g.moveTo(0, h);
    for (let i = 0; i < n; i++) g.lineTo(xOf(i), yOf(arr[i]));
    g.lineTo(w, h); g.closePath(); g.fillStyle = grad; g.fill();
    g.beginPath();
    for (let i = 0; i < n; i++) g[i ? "lineTo" : "moveTo"](xOf(i), yOf(arr[i]));
    g.strokeStyle = color; g.lineWidth = 1.5; g.setLineDash([]); g.stroke();
  }
  const x = Math.min(1, Math.max(0, marker)) * w;
  g.strokeStyle = "rgba(255,255,255,.75)"; g.setLineDash([3, 3]); g.lineWidth = 1;
  g.beginPath(); g.moveTo(x, 0); g.lineTo(x, h); g.stroke();
}

// ---------- load data ----------
const params = new URLSearchParams(location.search);
const runId = params.get("scenario") ?? "normal_day";
const campus = await (await fetch("../data/campus.json")).json();
const runs = await fetch("../output/runs/index.json").then((r) => (r.ok ? r.json() : [])).catch(() => []);
// Static demo build (scripts/build_static.py sets window.CAMPUSTWIN_STATIC): no server, no /api calls.
const STATIC = window.CAMPUSTWIN_STATIC ?? null;
const live = STATIC ? null : params.get("live");                 // ?live=<job>: watch a running simulation (no replay yet)
const replay = live ? null : await fetch(`../output/runs/${runId}/replay.json`).then((r) => (r.ok ? r.json() : null)).catch(() => null);
const traj = ["evacuation", "event", "class_change"].includes(replay?.meta.scenario)
  ? await fetch(`../output/runs/${runId}/traj.bin`).then((r) => r.arrayBuffer()) : null;

const view = createCampusScene($("#stage"), campus);
$("#attrib").innerHTML = campus.meta.attribution.replace("OpenStreetMap contributors",
  '<a href="https://www.openstreetmap.org/copyright" target="_blank">OpenStreetMap contributors</a>');
setTimeout(() => $("#loader").classList.add("done"), 300);

// scenario picker
const picker = $("#scenario");
if (!runs.some((r) => r.id === "normal_day")) runs.unshift({ id: "normal_day", scenario: "normal_day", label: "Normal day" });
picker.innerHTML = runs
  .map((r) => `<option value="${r.id}" ${r.id === runId ? "selected" : ""}>${r.label}</option>`).join("");
picker.onchange = () => { location.search = `?scenario=${picker.value}`; };

// ---------- Stage 12 addendum: everyday-words summary (from campustwin/plain.py) + trouble-spot callouts ----------
// Loaded BEFORE the mode is set up: once `mode` exists, every frame refreshes the info panel, so nothing may be
// awaited between that and showSummary().
await P.loadGlossary();
P.applyDetailed();
P.installTips();
const meEntry = runs.find((r) => r.id === runId);
const plainRun = live ? null : meEntry?.plain ?? null;
const pNames = P.namesFor(replay?.meta.scenario);
const sensAll = plainRun ? (await Promise.all(pNames.map(P.sensitivityFor))).filter(Boolean) : [];
const ensAll = plainRun ? (await Promise.all(pNames.map((n) => P.ensembleFor(n, meEntry?.args)))).filter(Boolean) : [];
// canteen & library = two sensitivity results: join their sentences and suggestions
const sensPlain = sensAll.length ? { matters: sensAll.flatMap((x) => x.plain?.matters?.slice(0, 1) ?? []),
  actions: sensAll.flatMap((x) => x.plain?.actions ?? []).slice(0, 3), no_actions: sensAll[0].plain?.no_actions } : null;
const reportHref = plainRun ? `report.html?run=${encodeURIComponent(runId)}` + (ensAll.length ? `&ens=${ensAll.map((e) => e.id).join(",")}` : "")
  + (sensAll.length ? `&sens=${sensAll.map((x) => x.id).join(",")}` : "") : null;
const LVL = { "Room to move": "low", Crowded: "watch", "Door queue": "watch", Queue: "watch", "Very crowded": "high", Dangerous: "high" };
const ICON = { low: "✓", watch: "!", high: "▲" };
document.body.dataset.callouts = String(plainRun?.callouts?.length ?? 0);   // for screenshots / checks
for (const c of plainRun?.callouts ?? []) {                 // "Main Gate: crowded at 20:07 (3.1 people per m²)"; click = 2 lines
  const lvl = LVL[c.level] ?? "watch", el = document.createElement("button");
  el.className = `callout lvl-${lvl}`;
  el.innerHTML = `<span class="ic" aria-hidden="true">${ICON[lvl]}</span><span class="t">${P.esc(c.title)}</span>
    <span class="d">${c.detail.map(P.esc).join("<br>")}</span>`;
  el.setAttribute("aria-expanded", "false");
  el.onclick = (e) => { e.stopPropagation(); el.setAttribute("aria-expanded", String(el.classList.toggle("open"))); };
  const o = new CSS2DObject(el);
  o.position.copy(v3(c.xy[0], c.xy[1], 26));            // float above the buildings
  view.scene.add(o);
}

const ctx = { view, campus, replay, traj, $, fmt, hhmm, toSec, swatch, drawArea,
  select: (m) => select(m), setTime: (t) => setTime(t) };
const MODES = { normal_day: "normal", evacuation: "evacuation", event: "event", class_change: "classchange", facilities: "facilities", traffic: "traffic" };
let mode = null;
if (replay) mode = await (await import(`./modes/${MODES[replay.meta.scenario] ?? "normal"}.js`)).setup(ctx);

// ---------- layers ----------
const LAYERS = [
  ...(mode?.layers ?? []).map(([k, name, obj, on = true]) => ((view.layers[k] = obj), [k, name, on])),
  ["buildings", "Campus buildings"], ["colorByUse", "Colour by use", false],
  ["labels", "Labels"], ["trees", "Trees"], ["context", "Surroundings"], ["roads", "Roads & paths"],
  ["green", "Green & sports"], ["gates", "Gates"], ["venues", "Food & clinic"], ["zones", "Assembly points & bus bay"],
];
for (const [key, name, initial = true] of LAYERS) {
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
$("#people-legend").innerHTML = mode?.legendHTML ??
  `<li style="color:var(--muted)">No run found — try <span class="mono">scripts/run_normal_day.py</span></li>`;

// ---------- info panel ----------
let panel = "summary", selectedBuilding = null;

function showSummary() {
  panel = "summary";
  const details = mode?.summaryHTML() ?? `<div class="foot">${campus.meta.note}</div>`;
  $("#info").innerHTML = `<h2>${mode?.title ?? "Campus overview"}</h2><div class="info-title">${campus.meta.name}</div>` +
    (plainRun ? `<div id="plain-slot"></div><div class="details-only">${details}</div>` : details);
  if (plainRun) {                                  // Simple: summary + verdict + ranges; Detailed: + the full panel
    $("#plain-slot").append(P.detailSwitch());
    $("#plain-slot").insertAdjacentHTML("beforeend", P.plainCardHTML({ plain: plainRun, sens: sensPlain, reportHref,
      ranges: ensAll.flatMap((e) => e.plain?.ranges ?? []), rangesN: ensAll[0]?.n }));
  }
  $("#info").querySelectorAll(".row[data-i]").forEach((r) => {
    const mesh = view.buildingMeshes[+r.dataset.i];
    r.onclick = () => select(mesh);
    r.onmouseenter = () => view.setHovered(mesh);
    r.onmouseleave = () => view.setHovered(null);
  });
  mode?.bindSummary?.();
}

function showBuilding(b) {
  panel = "building";
  const a = new Set(b.assumed);
  const stat = (k, v, key, unit = "", id = "") => `<div class="stat ${a.has(key) || a.has("all") ? "assumed" : ""}">
    <div class="k">${k}</div><div class="v" ${id ? `id="${id}"` : ""}>${v}${unit ? `<small>${unit}</small>` : ""}</div></div>`;
  $("#info").innerHTML = `
    <button class="back" id="back">← Overview</button>
    <div class="info-title">${b.name}</div>
    <div class="info-sub">
      <span class="chip">${swatch(b.type)}${TYPE_LABELS[b.type] ?? b.type}</span>
      <span class="chip">${b.source === "schematic" ? "Schematic" : `OSM ${b.osm_id}`}</span>
      ${b.assumed.length ? `<span class="chip warn">Assumed: ${b.assumed.join(", ")}</span>` : ""}
    </div>
    <div class="stats">
      ${mode?.buildingStats?.(b, stat) ?? ""}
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
  view.setSelected(mesh ?? null);
  selectedBuilding = mesh?.userData.building ?? null;
  if (mesh) { showBuilding(selectedBuilding); view.focusBuilding(selectedBuilding); }
  else showSummary();
}

// ---------- player: clock, timeline, speed, population ----------
const [D0, D1] = mode?.range ?? [6.5 * 3600, 19.5 * 3600];
let T = mode?.startT ?? 10 * 3600, speed = mode?.defaultSpeed ?? 60, playing = false;
const scrub = $("#scrub");
Object.assign(scrub, { min: D0, max: D1, step: D1 - D0 < 7200 ? 0.5 : 1 });

const pct = (s) => ((s - D0) / (D1 - D0)) * 100;
$("#ticks").innerHTML = (mode?.ticks ?? []).map(([a, b, cls]) =>
  `<span class="${cls}" style="left:${pct(a)}%;width:${Math.max(0.5, pct(b) - pct(a))}%"></span>`).join("");

$("#speed-seg").innerHTML = (mode?.speeds ?? [60]).map((s) => `<button data-speed="${s}" class="${s === speed ? "on" : ""}">${s}×</button>`).join("");
$("#speed-seg").querySelectorAll("button").forEach((btn) => (btn.onclick = () => {
  $("#speed-seg").querySelectorAll("button").forEach((b) => b.classList.toggle("on", b === btn));
  speed = +btn.dataset.speed;
}));

function setTime(t) {
  T = Math.min(D1, Math.max(D0, t));
  scrub.value = T;
  const c = mode?.clock(T) ?? { time: hhmm(T), phase: "" };
  $("#clock").textContent = c.time;
  $("#phase").textContent = c.phase;
  view.setSunHour(mode ? mode.sunHour(T) : T / 3600);
}
const setPlaying = (on) => { playing = on; document.body.classList.toggle("playing", on); };
$("#btn-play").onclick = () => { if (T >= D1) setTime(D0); setPlaying(!playing); };
scrub.oninput = () => setTime(+scrub.value);
// Calibration status (server only): "· 0 of 163 inputs measured" next to the notice; the notice always stays.
(STATIC ? Promise.resolve(STATIC.calibration) : fetch("/api/calibration").then((r) => (r.ok ? r.json() : null))).then((c) => {
  if (!c) return;
  $("#calib").textContent = ` · ${c.measured} of ${c.inputs} inputs measured`;
  $("#notice").title = c.measured ? `Measured: ${c.keys.join(", ")}. Everything else is still an assumption.`
    : "Every input is an assumption. See docs/calibration_checklist.md for what to measure.";
}).catch(() => {});

addEventListener("keydown", (e) => {
  // Space = play / pause, except while typing (text boxes, text areas, menus, buttons) or with a sheet open
  const typing = ["INPUT", "TEXTAREA", "SELECT", "BUTTON"].includes(e.target.tagName) || e.target.isContentEditable;
  if (e.code === "Space" && !typing && !document.querySelector(".sheet-wrap.open")) { e.preventDefault(); $("#btn-play").click(); }
});

const pop = $("#pop");
if (mode?.population) {
  const p = mode.population;
  Object.assign(pop, { max: p.max, value: p.value });
  const apply = () => { p.set(+pop.value); $("#pop-label").textContent = fmt(+pop.value); };
  pop.oninput = apply;
  apply();
} else {
  pop.disabled = true;
  $("#pop-label").textContent = replay ? fmt(replay.meta.agents) : "–";
  $(".pop").title = "Population is fixed for this run (set with --agents when running it)";
}

// advance the clock every frame; refresh panels 4× per second
let lastStats = 0;
view.onFrame((dt, agentScale) => {
  if (playing) {
    setTime(T + dt * speed);
    if (T >= D1) setPlaying(false);
  }
  mode?.update(T, agentScale);
  const now = performance.now();
  if (mode && now - lastStats > 250) { lastStats = now; mode.refresh(T, panel, selectedBuilding); }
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
    tip.innerHTML = `<b>${b.name}</b><span>${TYPE_LABELS[b.type] ?? b.type} · ${b.levels} storeys · cap. ${fmt(b.capacity)}*${mode?.tooltipExtra?.(b) ?? ""}</span>`;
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

// ---------- what-if panel + before/after comparison (Stage 8) ----------
setupWhatIf({ runs, runId, replay, params, staticDemo: !!STATIC });
setupUncertainty({ scenario: replay?.meta.scenario ?? "normal_day", params });   // Stage 12: ranges + tornado
if (STATIC) {
  document.body.classList.add("static-demo");
  const b = document.createElement("div");
  b.className = "notice static-tag";
  b.innerHTML = `<span class="dot"></span>Demo: pre-computed runs. What-if runs, the optimizer and plain-English control need the full local app.`;
  document.body.append(b);
}
if (live) setupLive({ view, params });

// ---------- start (URL: ?scenario=<run id> &t=12:05 or seconds &view=top &play) ----------
showSummary();
if (params.has("t")) setTime(params.get("t").includes(":") ? toSec(params.get("t")) : +params.get("t"));
else setTime(T);
if (params.get("view") === "top") $('#view-seg [data-view="top"]').click();
if (params.has("play")) setPlaying(true);
