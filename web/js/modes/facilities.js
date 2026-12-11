// Mode: Canteen & library load (scenario 6b). Replays the normal day (people) and adds queue towers,
// seat use and wait times for every food place and the library (queue model in Python), a live
// density heatmap of the outdoor replay and per-building occupancy (from the normal-day mode).
import * as THREE from "three";
import { DensityHeat } from "../frames.js";
import { v3 } from "../scene.js";
import { setup as setupNormal } from "./normal.js";

const mmss = (s) => (s == null ? "–" : `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`);
const LVL_COL = { ok: 0x3ddc84, warn: 0xffb547, danger: 0xff3b3b };
const hex = (c) => `#${c.toString(16).padStart(6, "0")}`;
// wait levels (s) for display: ASSUMPTION — under 5 min fine, over 15 min a problem
const waitLevel = (s) => (s >= 900 ? "danger" : s >= 300 ? "warn" : "ok");

export async function setup(ctx) {
  const { view, replay, $, fmt, hhmm, toSec, drawArea, setTime } = ctx;
  const meta = replay.meta, F = replay.facilities, bin = replay.bin, d0 = replay.d0;
  const src = await (await fetch(`../output/runs/${meta.source}/replay.json`)).json();
  const base = setupNormal({ ...ctx, replay: src });
  base.population.set(Math.min(meta.agents, src.meta.agents));       // same people as the queue model
  // live density heatmap of everyone outdoors in the replay (same grid/colours as Stages 4–5)
  const xs = ctx.campus.boundary.map((p) => p[0]), ys = ctx.campus.boundary.map((p) => p[1]);
  const gx0 = Math.min(...xs) - 20, gy0 = Math.min(...ys) - 20;
  const heat = new DensityHeat(view.scene, { x0: gx0, y0: gy0, cell: 1, nx: Math.ceil(Math.max(...xs) + 20 - gx0),
    ny: Math.ceil(Math.max(...ys) + 20 - gy0), peak: [] }, meta.thresholds ?? { warn: 4, danger: 5 });
  let tick = 0;
  const foodW = F.filter((f) => f.kind === "food"), lib = F.find((f) => f.kind === "library");
  const binAt = (T) => Math.max(0, Math.min(F[0].series.queue.length - 1, Math.floor((T - d0) / bin)));

  // ---- 3D: a glowing queue tower + seat-use ring at each facility ----
  const markers = new THREE.Group();
  view.scene.add(markers);
  const towers = F.map((f) => {
    const mat = new THREE.MeshStandardMaterial({ color: 0x3ddc84, emissive: 0x3ddc84, emissiveIntensity: 0.6, transparent: true, opacity: 0.85 });
    const tower = new THREE.Mesh(new THREE.CylinderGeometry(1.6, 1.6, 1, 24).translate(0, 0.5, 0), mat);
    const ringMat = new THREE.MeshBasicMaterial({ color: 0x7c9cff, transparent: true, opacity: 0.55, depthWrite: false, toneMapped: false });
    const ring = new THREE.Mesh(new THREE.RingGeometry(3.2, 4.4, 48, 1, 0, 0.01).rotateX(-Math.PI / 2), ringMat);
    const back = new THREE.Mesh(new THREE.RingGeometry(3.2, 4.4, 48).rotateX(-Math.PI / 2),
      new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.1, depthWrite: false }));
    for (const o of [tower, ring, back]) { o.position.copy(v3(f.xy[0], f.xy[1], o === tower ? 0 : 0.6)); markers.add(o); }
    return { tower, ring, mat, frac: -1 };
  });

  const lunch = meta.lunch.map(toSec);
  const peakLv = (f) => waitLevel(f.metrics.wait_p90_s);
  const card = (f, k) => {
    const mm = f.metrics, food = f.kind === "food";
    return `
      <div class="fac result ${peakLv(f)}">
        <div class="fac-hd" data-xy="${f.xy}"><span class="sw" style="background:${food ? "#ffa928" : "#b18cff"}"></span>
          <div class="meta"><b>${f.name}</b><div class="sub">${fmt(f.seats)} seats* · ${food ? `${f.counters} serving counter${f.counters > 1 ? "s" : ""}*` : `${f.gates} entry gates*`}</div></div></div>
        <div class="fac-now">
          <div><div class="k">${food ? "In queue" : "Entry queue"}</div><div class="v" id="f-q-${k}">0</div></div>
          <div><div class="k">Wait now</div><div class="v" id="f-w-${k}">–</div></div>
          <div><div class="k">${food ? "Eating" : "Inside"}</div><div class="v" id="f-s-${k}">0</div></div>
        </div>
        <canvas id="f-ch-${k}"></canvas>
        <div class="mini">
          <span>Avg queue time <b class="lvl-${waitLevel(mm.wait_mean_s)}">${mmss(mm.wait_mean_s)}</b></span><span>Queue peak <b>${fmt(mm.peak_queue)}</b> @ ${hhmm(mm.peak_queue_at)}</span>
          <span>Visits <b>${fmt(mm.visits)}</b></span><span>Wait p90 <b class="lvl-${waitLevel(mm.wait_p90_s)}">${mmss(mm.wait_p90_s)}</b></span>
          ${food ? `<span>Gave up <b class="lvl-${mm.gave_up ? "danger" : "ok"}">${fmt(mm.gave_up)}</b></span><span>Seats peak <b>${mm.seat_use_peak_pct}%</b>${mm.peak_standing ? ` · ${fmt(mm.peak_standing)} standing` : ""}</span>`
                 : `<span>Inside peak <b>${fmt(mm.peak_inside)}</b> @ ${hhmm(mm.peak_inside_at)}</span><span>Seats peak <b class="lvl-${mm.over_capacity_min ? "danger" : "ok"}">${mm.seat_use_peak_pct}%</b></span>`}
        </div>
      </div>`;
  };

  return {
    ...base,
    title: "Canteen & library · day",
    population: null,
    startT: lunch[0] - 600,
    layers: [...base.layers, ["heat", "Density heatmap", heat.mesh], ["facilities", "Queue towers & seats", markers]],
    legendHTML: base.legendHTML +
      `<li><span class="sw" style="background:#3ddc84;color:#3ddc84"></span>Queue tower: wait &lt; 5 min</li>
       <li><span class="sw" style="background:#ffb547;color:#ffb547"></span>5–15 min</li>
       <li><span class="sw" style="background:#ff3b3b;color:#ff3b3b"></span>&gt; 15 min (height = people queuing)</li>
       <li><span class="sw" style="background:#7c9cff;color:#7c9cff"></span>Ring: share of seats taken</li>`,
    update(T, scale) {
      base.update(T, scale);
      if (tick++ % 3 === 0) {                                     // positions straight from the people mesh
        const a = base.crowd.mesh.instanceMatrix.array;
        heat.clear();
        for (let i = 0; i < base.crowd.n; i++) if (a[i * 16] > 0) heat.add(a[i * 16 + 12], -a[i * 16 + 14]);
        heat.compute();
      }
      const k = binAt(T);
      F.forEach((f, i) => {
        const t = towers[i], q = f.series.queue[k], w = f.series.wait[k];
        t.tower.scale.y = 0.3 + Math.min(40, q * 0.12);           // 0.12 m per person in the queue
        t.mat.color.setHex(LVL_COL[waitLevel(w)]); t.mat.emissive.setHex(LVL_COL[waitLevel(w)]);
        const frac = Math.min(1, (f.series.seated[k] + f.series.standing[k]) / f.seats);
        if (Math.abs(frac - t.frac) > 0.005) {
          t.frac = frac;
          t.ring.geometry.dispose();
          t.ring.geometry = new THREE.RingGeometry(3.2, 4.4, 48, 1, Math.PI / 2, -Math.max(0.01, frac) * Math.PI * 2).rotateX(-Math.PI / 2);
          t.ring.material.color.setHex(frac >= 1 ? 0xff3b3b : frac > 0.85 ? 0xffb547 : 0x7c9cff);
        }
      });
    },

    summaryHTML: () => `
      <div class="info-sub"><span class="chip">${fmt(meta.agents)} people · normal day</span>
        ${meta.exam_season ? '<span class="chip warn">Exam season*</span>' : ""}
        <span class="chip warn">Assumed seats, counters & service times</span></div>
      <div class="result ${waitLevel(meta.canteen_avg_wait_s)}">
        <div><div class="k">Average canteen queue time · all food places</div>
          <div class="big">${mmss(meta.canteen_avg_wait_s)} <small style="font-size:14px;font-weight:500">min</small></div></div>
        <div class="mini">
          <span>Gave up (no food) <b class="lvl-${foodW.some((f) => f.metrics.gave_up) ? "danger" : "ok"}">${fmt(foodW.reduce((n, f) => n + f.metrics.gave_up, 0))}</b></span>
          ${lib ? `<span>Avg library entry wait <b>${mmss(lib.metrics.wait_mean_s)}</b></span>` : ""}
          <span>Outdoor density now <b id="f-dens">–</b></span>
          ${lib ? `<span>Library seats peak <b class="lvl-${lib.metrics.over_capacity_min ? "danger" : "ok"}">${lib.metrics.seat_use_peak_pct}%</b></span>` : ""}
        </div>
      </div>
      <div class="jump"><button data-t="${toSec("10:55")}">Tea break</button><button data-t="${lunch[0]}">Lunch</button>
        <button data-t="${toSec("16:00")}">After class</button></div>
      ${F.map(card).join("")}
      <h2 style="margin-top:18px">Buildings · occupancy</h2>
      ${base.summaryHTML()}
      <div class="foot"><b>*</b> ${meta.note} Queue model: FIFO counters, served people keep a seat
        ${meta.facilities_cfg.canteen.eat_min.join("–")} min; people skip the queue if they would not get food in time.
        Edit <span class="mono">facilities:</span> in assumptions.yaml or run a what-if with <span class="mono">--counters</span>.
        The heatmap shows the normal-day replay (people standing at lawns/food points are spread schematically),
        so it raises no danger flags.</div>`,

    bindSummary() {
      $("#info").querySelectorAll("[data-xy]").forEach((r) => (r.onclick = () => view.focusPoint(...r.dataset.xy.split(",").map(Number), 110)));
      $("#info").querySelectorAll(".jump button").forEach((b) => (b.onclick = () => setTime(+b.dataset.t)));
    },

    refresh(T, panel, selected) {
      base.refresh(T, panel, selected);          // legend, on-campus stats, building occupancy list + panel
      if (panel !== "summary") return;
      $("#f-dens").textContent = `${heat.maxDensity.toFixed(2)} people per m²`;
      const k = binAt(T), marker = (T - d0) / (F[0].series.queue.length * bin);
      F.forEach((f, i) => {
        const s = f.series, w = s.wait[k];
        $(`#f-q-${i}`).textContent = fmt(s.queue[k]);
        $(`#f-w-${i}`).innerHTML = s.queue[k] || w ? `<span class="lvl-${waitLevel(w)}">${mmss(w)}</span>` : "–";
        $(`#f-s-${i}`).innerHTML = `${fmt(s.seated[k] + s.standing[k])}<small>${Math.round((100 * (s.seated[k] + s.standing[k])) / f.seats)}%</small>`;
        drawArea($(`#f-ch-${i}`), [[s.seated, "#7c9cff"], [s.queue, "#ffb547"]], Math.max(f.seats, f.metrics.peak_queue, 1), marker);
      });
    },
  };
}
