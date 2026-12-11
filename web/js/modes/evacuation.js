// Mode: Emergency evacuation (scenario 6) — JuPedSim replay with density heatmap and metrics.
import * as THREE from "three";
import { FrameCrowd, SAFE_COLOR } from "../frames.js";
import { v3 } from "../scene.js";

const mmss = (s) => (s == null ? "–" : `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`);

export function setup(ctx) {
  const { view, campus, replay, traj, $, fmt, toSec, hhmm, drawArea } = ctx;
  const m = replay.metrics, meta = replay.meta, thr = meta.thresholds;
  // people who reached an assembly point stand there, spread over its area
  const N = meta.agents, aps = replay.assembly_points;
  const park = { from: new Float32Array(N), to: new Float32Array(N).fill(Infinity), x: new Float32Array(N), y: new Float32Array(N) };
  replay.agents.arrive.forEach((t, i) => {
    park.from[i] = t ?? Infinity;
    const ap = aps[replay.agents.ap[i]] ?? aps[0], ang = i * 2.399, rr = ap.radius * 0.8 * Math.sqrt(((i * 7919) % 1000) / 1000);
    park.x[i] = ap.center[0] + Math.cos(ang) * rr; park.y[i] = ap.center[1] + Math.sin(ang) * rr;
  });
  const crowd = new FrameCrowd(view.scene, {
    N, traj, thresholds: thr, density: replay.density, park, parkColor: SAFE_COLOR, parkInDensity: false,
    segments: replay.traj_segments ?? [{ t0: meta.frame_dt, dt: meta.frame_dt, f0: 0, n: meta.frames }],
  });
  const alarm = toSec(meta.alarm_time);
  const series = replay.series;
  const level = (d) => (d >= thr.danger ? "danger" : d >= thr.warn ? "warn" : "ok");

  // ---- markers: exit doors (with queue) and density hotspots ----
  const markers = new THREE.Group();
  view.scene.add(markers);
  const doorMat = new THREE.MeshBasicMaterial({ color: 0xff5c5c, transparent: true, opacity: 0.85, depthWrite: false });
  for (const d of replay.doors) {
    const ring = new THREE.Mesh(new THREE.RingGeometry(1.2, 1.9, 24).rotateX(-Math.PI / 2), doorMat);
    ring.position.copy(v3(d.xy[0], d.xy[1], 0.5));
    markers.add(ring);
  }
  for (const h of replay.hotspots) {
    const pin = new THREE.Mesh(new THREE.ConeGeometry(1.4, 4, 16).rotateX(Math.PI).translate(0, 4, 0),
      new THREE.MeshStandardMaterial({ color: h.peak >= thr.danger ? 0xff3b3b : 0xffb547, emissive: 0xff5c2c, emissiveIntensity: 0.6 }));
    pin.position.copy(v3(h.xy[0], h.xy[1]));
    markers.add(pin);
  }

  const pctOf = (n) => `${Math.round((n / Math.max(1, m.people)) * 100)}%`;
  const frameAt = (t) => Math.min(series.t.length - 1, Math.max(0, Math.round(t / meta.frame_dt) - 1));

  return {
    title: "Evacuation · replay",
    range: [0, replay.end_t],
    startT: 0,
    speeds: [1, 5, 20], defaultSpeed: 5,
    sunHour: (T) => (alarm + T) / 3600,
    clock: (T) => ({ time: `T+${mmss(T)}`, phase: `${hhmm(alarm + T)} · ${meta.trigger}` }),
    ticks: [[0, m.t_all_out_of_buildings_s, ""], [m.t90_s ?? 0, m.t_total_s ?? 0, "lunch"]],
    layers: [["people", "People", crowd.mesh], ["heat", "Density heatmap", crowd.heat], ["markers", "Exits & hotspots", markers]],
    population: null,
    legendHTML: `
      <li><span class="sw" style="background:#5b99ff;color:#5b99ff"></span>Moving · room to move<span class="n" id="pl-move">0</span></li>
      <li><span class="sw" style="background:#ffc040;color:#ffc040"></span>Crowded (≥ ${thr.warn / 2} people per m²)</li>
      <li><span class="sw" style="background:#ff4d3a;color:#ff4d3a"></span>Very crowded (≥ ${thr.warn} people per m²)</li>
      <li><span class="sw" style="background:${SAFE_COLOR};color:${SAFE_COLOR}"></span>Safe at assembly<span class="n" id="pl-safe">0</span></li>
      <li><span class="sw" style="background:#8892a6;color:#8892a6"></span>Still inside buildings<span class="n" id="pl-in">0</span></li>`,
    update: (T, scale) => crowd.update(T, scale),

    summaryHTML: () => `
      <div class="info-sub"><span class="chip">${fmt(m.people)} people</span><span class="chip">alarm ${meta.alarm_time}</span>
        <span class="chip warn">Assumed egress model</span></div>
      <div class="stats">
        <div class="stat"><div class="k">Safe at assembly</div><div class="v" id="e-safe">0</div></div>
        <div class="stat"><div class="k">Inside buildings</div><div class="v" id="e-in">0</div></div>
        <div class="stat"><div class="k">Moving outdoors</div><div class="v" id="e-move">0</div></div>
        <div class="stat"><div class="k">Density now</div><div class="v" id="e-dens">0<small>people per m²</small></div></div>
      </div>
      <div class="result">
        <div><div class="k">Everyone safe</div><div class="big">${mmss(m.t_total_s)}</div></div>
        <div class="mini"><span>50% <b>${mmss(m.t50_s)}</b></span><span>90% <b>${mmss(m.t90_s)}</b></span>
          <span>Buildings empty <b>${mmss(m.t_all_out_of_buildings_s)}</b></span>
          <span>Peak density <b class="lvl-${m.peak_density_level}">${m.peak_density} people per m²</b></span></div>
      </div>
      <div class="chart"><div class="hd"><b>Progress</b><span id="e-frac"></span></div>
        <div class="hd"><span><span class="key" style="--c:#8892a6;margin:0">inside</span><span class="key" style="--c:#ffb547">moving</span><span class="key" style="--c:${SAFE_COLOR}">safe</span></span></div>
        <canvas id="evac-chart"></canvas></div>
      <h2 style="margin-top:18px">Bottlenecks</h2>
      <div class="list" style="margin-top:0">
        ${replay.buildings.flatMap((b) => b.doors.map((d) => ({ ...d, b: b.name }))).sort((a, b) => b.max_wait_s - a.max_wait_s).slice(0, 4).map((d) => `
          <div class="row" data-xy="${d.xy}"><span class="sw" style="background:#ff5c5c"></span><span class="nm">${d.b} exit</span>
            <span class="cap">wait ${mmss(d.max_wait_s)} · queue ${d.max_queue}</span></div>`).join("")}
        ${replay.hotspots.slice(0, 4).map((h) => `
          <div class="row" data-xy="${h.xy}"><span class="sw" style="background:${h.peak >= thr.danger ? "#ff3b3b" : "#ffb547"}"></span>
            <span class="nm">Crowd near ${h.near}</span><span class="cap">${h.peak} people per m² @ ${mmss(h.t)}</span></div>`).join("") ||
          `<div class="row"><span class="nm" style="color:var(--muted)">No outdoor spot reached ${thr.warn} people per m²</span></div>`}
      </div>
      <h2 style="margin-top:18px">Buildings</h2>
      <div class="list" style="margin-top:0">${replay.buildings.map((b, i) => `
        <div class="row" data-b="${b.id}"><span class="sw" style="background:${b.trigger ? "#ff5c5c" : "#8892a6"}"></span><div class="meta">
          <div style="display:flex;gap:8px"><span class="nm">${b.name}</span><span class="cap" id="eb-${i}">${b.occupants} · clear ${mmss(b.cleared_s)}</span></div>
          <div class="bar hot" id="ebar-${i}"><div style="width:100%"></div></div></div></div>`).join("")}
      </div>
      <h2 style="margin-top:18px">Assembly points</h2>
      <div class="list" style="margin-top:0">${m.per_assembly_point.map((a) => `
        <div class="row"><span class="sw" style="background:${SAFE_COLOR}"></span><span class="nm">${a.name}</span>
          <span class="cap">${fmt(a.people)} · ${a.m2_per_person} m²/p</span></div>`).join("")}
      </div>
      <div class="foot"><b>*</b> ${meta.note} Density thresholds: warn ${thr.warn}, danger ${thr.danger} people per m² (assumptions.yaml).</div>`,

    bindSummary() {
      $("#info").querySelectorAll("[data-xy]").forEach((r) => (r.onclick = () => view.focusPoint(...r.dataset.xy.split(",").map(Number))));
      $("#info").querySelectorAll("[data-b]").forEach((r) => (r.onclick = () => {
        const mesh = view.buildingMeshes.find((x) => x.userData.building.id === r.dataset.b);
        ctx.select(mesh);
      }));
    },
    buildingStats(b, stat) {
      const eb = replay.buildings.find((x) => x.id === b.id);
      return eb ? stat("Occupants at alarm", fmt(eb.occupants), "") + stat("Cleared after", mmss(eb.cleared_s), "") : "";
    },
    tooltipExtra(b) {
      const eb = replay.buildings.find((x) => x.id === b.id);
      return eb ? ` · ${eb.occupants} evacuated, clear ${mmss(eb.cleared_s)}` : "";
    },

    refresh(T, panel) {
      const f = frameAt(T), st = crowd.stats;
      const inside = series.inside[f] ?? 0;
      $("#pl-move").textContent = fmt(st.moving);
      $("#pl-safe").textContent = fmt(st.parked);
      $("#pl-in").textContent = fmt(T < meta.frame_dt ? m.in_buildings_at_alarm : inside);
      const lv = level(st.maxDensity);
      const alert = $("#alert");
      alert.className = `notice alert ${lv}`;
      alert.innerHTML = lv === "ok" ? "" : `<span class="dot"></span>${lv === "danger" ? "DANGER – too crowded" : "Very crowded"}: ${st.maxDensity.toFixed(1)} people per m²`;
      if (panel !== "summary") return;
      $("#e-safe").innerHTML = `${fmt(st.parked)}<small>${pctOf(st.parked)}</small>`;
      $("#e-in").textContent = fmt(T < meta.frame_dt ? m.in_buildings_at_alarm : inside);
      $("#e-move").textContent = fmt(st.moving);
      $("#e-dens").innerHTML = `<span class="lvl-${lv}">${st.maxDensity.toFixed(2)}</span><small>people per m²</small>`;
      $("#e-frac").textContent = `${pctOf(st.parked)} safe`;
      replay.buildings.forEach((b, i) => {
        const left = T < meta.frame_dt ? b.occupants : b.series[f] ?? 0;
        $(`#eb-${i}`).textContent = left ? `${left} left of ${b.occupants}` : `clear at ${mmss(b.cleared_s)}`;
        $(`#ebar-${i}`).firstElementChild.style.width = `${(left / Math.max(1, b.occupants)) * 100}%`;
      });
      const cv = $("#evac-chart");
      if (cv) drawArea(cv, [[series.inside, "#8892a6"], [series.moving, "#ffb547"], [series.arrived, SAFE_COLOR]],
        m.people, T / replay.end_t);
    },
  };
}
