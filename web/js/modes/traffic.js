// Mode: Bus + parking + gate traffic (scenario 7) — SUMO vehicles (buses, cars, two-wheelers, through traffic)
// at the campus edge for the morning arrivals and evening departures, replayed with the re-planned crowd
// (arrival/departure times from SUMO), gate and bus-bay queues and parking. The panel follows the clock.
import * as THREE from "three";
import { v3 } from "../scene.js";
import { setup as setupNormal } from "./normal.js";

const mmss = (s) => (s == null ? "–" : `${s < 0 ? "-" : ""}${Math.floor(Math.abs(s) / 60)}:${String(Math.floor(Math.abs(s) % 60)).padStart(2, "0")}`);
const KINDS = [ // size [length, width, height] m, colour
  { name: "Car", size: [4.3, 1.8, 1.5], color: "#dfe6f5" },
  { name: "Two-wheeler", size: [2.0, 0.8, 1.4], color: "#ffc247" },
  { name: "Bus", size: [11, 2.5, 3.2], color: "#ff7a3d" },
  { name: "Truck", size: [8, 2.4, 3.0], color: "#9aa3b5" },
];
const STOPPED = new THREE.Color("#ff4d4d");
// display levels (ASSUMPTION, for colours only): delays under 5 min fine, over 15 min a problem
const lateLevel = (s) => (s >= 900 ? "danger" : s >= 300 ? "warn" : "ok");

export async function setup(ctx) {
  const { view, replay, $, fmt, hhmm, toSec, drawArea, setTime } = ctx;
  const meta = replay.meta, AM = replay.am, PM = replay.pm, rec = AM.record_s;
  const split = (AM.time.end + PM.time.w0) / 2;
  const P = (T) => (T < split ? AM : PM);                   // the period shown at time T
  let cur = AM, m = AM.metrics, S = AM.series, tm = AM.time;
  const src = await (await fetch(`../output/runs/${meta.source}/replay.json`)).json();
  const base = setupNormal({ ...ctx, replay: src });
  base.population.set(Math.min(meta.agents, src.meta.agents));
  const kAt = (T) => Math.max(0, Math.min(S.t.length - 1, Math.round((T - S.t[0]) / rec)));
  const setPeriod = (p) => { cur = p; m = p.metrics; S = p.series; tm = p.time; };

  // ---- vehicles: one instanced mesh per kind ----
  const tracks = [...AM.tracks, ...PM.tracks].map((t) => ({ ...t, p: Float32Array.from(t.p), n: t.p.length / 2, ang: 0 }));
  const group = new THREE.Group();
  view.scene.add(group);
  const meshes = KINDS.map((k, ki) => {
    const n = tracks.filter((t) => t.k === ki).length;
    const geo = new THREE.BoxGeometry(...[k.size[0], k.size[2], k.size[1]]).translate(0, k.size[2] / 2 + 0.1, 0);
    const mesh = new THREE.InstancedMesh(geo, new THREE.MeshStandardMaterial({ roughness: 0.55, metalness: 0.2 }), Math.max(1, n));
    mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    mesh.frustumCulled = false;
    mesh.castShadow = true;
    const c = new THREE.Color(k.color);
    for (let i = 0; i < n; i++) mesh.setColorAt(i, c);
    group.add(mesh);
    return { mesh, base: c, list: tracks.filter((t) => t.k === ki) };
  });
  const dummy = new THREE.Object3D(), zero = new THREE.Matrix4().makeScale(0, 0, 0);
  const live = { vehicles: 0, stopped: 0 };

  function updateVehicles(T) {
    live.vehicles = live.stopped = 0;
    for (const { mesh, base: col, list } of meshes) {
      list.forEach((t, i) => {
        const f = (T - t.t0) / rec;
        if (f < 0 || f > t.n - 1) { mesh.setMatrixAt(i, zero); return; }
        const a = Math.floor(f), b = Math.min(t.n - 1, a + 1), u = f - a, p = t.p;
        const x = p[2 * a] + (p[2 * b] - p[2 * a]) * u, y = p[2 * a + 1] + (p[2 * b + 1] - p[2 * a + 1]) * u;
        // heading from the next movement (keep the last one while standing)
        const j = Math.min(t.n - 1, a + 1), i0 = j - 1, dx = p[2 * j] - p[2 * i0], dy = p[2 * j + 1] - p[2 * i0 + 1];
        const moving = Math.hypot(dx, dy) > 0.5 * rec;          // > 0.5 m/s
        if (moving) t.ang = Math.atan2(dy, dx);
        dummy.position.copy(v3(x, y, 0));
        dummy.rotation.set(0, t.ang, 0);
        dummy.updateMatrix();
        mesh.setMatrixAt(i, dummy.matrix);
        mesh.setColorAt(i, moving ? col : STOPPED);
        live.vehicles++;
        if (!moving) live.stopped++;
      });
      mesh.instanceMatrix.needsUpdate = true;
      mesh.instanceColor.needsUpdate = true;
    }
  }

  // ---- markers: gate, bus bay, parking fill rings, jam pins ----
  const markers = new THREE.Group();
  view.scene.add(markers);
  const ringAt = (xy, r0, r1, color, opacity = 0.75) => {
    const mesh = new THREE.Mesh(new THREE.RingGeometry(r0, r1, 48).rotateX(-Math.PI / 2),
      new THREE.MeshBasicMaterial({ color, transparent: true, opacity, depthWrite: false, toneMapped: false }));
    mesh.position.copy(v3(xy[0], xy[1], 0.6));
    markers.add(mesh);
    return mesh;
  };
  const gateRing = ringAt(AM.points.gate, 5, 6.5, 0x3ddc84);
  ringAt(AM.points.bus_bay, 7, 8.2, 0xff7a3d, 0.6);
  const lotRings = AM.lots.map((l) => {
    ringAt(l.xy, 9, 11, 0xffffff, 0.12);
    return { l, ring: ringAt(l.xy, 9, 11, 0x7c9cff), frac: -1 };
  });
  for (const j of [...AM.metrics.jams.slice(0, 3), ...PM.metrics.jams.slice(0, 3)]) {
    const pin = new THREE.Mesh(new THREE.ConeGeometry(1.8, 5, 16).rotateX(Math.PI).translate(0, 5, 0),
      new THREE.MeshStandardMaterial({ color: 0xff4d4d, emissive: 0xff3b2c, emissiveIntensity: 0.6 }));
    pin.position.copy(v3(j.xy[0], j.xy[1]));
    markers.add(pin);
  }

  const lateAM = AM.metrics.late_first_class_due_to_traffic;
  const lateLv = lateAM > 100 ? "danger" : lateAM > 0 ? "warn" : "ok";
  const busRows = () => [...cur.buses].sort((a, b) => (b.late_s ?? 1e9) - (a.late_s ?? 1e9)).slice(0, 6);
  const cfg = meta.traffic_cfg;
  const lotSeries = (l, i) => cur.lots[i].series;

  return {
    ...base,
    title: "Buses, parking & gate · SUMO",
    range: [AM.time.w0, PM.time.end],
    startT: toSec("08:05"),
    speeds: [10, 60, 300], defaultSpeed: 60,
    population: null,
    layers: [["vehicles", "Vehicles (SUMO)", group], ...base.layers, ["tmarkers", "Gate, bus bay, parking & jams", markers]],
    ticks: [[toSec(cfg.window[0]), toSec(cfg.window[1]), ""], [toSec(cfg.window_pm[0]), toSec(cfg.window_pm[1]), ""],
      ...meta.periods.map(([a, b]) => [toSec(a), toSec(b), "lunch"])],
    legendHTML: KINDS.map((k) => `<li><span class="sw" style="background:${k.color};color:${k.color}"></span>${k.name}</li>`).join("") +
      `<li><span class="sw" style="background:#ff4d4d;color:#ff4d4d"></span>Vehicle stopped<span class="n" id="pl-stop">0</span></li>` + base.legendHTML,

    update(T, scale) {
      base.update(T, scale);
      updateVehicles(T);
      if (P(T) !== cur) { setPeriod(P(T)); ctx.select(null); }   // switch the panel to the other period
      const k = kAt(T), q = S.gate_queue[k];
      gateRing.material.color.setHex(q >= 20 ? 0xff3b3b : q >= 5 ? 0xffb547 : 0x3ddc84);
      const li = Math.max(0, Math.min(cur.lots[0].series.length - 1, Math.floor((T - tm.w0) / 60)));
      for (const [i, r] of lotRings.entries()) {
        const frac = Math.min(1, (lotSeries(r.l, i)[li] ?? 0) / r.l.spaces);
        if (Math.abs(frac - r.frac) < 0.005) continue;
        r.frac = frac;
        r.ring.geometry.dispose();
        r.ring.geometry = new THREE.RingGeometry(9, 11, 48, 1, Math.PI / 2, -Math.max(0.01, frac) * Math.PI * 2).rotateX(-Math.PI / 2);
        r.ring.material.color.setHex(frac >= 0.99 ? 0xff3b3b : frac > 0.85 ? 0xffb547 : 0x7c9cff);
      }
    },

    summaryHTML: () => {
      const am = cur === AM;
      return `
      <div class="info-sub"><span class="chip">${am ? "Morning arrivals" : "Evening departures"} · ${(am ? cfg.window : cfg.window_pm).join("–")}</span>
        <span class="chip">${fmt(m.vehicles)} vehicles · ${fmt(m.walkers)} walkers</span>
        ${cfg.pedestrians_on_road === false ? '<span class="chip">What-if: footbridge</span>' : ""}
        ${meta.extra_shuttles ? `<span class="chip">What-if: +${meta.extra_shuttles} shuttles</span>` : ""}
        <span class="chip warn">Assumed road speeds, flows & gate</span></div>
      <div class="jump"><button data-t="${toSec("08:00")}">08:00</button><button data-t="${toSec("08:30")}">Bus rush</button>
        <button data-t="${toSec("16:00")}">Buses leave</button><button data-t="${toSec("16:45")}">Evening rush</button></div>
      <div class="stats">
        <div class="stat"><div class="k">Vehicles now</div><div class="v" id="t-veh">0</div></div>
        <div class="stat"><div class="k">Gate queue</div><div class="v" id="t-gate">0</div></div>
        <div class="stat"><div class="k">Buses ${am ? "queuing" : "waiting"}</div><div class="v" id="t-bus">0</div></div>
        <div class="stat"><div class="k">Road speed</div><div class="v" id="t-speed">–</div></div>
      </div>
      ${am ? `
      <div class="result ${lateLv}">
        <div><div class="k">Late for their first class because of traffic</div>
          <div class="big">${fmt(lateAM)} <small style="font-size:14px;font-weight:500">people</small></div>
          <div class="k">${fmt(m.arrival_shift_over_5min)} people reached campus &gt; 5 min later than planned (mean ${mmss(m.arrival_shift_mean_s)})</div></div>
        <div class="mini">
          <span>Bus late avg <b class="lvl-${lateLevel(m.bus_late_mean_s)}">${mmss(m.bus_late_mean_s)}</b></span><span>Bus late max <b>${mmss(m.bus_late_max_s)}</b></span>
          <span>Avg gate queue time <b class="lvl-${lateLevel(m.gate_wait_mean_s)}">${mmss(m.gate_wait_mean_s)}</b></span><span>Gate queue max <b>${m.gate_queue_max}</b> veh</span>
          <span>Campus car delay avg <b class="lvl-${lateLevel(m.campus_vehicle_delay_mean_s)}">${mmss(m.campus_vehicle_delay_mean_s)}</b></span><span>Crossing wait avg <b>${mmss(m.walker_wait_mean_s)}</b></span>
        </div>
      </div>` : `
      <div class="result ${lateLevel(m.bay_wait_mean_s)}">
        <div><div class="k">Average wait at the bus bay (reached the bay → bus leaves)</div>
          <div class="big">${mmss(m.bay_wait_mean_s)} <small style="font-size:14px;font-weight:500">min</small></div>
          <div class="k">${fmt(m.arrival_shift_over_5min)} riders left &gt; 5 min after their bus time (mean ${mmss(m.arrival_shift_mean_s)})</div></div>
        <div class="mini">
          <span>Bus departure late avg <b class="lvl-${lateLevel(m.bus_late_mean_s)}">${mmss(m.bus_late_mean_s)}</b></span><span>Bay wait max <b>${mmss(m.bay_wait_max_s)}</b></span>
          <span>Avg gate queue time (exit) <b class="lvl-${lateLevel(m.gate_wait_mean_s)}">${mmss(m.gate_wait_mean_s)}</b></span><span>Gate queue max <b>${m.gate_queue_max}</b> veh</span>
          <span>Campus car delay avg <b class="lvl-${lateLevel(m.campus_vehicle_delay_mean_s)}">${mmss(m.campus_vehicle_delay_mean_s)}</b></span><span>Crossing wait avg <b>${mmss(m.walker_wait_mean_s)}</b></span>
        </div>
      </div>`}
      <div class="chart"><div class="hd"><b>Vehicles & queues</b></div><div class="hd"><span><span class="key" style="--c:#7c9cff;margin:0">on the road</span>
        <span class="key" style="--c:#ffb547">gate queue</span><span class="key" style="--c:#ff7a3d">buses</span><span class="key" style="--c:#4fe3c1">walkers</span></span></div>
        <canvas id="t-ch"></canvas></div>
      <h2 style="margin-top:18px">Parking</h2>
      <div class="list" style="margin-top:0">${cur.lots.map((l, i) => `
        <div class="row" data-xy="${l.xy}"><span class="sw" style="background:${l.full_min ? "#ff3b3b" : "#7c9cff"}"></span>
          <div class="meta"><div style="display:flex;gap:8px"><span class="nm">${l.name}</span><span class="cap" id="t-lot-${i}">0 / ${fmt(l.spaces)}</span></div>
            <div class="bar" id="t-lotbar-${i}"><div style="width:0"></div></div>
            <div class="sub">${l.inside ? "inside campus, via the vehicle gate" : "outside, walk across the road"} · ${l.spaces} spaces* ·
              ${l.full_min ? `<b class="lvl-danger">full ${l.full_min} min</b>` : `peak ${Math.round((100 * l.peak) / l.spaces)}%`}</div></div></div>`).join("")}
      </div>
      <h2 style="margin-top:18px">${am ? "Latest buses to arrive" : "Latest buses to leave"}</h2>
      <div class="list" style="margin-top:0">${busRows().map((b) => `
        <div class="row" data-xy="${AM.points.bus_bay}"><span class="sw" style="background:#ff7a3d"></span>
          <span class="nm">Bus ${b.bus + 1} · ${b.riders} riders</span>
          <span class="cap">due ${hhmm(b.scheduled)} → ${(am ? b.stopped : b.left) ? hhmm(am ? b.stopped : b.left) : "–"} <b class="lvl-${lateLevel(b.late_s ?? 0)}">${b.late_s == null ? "" : `+${mmss(b.late_s)}`}</b></span></div>`).join("")}
      </div>
      <h2 style="margin-top:18px">Traffic jams</h2>
      <div class="list" style="margin-top:0">${m.jams.slice(0, 5).map((j) => `
        <div class="row" data-xy="${j.xy}"><span class="sw" style="background:#ff4d4d"></span>
          <span class="nm">${j.road}</span><span class="cap">${fmt(j.veh_min)} vehicle-min stopped</span></div>`).join("")}
      </div>
      <h2 style="margin-top:18px">Buildings · occupancy</h2>
      ${base.summaryHTML()}
      <div class="foot"><b>*</b> ${meta.note} People walking on the road (bus riders, people from the outside lot)
        use SUMO sidewalks and crossings. Arrival and departure times in the crowd come from SUMO. Delays are measured
        against free-flow travel at the assumed speeds. Gate queue time = time spent queuing for (and at) the vehicle gate.</div>`;
    },

    bindSummary() {
      $("#info").querySelectorAll("[data-xy]").forEach((r) => (r.onclick = () => view.focusPoint(...r.dataset.xy.split(",").map(Number), 160)));
      $("#info").querySelectorAll(".jump button").forEach((b) => (b.onclick = () => setTime(+b.dataset.t)));
    },

    refresh(T, panel, selected) {
      base.refresh(T, panel, selected);
      $("#pl-stop").textContent = fmt(live.stopped);
      if (panel !== "summary") return;
      const k = kAt(T), sp = S.road_speed[k];
      $("#t-veh").textContent = fmt(live.vehicles);
      $("#t-gate").textContent = fmt(S.gate_queue[k]);
      $("#t-bus").textContent = fmt(S.bus_queue[k]);
      $("#t-speed").innerHTML = sp == null ? "–" : `<span class="lvl-${sp < 10 ? "danger" : sp < 20 ? "warn" : "ok"}">${Math.round(sp)}</span><small>km/h</small>`;
      const li = Math.max(0, Math.min(cur.lots[0].series.length - 1, Math.floor((T - tm.w0) / 60)));
      cur.lots.forEach((l, i) => {
        const used = l.series[li] ?? 0;
        $(`#t-lot-${i}`).textContent = `${fmt(Math.round(used))} / ${fmt(l.spaces)}`;
        const bar = $(`#t-lotbar-${i}`);
        bar.firstElementChild.style.width = `${Math.min(100, (100 * used) / l.spaces)}%`;
        bar.classList.toggle("hot", used / l.spaces > 0.85);
      });
      const max = Math.max(1, ...S.vehicles, ...S.walkers);
      drawArea($("#t-ch"), [[S.vehicles, "#7c9cff"], [S.walkers, "#4fe3c1"], [S.gate_queue, "#ffb547"], [S.bus_queue, "#ff7a3d"]],
        max, (T - S.t[0]) / (S.t.at(-1) - S.t[0]));
    },
  };
}
