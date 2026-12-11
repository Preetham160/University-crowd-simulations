// Mode: College event / fest (scenario 5) — ingress, crowd in the venue, egress, with danger flags.
import * as THREE from "three";
import { FrameCrowd } from "../frames.js";
import { v3 } from "../scene.js";

const mmss = (s) => (s == null ? "–" : `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`);

export function setup(ctx) {
  const { view, campus, replay, traj, $, fmt, hhmm, drawArea, setTime } = ctx;
  const m = replay.metrics, meta = replay.meta, thr = meta.thresholds, tm = replay.time;
  const N = meta.agents, ag = replay.agents;
  const level = (d) => (d >= thr.danger ? "danger" : d >= thr.warn ? "warn" : "ok");
  const LEVEL_TXT = { ok: "OK", warn: "WARN", danger: "DANGER" };

  // people stand at their spot in the venue from arrival until the event ends
  const park = { from: new Float32Array(N), to: new Float32Array(N).fill(tm.end), x: new Float32Array(N), y: new Float32Array(N) };
  for (let i = 0; i < N; i++) {
    park.from[i] = ag.in_venue[i] ?? Infinity;
    park.x[i] = ag.spot[i][0]; park.y[i] = ag.spot[i][1];
  }
  const crowd = new FrameCrowd(view.scene, {
    N, traj, thresholds: thr, density: replay.density, park, parkColor: null, parkInDensity: true,
    segments: replay.traj_segments ?? replay.segments,
  });

  // ---- scene markers: venue outline + stage, gate openings coloured by their peak level ----
  const markers = new THREE.Group();
  view.scene.add(markers);
  const ring = replay.venue.polygon;
  markers.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints([...ring, ring[0]].map(([x, y]) => v3(x, y, 0.6))),
    new THREE.LineBasicMaterial({ color: 0xb18cff })));
  {
    const xs = ring.map((p) => p[0]), ys = ring.map((p) => p[1]);
    const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
    const side = replay.venue.stage_side, cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
    const [sx, sy, w, d] = { north: [cx, y1 - 4, 30, 6], south: [cx, y0 + 4, 30, 6], east: [x1 - 4, cy, 6, 30], west: [x0 + 4, cy, 6, 30] }[side];
    const stage = new THREE.Mesh(new THREE.BoxGeometry(w, 1.6, d), new THREE.MeshStandardMaterial({ color: 0x2b2f3a, emissive: 0xb18cff, emissiveIntensity: 0.35 }));
    stage.position.copy(v3(sx, sy, 0.8));
    stage.castShadow = true;
    markers.add(stage);
  }
  const LVL_COL = { ok: 0x3ddc84, warn: 0xffb547, danger: 0xff3b3b };
  for (const [k, g] of replay.gate_shapes.entries()) {
    const gm = replay.gates[k];
    const shape = new THREE.Shape(g.throat.map(([x, y]) => new THREE.Vector2(x, y)));
    const mesh = new THREE.Mesh(new THREE.ShapeGeometry(shape).rotateX(-Math.PI / 2),
      new THREE.MeshBasicMaterial({ color: LVL_COL[gm.level], transparent: true, opacity: 0.35, depthWrite: false }));
    mesh.position.y = 0.45;
    markers.add(mesh);
  }
  for (const h of replay.hotspots.filter((h) => h.level !== "ok")) {
    const pin = new THREE.Mesh(new THREE.ConeGeometry(1.4, 4, 16).rotateX(Math.PI).translate(0, 4, 0),
      new THREE.MeshStandardMaterial({ color: LVL_COL[h.level], emissive: 0xff5c2c, emissiveIntensity: 0.5 }));
    pin.position.copy(v3(h.xy[0], h.xy[1]));
    markers.add(pin);
  }

  const phase = (T) => (T < tm.start ? "Arrivals" : T < tm.end ? "Event in progress" : "Departure");
  const seg = replay.segments, nIn = seg[0].n;
  const sIn = (k) => replay.series[k].slice(0, nIn), sOut = (k) => replay.series[k].slice(nIn);
  const flag = (lv, txt) => `<b class="lvl-${lv}">${txt}</b>`;

  return {
    title: "Event · replay",
    range: [tm.first, tm.last],
    startT: tm.start - 20 * 60,
    speeds: [5, 30, 120], defaultSpeed: 30,
    sunHour: (T) => T / 3600,
    clock: (T) => ({ time: hhmm(T), phase: `${phase(T)} · ${meta.venue}` }),
    ticks: [[tm.first, seg[0].t0 + seg[0].dt * seg[0].n, ""], [tm.start, tm.end, "lunch"], [tm.end, tm.last, ""]],
    layers: [["people", "People", crowd.mesh], ["heat", "Density heatmap", crowd.heat], ["markers", "Venue, gates & hotspots", markers]],
    population: null,
    legendHTML: `
      <li><span class="sw" style="background:#5b99ff;color:#5b99ff"></span>Room to move (&lt; ${thr.warn / 2} people per m²)<span class="n" id="pl-move">0</span></li>
      <li><span class="sw" style="background:#ffc040;color:#ffc040"></span>Crowded (≥ ${thr.warn / 2} people per m²)</li>
      <li><span class="sw" style="background:#ff4d3a;color:#ff4d3a"></span>Very crowded (≥ ${thr.warn} people per m²)</li>
      <li><span class="sw" style="background:#b18cff;color:#b18cff"></span>In the venue<span class="n" id="pl-venue">0</span></li>`,
    update: (T, scale) => crowd.update(T, scale),

    summaryHTML: () => `
      <div class="info-sub"><span class="chip">${meta.venue}</span><span class="chip">${fmt(N)} people</span>
        <span class="chip">${meta.start} · ${meta.duration_min} min</span><span class="chip warn">Assumed arrivals & packing</span></div>
      <div class="jump">
        <button data-t="${tm.start - 30 * 60}">Doors open</button><button data-t="${tm.start}">Start</button>
        <button data-t="${tm.end}">Departure</button></div>
      <div class="stats">
        <div class="stat"><div class="k">In venue</div><div class="v" id="v-in">0</div></div>
        <div class="stat"><div class="k">Moving</div><div class="v" id="v-move">0</div></div>
        <div class="stat"><div class="k">Density now</div><div class="v" id="v-dens">0</div></div>
        <div class="stat"><div class="k">Left campus</div><div class="v" id="v-left">0</div></div>
      </div>
      <div class="result ${m.worst.level}">
        <div><div class="k">Worst crowding · ${m.worst.where}</div>
          <div class="big">${m.worst.density} <small>people per m²</small> ${flag(m.worst.level, LEVEL_TXT[m.worst.level])}</div></div>
        <div class="mini">
          <span>Venue front <b class="lvl-${m.venue_level}">${m.venue_peak_density}</b></span><span>Venue mean <b>${m.venue_mean_density}</b></span>
          <span>Paths peak <b class="lvl-${m.path_level}">${m.path_peak_density}</b></span><span>Last arrival <b>${m.last_arrival}</b></span>
          <span>90% gone <b>${mmss(m.egress_90_s)}</b></span><span>All gone <b>${mmss(m.egress_total_s)}</b></span>
          ${m.turned_away ? `<span style="grid-column:1/3">${flag("danger", `Venue full: ${fmt(m.turned_away)} could not fit`)}</span>` : ""}
          ${m.venue_over_capacity ? `<span style="grid-column:1/3">${flag("warn", "Packed above the assumed densities")}</span>` : ""}
        </div>
      </div>
      <div class="chart"><div class="hd"><b>Arrivals</b><span>people in venue · walking</span></div><canvas id="ch-in"></canvas></div>
      <div class="chart"><div class="hd"><b>Departure</b><span>walking · path density</span></div><canvas id="ch-out"></canvas></div>
      <h2 style="margin-top:18px">Gates</h2>
      <div class="list" style="margin-top:0">${replay.gates.map((g) => `
        <div class="row" data-xy="${g.xy}"><span class="sw" style="background:#${LVL_COL[g.level].toString(16).padStart(6, "0")}"></span>
          <div class="meta"><div style="display:flex;gap:8px"><span class="nm">${g.name.replace(" (assumed)", "").replace(" (unnamed in OSM)", "")} · ${g.width_m} m*</span>
            <span class="cap">${fmt(g.people)} ppl</span></div>
            <div class="sub">peak <b class="lvl-${g.level}">${g.peak_density} people per m²</b> · ${g.peak_flow_per_min}/min (${g.peak_specific_flow} p/m/s) · clear ${mmss(g.egress_clear_s)}</div></div></div>`).join("")}
      </div>
      <h2 style="margin-top:18px">Crowding hotspots</h2>
      <div class="list" style="margin-top:0">${replay.hotspots.slice(0, 5).map((h) => `
        <div class="row" data-xy="${h.xy}"><span class="sw" style="background:#${LVL_COL[h.level].toString(16).padStart(6, "0")}"></span>
          <span class="nm">Path near ${h.near}</span><span class="cap"><b class="lvl-${h.level}">${h.peak}</b> people per m² @ ${hhmm(h.t)}</span></div>`).join("") ||
        `<div class="row"><span class="nm" style="color:var(--muted)">No path reached ${thr.warn * 0.75} people per m²</span></div>`}
      </div>
      <div class="foot"><b>*</b> ${meta.note} Venue ${fmt(m.venue_area_m2)} m² holds ~${fmt(m.venue_room_at_assumed_density)} at the assumed packing.
        Thresholds: warn ${thr.warn}, danger ${thr.danger} people per m² (assumptions.yaml).</div>`,

    bindSummary() {
      $("#info").querySelectorAll("[data-xy]").forEach((r) => (r.onclick = () => view.focusPoint(...r.dataset.xy.split(",").map(Number))));
      $("#info").querySelectorAll(".jump button").forEach((b) => (b.onclick = () => setTime(+b.dataset.t)));
    },

    refresh(T, panel) {
      const st = crowd.stats, lv = level(st.maxDensity);
      const left = ag.left.reduce((n, t) => n + (t != null && t <= T ? 1 : 0), 0);
      $("#pl-move").textContent = fmt(st.moving);
      $("#pl-venue").textContent = fmt(st.parked);
      const alert = $("#alert");
      alert.className = `notice alert ${lv}`;
      alert.innerHTML = lv === "ok" ? "" : `<span class="dot"></span>${lv === "danger" ? "DANGER – too crowded" : "Very crowded"}: ${st.maxDensity.toFixed(1)} people per m²`;
      if (panel !== "summary") return;
      $("#v-in").textContent = fmt(st.parked);
      $("#v-move").textContent = fmt(st.moving);
      $("#v-dens").innerHTML = `<span class="lvl-${lv}">${st.maxDensity.toFixed(2)}</span><small>people per m²</small>`;
      $("#v-left").textContent = fmt(left);
      const pos = (s) => (T - s.t0) / (s.dt * Math.max(1, s.n - 1));
      drawArea($("#ch-in"), [[sIn("in_venue"), "#b18cff"], [sIn("moving"), "#4fe3c1"]], N, pos(seg[0]));
      const pd = sOut("path_max_density"), mv = sOut("moving");
      drawArea($("#ch-out"), [[mv, "#4fe3c1"], [pd.map((d) => (d / thr.danger) * N), "#ff6b6b"]], N, pos(seg[1]));
    },
  };
}
