// CampusTwin viewer entry point: loads data/campus.json, builds the scene, wires the UI.
import { createCampusScene, TYPE_COLORS } from "./scene.js";

const $ = (s) => document.querySelector(s);
const fmt = (n) => Number(n).toLocaleString("en-IN");
const TYPE_LABELS = {
  academic: "Academic", library: "Library", admin: "Admin", canteen: "Canteen", hostel: "Hostel",
  staff_housing: "Staff housing", utility: "Utility", other: "Other",
};

const campus = await (await fetch("../data/campus.json")).json();
const view = createCampusScene($("#stage"), campus);
$("#attrib").innerHTML = `${campus.meta.attribution.replace("OpenStreetMap contributors",
  '<a href="https://www.openstreetmap.org/copyright" target="_blank">OpenStreetMap contributors</a>')}`;
setTimeout(() => $("#loader").classList.add("done"), 300);

// ---------- layers ----------
const LAYERS = [
  ["buildings", "Campus buildings"], ["labels", "Labels"], ["context", "Surroundings"],
  ["roads", "Roads & paths"], ["green", "Green & sports"], ["gates", "Gates"],
  ["venues", "Food & clinic"], ["zones", "Assembly points & bus bay"],
];
for (const [key, name] of LAYERS) {
  const el = document.createElement("div");
  el.className = "toggle on";
  el.innerHTML = `<span>${name}</span><span class="switch"></span>`;
  el.onclick = () => {
    const on = el.classList.toggle("on");
    view.layers[key].visible = on;
    if (key === "labels") document.body.classList.toggle("labels-off", !on);
  };
  $("#layers").append(el);
}

// ---------- legend ----------
const counts = {};
for (const b of campus.buildings) counts[b.type] = (counts[b.type] ?? 0) + 1;
$("#legend").innerHTML = Object.entries(counts).sort((a, b) => b[1] - a[1]).map(([t, n]) =>
  `<li><span class="sw" style="background:${TYPE_COLORS[t]};color:${TYPE_COLORS[t]}"></span>${TYPE_LABELS[t] ?? t}<span class="n">${n}</span></li>`).join("");

// ---------- info panel ----------
const swatch = (t) => `<span class="sw" style="background:${TYPE_COLORS[t]}"></span>`;

function showSummary() {
  const b = campus.buildings;
  const gates = campus.points.filter((p) => p.kind === "gate" && !p.internal);
  $("#info").innerHTML = `
    <h2>Campus overview</h2>
    <div class="info-title">${campus.meta.name}</div>
    <div class="info-sub"><span class="chip">${campus.meta.schematic ? "Schematic layout" : "OSM footprints"}</span>
      <span class="chip mono">${campus.meta.origin.lat.toFixed(4)}°N ${campus.meta.origin.lon.toFixed(4)}°E</span></div>
    <div class="stats">
      <div class="stat"><div class="k">Buildings</div><div class="v">${b.length}</div></div>
      <div class="stat assumed"><div class="k">Capacity</div><div class="v">${fmt(b.reduce((s, x) => s + x.capacity, 0))}</div></div>
      <div class="stat"><div class="k">Outer gates</div><div class="v">${gates.length}</div></div>
      <div class="stat assumed"><div class="k">Assembly pts</div><div class="v">${campus.zones.assembly_points.length}</div></div>
    </div>
    <div class="list">${b.map((x, i) => `
      <div class="row" data-i="${i}">${swatch(x.type)}<span class="nm">${x.name}</span><span class="cap">${fmt(x.capacity)}</span></div>`).join("")}
    </div>
    <div class="foot"><b>*</b> assumed values. ${campus.meta.note}</div>`;
  $("#info").querySelectorAll(".row").forEach((r) => {
    const mesh = view.buildingMeshes[+r.dataset.i];
    r.onclick = () => select(mesh);
    r.onmouseenter = () => view.setHovered(mesh);
    r.onmouseleave = () => view.setHovered(null);
  });
}

function showBuilding(b) {
  const a = new Set(b.assumed);
  const stat = (k, v, key, unit = "") => `<div class="stat ${a.has(key) || a.has("all") ? "assumed" : ""}">
    <div class="k">${k}</div><div class="v">${v}${unit ? `<small>${unit}</small>` : ""}</div></div>`;
  $("#info").innerHTML = `
    <button class="back" id="back">← Campus overview</button>
    <div class="info-title">${b.name}</div>
    <div class="info-sub">
      <span class="chip">${swatch(b.type)}${TYPE_LABELS[b.type] ?? b.type}</span>
      <span class="chip">${b.source === "schematic" ? "Schematic" : `OSM ${b.osm_id}`}</span>
      ${b.assumed.length ? `<span class="chip warn">Assumed: ${b.assumed.join(", ")}</span>` : ""}
    </div>
    <div class="stats">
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
  if (mesh) { showBuilding(mesh.userData.building); view.focusBuilding(mesh.userData.building); }
  else showSummary();
}
showSummary();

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
    tip.innerHTML = `<b>${b.name}</b><span>${TYPE_LABELS[b.type] ?? b.type} · ${b.levels} storeys · ${fmt(b.capacity)} cap.*</span>`;
    tip.style.left = `${ev.clientX}px`; tip.style.top = `${ev.clientY}px`; tip.style.opacity = 1;
  } else tip.style.opacity = 0;
});
canvas.addEventListener("pointerdown", (ev) => (downAt = [ev.clientX, ev.clientY]));
canvas.addEventListener("pointerup", (ev) => {
  if (!downAt || Math.hypot(ev.clientX - downAt[0], ev.clientY - downAt[1]) > 4) return; // was a drag
  select(view.pick(ev).building);
});

// ---------- toolbar ----------
$("#view-seg").querySelectorAll("button").forEach((btn) => (btn.onclick = () => {
  $("#view-seg").querySelectorAll("button").forEach((b) => b.classList.toggle("on", b === btn));
  view.setTopDown(btn.dataset.view === "top");
}));
$("#btn-reset").onclick = () => view.resetView();
$("#btn-rotate").onclick = (e) => view.setAutoRotate(e.currentTarget.classList.toggle("on"));
const sun = $("#sun");
const setSun = () => {
  const h = +sun.value;
  $("#sun-label").textContent = `${String(Math.floor(h)).padStart(2, "0")}:${String(Math.round((h % 1) * 60)).padStart(2, "0")}`;
  view.setSunHour(h);
};
sun.oninput = setSun;
setSun();

// Deep link: ?view=top opens in top-down mode.
if (new URLSearchParams(location.search).get("view") === "top") $('#view-seg [data-view="top"]').click();
