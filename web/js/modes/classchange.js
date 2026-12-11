// Mode: Class change (scenario 6a) — everyone moving between two periods, JuPedSim replay.
import * as THREE from "three";
import { FrameCrowd } from "../frames.js";
import { v3 } from "../scene.js";

const mmss = (s) => (s == null ? "–" : `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`);
const LVL_COL = { ok: 0x3ddc84, warn: 0xffb547, danger: 0xff3b3b };
const hex = (c) => `#${c.toString(16).padStart(6, "0")}`;
// door wait levels (s): ASSUMPTION for display only — under 30 s is fine, over 90 s is a real bottleneck
const waitLevel = (s) => (s >= 90 ? "danger" : s >= 30 ? "warn" : "ok");

export function setup(ctx) {
  const { view, replay, traj, $, fmt, hhmm, drawArea, setTime } = ctx;
  const m = replay.metrics, meta = replay.meta, thr = meta.thresholds, tm = replay.time, ag = replay.agents;
  const N = meta.agents, series = replay.series, seg = replay.segments[0];
  const level = (d) => (d >= thr.danger ? "danger" : d >= thr.warn ? "warn" : "ok");

  const crowd = new FrameCrowd(view.scene, { N, traj, thresholds: thr, density: replay.density, segments: replay.traj_segments ?? replay.segments });

  // ---- markers: building doors (ring size/colour = worst queue) + density hotspots ----
  const markers = new THREE.Group();
  view.scene.add(markers);
  for (const d of replay.doors) {
    const lv = waitLevel(d.max_wait_s), r = 1.4 + Math.min(4, Math.sqrt(d.max_queue));
    const ring = new THREE.Mesh(new THREE.RingGeometry(r * 0.65, r, 32).rotateX(-Math.PI / 2),
      new THREE.MeshBasicMaterial({ color: LVL_COL[lv], transparent: true, opacity: 0.8, depthWrite: false, toneMapped: false }));
    ring.position.copy(v3(d.xy[0], d.xy[1], 0.5));
    markers.add(ring);
  }
  for (const h of replay.hotspots.slice(0, 5)) {
    const pin = new THREE.Mesh(new THREE.ConeGeometry(1.2, 3.5, 16).rotateX(Math.PI).translate(0, 3.5, 0),
      new THREE.MeshStandardMaterial({ color: LVL_COL[h.level === "ok" ? "warn" : h.level], emissive: 0xff8c2c, emissiveIntensity: 0.5 }));
    pin.position.copy(v3(h.xy[0], h.xy[1]));
    markers.add(pin);
  }

  const phase = (T) => (T < tm.bell ? "Class in progress" : T < tm.class_start ? "Class change" : `Period ${meta.period}`);
  const lateLv = m.to_class ? (m.late_due_to_crowding / m.to_class > 0.05 ? "danger" : m.late_due_to_crowding > 0 ? "warn" : "ok") : "ok";
  const offs = Object.entries(meta.department_offset_min ?? {}).filter(([, v]) => v);
  const short = (n) => n.replace(" (unnamed in OSM)", "").replace(" Block", "").replace("Swami Vivekananda", "SV");
  const kAt = (T) => Math.max(0, Math.min(series.t.length - 1, Math.round((T - seg.t0) / seg.dt)));
  const arrivedBy = (T) => ag.arrive.reduce((n, t) => n + (t != null && t <= T ? 1 : 0), 0);

  return {
    title: "Class change · replay",
    range: [tm.first, tm.last + 30],
    startT: tm.bell,
    speeds: [2, 10, 30], defaultSpeed: 10,
    sunHour: (T) => T / 3600,
    clock: (T) => ({ time: hhmm(T), phase: phase(T) }),
    ticks: [[tm.bell, tm.class_start, "lunch"]],
    layers: [["people", "People", crowd.mesh], ["heat", "Density heatmap", crowd.heat], ["markers", "Doors & hotspots", markers]],
    population: null,
    legendHTML: `
      <li><span class="sw" style="background:#5b99ff;color:#5b99ff"></span>Room to move (&lt; ${thr.warn / 2} people per m²)<span class="n" id="pl-move">0</span></li>
      <li><span class="sw" style="background:#ffc040;color:#ffc040"></span>Crowded (≥ ${thr.warn / 2} people per m²)</li>
      <li><span class="sw" style="background:#ff4d3a;color:#ff4d3a"></span>Very crowded (≥ ${thr.warn} people per m²)</li>
      <li><span class="sw" style="background:#3ddc84;color:#3ddc84"></span>Door ring: worst wait &lt; 30 s</li>
      <li><span class="sw" style="background:#ffb547;color:#ffb547"></span>Door ring: 30–90 s</li>`,
    update: (T, scale) => crowd.update(T, scale),

    summaryHTML: () => `
      <div class="info-sub"><span class="chip">Into period ${meta.period} · ${meta.class_start}</span>
        <span class="chip">${fmt(m.trips)} trips · ${fmt(meta.population)} pop.</span>
        <span class="chip ${offs.length ? "" : "warn"}">${offs.length ? `Staggered: ${offs.map(([k, v]) => `${short(k)} +${v}′`).join(", ")}` : "Same bell for all blocks*"}</span>
        <span class="chip warn">Assumed stairs & doors</span></div>
      <div class="jump"><button data-t="${tm.bell}">Bell ${hhmm(tm.bell)}</button>
        <button data-t="${tm.class_start - 300}">Rush</button><button data-t="${tm.class_start}">Class starts</button></div>
      <div class="stats">
        <div class="stat"><div class="k">Walking now</div><div class="v" id="v-move">0</div></div>
        <div class="stat"><div class="k">At doors</div><div class="v" id="v-wait">0</div></div>
        <div class="stat"><div class="k">Density now</div><div class="v" id="v-dens">0</div></div>
        <div class="stat"><div class="k">Arrived</div><div class="v" id="v-arr">0</div></div>
      </div>
      <div class="result ${lateLv}">
        <div><div class="k">Late for period ${meta.period} · of ${fmt(m.to_class)} heading to class</div>
          <div class="big">${fmt(m.late)} <small>late</small></div>
          <div class="k"><b class="lvl-${lateLv}">${fmt(m.late_due_to_crowding)}</b> of them because of door queues &amp; crowding*</div></div>
        <div class="mini">
          <span>Peak walking <b>${fmt(m.peak_walking)}</b></span><span>Paths peak <b class="lvl-${m.path_level}">${m.path_peak_density} people per m²</b></span>
          <span>Avg door queue time <b>${mmss(m.door_wait_mean_s)}</b></span><span>Avg crowding delay <b>${mmss(m.crowding_delay_mean_s)}</b></span>
          <span>Door wait max <b class="lvl-${waitLevel(m.door_wait_max_s)}">${mmss(m.door_wait_max_s)}</b></span><span>All arrived <b>${m.all_arrived ?? "–"}</b></span>
        </div>
        <div class="est">Estimated average corridor density** <b>${m.corridor_peak_est.toFixed(2)} people per m²</b> peak · ${short(m.corridor_peak_where)} <span>info only, not a flag</span></div>
      </div>
      <div class="chart"><div class="hd"><b>Movement</b></div><div class="hd"><span><span class="key" style="--c:#4fe3c1;margin:0">walking</span><span class="key" style="--c:#ffb547">at doors</span><span class="key" style="--c:#ff6b6b">peak density</span></span></div>
        <canvas id="ch-move"></canvas></div>
      <h2 style="margin-top:18px">Buildings</h2>
      <div class="list" style="margin-top:0">${replay.buildings.map((b) => `
        <div class="row" data-xy="${b.xy}"><span class="sw" style="background:${hex(LVL_COL[waitLevel(b.max_wait_s)])}"></span>
          <div class="meta"><div style="display:flex;gap:8px"><span class="nm">${b.name.replace(" (unnamed in OSM)", "")}</span>
            <span class="cap">${fmt(b.out)} out · ${fmt(b.in)} in</span></div>
            <div class="sub">inside now <b id="b-occ-${b.index}">–</b> · corridor est.** <b id="b-cor-${b.index}">–</b> people per m²${b.offset_min ? ` · starts +${b.offset_min}′` : ""}</div>
            <div class="sub">${b.doors} door${b.doors > 1 ? "s" : ""}* · queue max ${b.max_queue} · wait max <b class="lvl-${waitLevel(b.max_wait_s)}">${mmss(b.max_wait_s)}</b> · avg ${mmss(b.mean_wait_s)}</div></div></div>`).join("")}
      </div>
      <h2 style="margin-top:18px">Busiest spots</h2>
      <div class="list" style="margin-top:0">${replay.hotspots.slice(0, 5).map((h) => `
        <div class="row" data-xy="${h.xy}"><span class="sw" style="background:${hex(LVL_COL[h.level])}"></span>
          <span class="nm">Path near ${h.near}</span><span class="cap"><b class="lvl-${h.level}">${h.peak}</b> people per m² @ ${hhmm(h.t)}</span></div>`).join("") ||
        `<div class="row"><span class="nm" style="color:var(--muted)">No path reached ${thr.warn / 2} people per m²</span></div>`}
      </div>
      <div class="foot"><b>*</b> ${meta.note} "Because of crowding" = would be on time without the door queue and
        the slow-down from other walkers (crowding delay). People walk the shortest open-ground route (JuPedSim).
        <b>**</b> Estimated, not simulated: people walking indoors ÷ assumed corridor area (<span class="mono">corridors:</span> in assumptions.yaml);
        danger flags use only the simulated outdoor density.</div>`,

    bindSummary() {
      $("#info").querySelectorAll("[data-xy]").forEach((r) => (r.onclick = () => view.focusPoint(...r.dataset.xy.split(",").map(Number))));
      $("#info").querySelectorAll(".jump button").forEach((b) => (b.onclick = () => setTime(+b.dataset.t)));
    },

    refresh(T, panel) {
      const st = crowd.stats, lv = level(st.maxDensity);
      $("#pl-move").textContent = fmt(st.moving);
      const alert = $("#alert");
      alert.className = `notice alert ${lv}`;
      alert.innerHTML = lv === "ok" ? "" : `<span class="dot"></span>${lv === "danger" ? "DANGER – too crowded" : "Very crowded"}: ${st.maxDensity.toFixed(1)} people per m²`;
      if (panel !== "summary") return;
      const k = kAt(T);
      for (const b of replay.buildings) {
        $(`#b-occ-${b.index}`).textContent = fmt(b.occupancy[k]);
        $(`#b-cor-${b.index}`).textContent = (b.corridor[k] / b.corridor_area_m2).toFixed(2);
      }
      $("#v-move").textContent = fmt(st.moving);
      $("#v-wait").textContent = fmt(T < seg.t0 ? 0 : series.waiting[k]);
      $("#v-dens").innerHTML = `<span class="lvl-${lv}">${st.maxDensity.toFixed(2)}</span><small>people per m²</small>`;
      $("#v-arr").textContent = fmt(arrivedBy(T));
      const max = Math.max(1, ...series.walking);
      drawArea($("#ch-move"), [[series.walking, "#4fe3c1"], [series.waiting, "#ffb547"],
        [series.path_max_density.map((d) => (d / thr.warn) * max), "#ff6b6b"]], max, (T - seg.t0) / (seg.dt * Math.max(1, seg.n - 1)));
    },
  };
}
