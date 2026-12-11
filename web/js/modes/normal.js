// Mode: Normal day — timetable-driven replay (scenario 1).
import { Crowd, PURPOSE_COLORS, PURPOSE_LABELS } from "../agents.js";

export function setup(ctx) {
  const { view, campus, replay, $, fmt, hhmm, toSec, swatch, drawArea } = ctx;
  const crowd = new Crowd(view.scene, replay);
  const placeIndex = new Map(replay.places.map((p, i) => [p.id, i]));
  const occOf = (b) => { const pi = placeIndex.get(b.id); return pi === undefined ? 0 : crowd.occupancy[pi]; };
  const periods = replay.meta.periods.map(([a, b]) => [toSec(a), toSec(b)]);
  const lunch = replay.meta.lunch.map(toSec);
  let curve = null;

  function phase(t) {
    const k = periods.findIndex(([a, b]) => t >= a && t < b);
    if (k >= 0) return `Period ${k + 1}`;
    if (t >= lunch[0] && t < lunch[1]) return "Lunch";
    if (t < periods[0][0]) return "Arrivals";
    if (t >= periods.at(-1)[1]) return "Departures";
    return "Class change";
  }

  function drawChart(T) {
    const cv = $("#day-chart");
    if (!cv || !curve) return;
    const max = Math.max(...curve.on, 1);
    drawArea(cv, [[curve.on, "#7c9cff"], [curve.walk, "#4fe3c1"]], max, (T - curve.d0) / (curve.d1 - curve.d0));
    $("#s-peak").textContent = `peak ${fmt(max)} at ${hhmm(curve.d0 + curve.on.indexOf(max) * curve.bin)}`;
  }

  return {
    crowd,
    title: replay.meta.exam_season ? "Normal day · exam season" : "Normal day · live",
    range: replay.meta.day,
    startT: 8 * 3600,
    speeds: [10, 60, 300], defaultSpeed: 60,
    sunHour: (T) => T / 3600,
    clock: (T) => ({ time: hhmm(T), phase: phase(T) }),
    ticks: [...replay.meta.periods.map(([a, b]) => [toSec(a), toSec(b), ""]), [...lunch, "lunch"]],
    layers: [["people", "People", crowd.mesh]],
    population: {
      max: replay.meta.agents, value: crowd.n,
      set(n) { crowd.setCount(n); curve = crowd.dayCurve(); },
    },
    legendHTML:
      PURPOSE_LABELS.map((l, i) => `<li><span class="sw" style="background:${PURPOSE_COLORS[i]};color:${PURPOSE_COLORS[i]}"></span>${l}<span class="n" id="pl-${i}">0</span></li>`).join("") +
      `<li><span class="sw" style="background:#f4f1ea;color:#f4f1ea"></span>Standing outdoors<span class="n" id="pl-out">0</span></li>`,
    update: (T, scale) => crowd.update(T, scale),

    summaryHTML: () => `
      <div class="info-sub"><span class="chip">${campus.meta.schematic ? "Schematic layout" : "OSM footprints"}</span>
        <span class="chip warn">Made-up people, not real students</span></div>
      <div class="stats">
        <div class="stat"><div class="k">On campus</div><div class="v" id="s-on">–</div></div>
        <div class="stat"><div class="k">Walking now</div><div class="v" id="s-walk">–</div></div>
        <div class="stat"><div class="k">Indoors</div><div class="v" id="s-in">–</div></div>
        <div class="stat"><div class="k">Outdoors</div><div class="v" id="s-out">–</div></div>
      </div>
      <div class="chart"><div class="hd"><b>Today</b><span id="s-peak"></span></div>
        <div class="hd"><span><span class="key" style="--c:#7c9cff;margin:0">on campus</span><span class="key" style="--c:#4fe3c1">walking</span></span></div>
        <canvas id="day-chart"></canvas></div>
      <div class="list">${campus.buildings.map((x, i) => `
        <div class="row" data-i="${i}">${swatch(x.type)}<div class="meta"><div style="display:flex;gap:8px">
          <span class="nm">${x.name}</span><span class="cap" id="occ-${i}">0 / ${fmt(x.capacity)}</span></div>
          <div class="bar" id="bar-${i}"><div style="width:0"></div></div></div></div>`).join("")}
      </div>
      <div class="foot"><b>*</b> ${campus.meta.note} ${replay.meta.note}</div>`,

    buildingStats: (b, stat) => stat("Inside now", "0", "", "", "b-occ") + stat("Load", "0", "capacity", "%", "b-load"),
    tooltipExtra: (b) => ` · ${fmt(occOf(b))} inside`,

    refresh(T, panel, selected) {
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
        drawChart(T);
      } else if (selected && $("#b-occ")) {
        const occ = occOf(selected);
        $("#b-occ").textContent = fmt(occ);
        $("#b-load").innerHTML = `${selected.capacity ? Math.round((occ / selected.capacity) * 100) : 0}<small>%</small>`;
      }
    },
  };
}
