// Stage 8: what-if control panel + before/after comparison. Stage 9: optimizer sheet. Stage 10: "Ask" sheet
// (typed request -> /api/ask -> confirm card -> run / optimizer -> plain explanation from /api/explain).
//  - What-if sheet: change the current run's settings (population, time, rain, timings, canteen capacity,
//    closed gates, exits, shuttles ...) and run a new simulation through scripts/serve.py's /api/whatif.
//  - Compare sheet: headline KPIs of two runs side by side (from output/runs/index.json) with the change,
//    plus their main curves overlaid. Opens with ?compare=<run id> (before) against the current run (after).

const $ = (s, el = document) => el.querySelector(s);
const fmt = (n) => Number(n).toLocaleString("en-IN");
const hhmm = (s) => `${String(Math.floor(s / 3600) % 24).padStart(2, "0")}:${String(Math.floor((s % 3600) / 60)).padStart(2, "0")}`;
const mmss = (s) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, "0")}`;
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const short = (s) => s.replace(/ \((assumed|unnamed in OSM)\)/, "");
const SCN = { normal_day: "Normal day", evacuation: "Evacuation", event: "Event", class_change: "Class change",
  facilities: "Canteen & library", traffic: "Buses & parking" };

/** KPI value -> text by unit. */
function show(v, unit) {
  if (v == null) return "–";
  if (unit === "s") return mmss(v);
  if (unit === "p/m2") return `${v.toFixed(2)} <small>people per m²</small>`;
  if (unit === "%") return `${Math.round(v)}<small>%</small>`;
  return fmt(Math.round(v));
}
/** Change from a to b: text + class (better / worse / same / none). */
function change(a, b, k) {
  if (a == null || b == null) return ["–", "none"];
  const d = b - a;
  if (Math.abs(d) < 1e-9 || (k.unit === "s" && Math.abs(d) < 0.5)) return ["no change", "same"];
  const txt = (d > 0 ? "+" : "−") + (k.unit === "s" ? mmss(Math.abs(d)) : k.unit === "p/m2" ? Math.abs(d).toFixed(2)
    : k.unit === "%" ? `${Math.round(Math.abs(d))} pts` : fmt(Math.round(Math.abs(d))));
  const pct = a ? ` <small>${d > 0 ? "+" : "−"}${Math.abs((100 * d) / a).toFixed(0)}%</small>` : "";
  const cls = k.better === "none" ? "none" : (d < 0) === (k.better === "lower") ? "better" : "worse";
  return [txt + pct, cls];
}

export function setupWhatIf({ runs, runId, replay, params, staticDemo = false }) {
  const scenario = replay?.meta.scenario ?? "normal_day";
  const me = runs.find((r) => r.id === runId) ?? { id: runId, scenario, label: "Normal day", args: {} };
  const sheet = document.createElement("div");
  sheet.className = "sheet-wrap";
  sheet.innerHTML = `<div class="glass sheet"><button class="x" title="Close (Esc)">×</button><div class="body"></div></div>`;
  document.body.append(sheet);
  const body = $(".body", sheet);
  const close = () => sheet.classList.remove("open");
  $(".x", sheet).onclick = close;
  sheet.onclick = (e) => { if (e.target === sheet) close(); };
  addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
  const open = (html, wide = false) => {
    body.innerHTML = html;
    $(".sheet", sheet).classList.toggle("wide", wide);
    sheet.classList.add("open");
  };

  // -------------------------------------------------------------- compare
  const sameScenario = runs.filter((r) => r.scenario === scenario && r.kpis);
  function compare(aId, bId) {
    const A = runs.find((r) => r.id === aId), B = runs.find((r) => r.id === bId);
    const opts = (sel) => sameScenario.map((r) => `<option value="${r.id}" ${r.id === sel ? "selected" : ""}>${esc(r.label)}</option>`).join("");
    if (!A || !B) {
      return open(`<h3>Before / after</h3><p class="lead">You need two runs of the same situation. Make a new one with
        <b>What-if</b>, then compare it here.</p>`);
    }
    const rows = A.kpis.map((k) => {
      const kb = B.kpis.find((x) => x.k === k.k) ?? {};
      const [txt, cls] = change(k.v, kb.v, k);
      return { k, kb, txt, cls, rel: k.v ? Math.abs((kb.v - k.v) / k.v) : 0 };
    });
    const best = rows.filter((r) => r.cls === "better").sort((x, y) => y.rel - x.rel)[0];
    const worst = rows.filter((r) => r.cls === "worse").sort((x, y) => y.rel - x.rel)[0];
    // one-line summary on the headline metric (the first KPI of the scenario)
    const head = rows.find((r) => r.k.better !== "none");
    const pctTxt = head && head.k.v ? Math.abs((100 * (head.kb.v - head.k.v)) / head.k.v).toFixed(0) : 0;
    const line = !head || head.cls === "same" ? `No change in <b>${(head?.k.label ?? "the main number").toLowerCase()}</b>.`
      : `Your change made <b>${head.k.label.toLowerCase()}</b> <b class="${head.cls}">${pctTxt}% ${head.cls === "better" ? "better" : "worse"}</b>
         (${show(head.k.v, head.k.unit)} → ${show(head.kb.v, head.k.unit)})${head.cls === "better"
           ? (worst ? `, but ${worst.k.label.toLowerCase()} got worse` : "") : (best ? `, but ${best.k.label.toLowerCase()} got better` : "")}.`;
    const cA = A.curves ?? (A.curve ? [A.curve] : []), cB = B.curves ?? (B.curve ? [B.curve] : []);
    const pairs = cA.map((c, i) => [c, cB.find((x) => x.label === c.label) ?? cB[i]]).filter(([x, y]) => x && y);
    open(`
      <h3>Before / after</h3>
      <p class="lead">Both runs use the same pretend people doing the same things — only your change is different. All numbers are assumed until calibrated.</p>
      <div class="pair">
        <label><span class="tag a">Before</span><select id="cmp-a">${opts(aId)}</select></label>
        <span class="arrow">→</span>
        <label><span class="tag b">After</span><select id="cmp-b">${opts(bId)}</select></label>
      </div>
      ${(A.mode === "preview") !== (B.mode === "preview") ? `<div class="warnbox">One run is a quick <b>Fast preview</b> and the other is a careful
        Full accuracy run, so part of the difference is just the rough preview. Compare two of the same kind before deciding.</div>` : ""}
      ${A.mode === "preview" && B.mode === "preview" ? `<div class="warnbox">Both runs are <b>preview – approximate</b> (quick, rough numbers).
        Run them again with Full accuracy before relying on them.</div>` : ""}
      ${B.whatif || A.whatif ? `<div class="changes">${[["Before", A], ["After", B]].filter(([, r]) => r.whatif)
        .map(([w, r]) => `<span class="chip">${w}: ${esc(r.label.split("what-if: ")[1] ?? "")}</span>`).join("")}</div>` : ""}
      <div class="oneline">${line}</div>
      <div class="verdict">
        ${best ? `<div class="v better"><div class="k">Biggest improvement</div><b>${best.k.label}</b><span>${best.txt}</span></div>` : ""}
        ${worst ? `<div class="v worse"><div class="k">Biggest downside</div><b>${worst.k.label}</b><span>${worst.txt}</span></div>` : ""}
        ${!best && !worst ? `<div class="v"><div class="k">Result</div><b>Nothing changed in a way we can measure</b></div>` : ""}
      </div>
      <table class="kpis">
        <thead><tr><th>What we measured</th><th>Before</th><th>After</th><th>Change</th></tr></thead>
        <tbody>${rows.map(({ k, kb, txt, cls }) => `<tr><td>${k.label}</td><td>${show(k.v, k.unit)}</td>
          <td>${show(kb.v, k.unit)}</td><td class="${cls}">${txt}</td></tr>`).join("")}</tbody>
      </table>
      <div class="charts">${pairs.map(([c], i) => `<div class="chart"><div class="hd"><b>${c.label}</b><span>
        <span class="key" style="--c:#8b94ab">before</span><span class="key" style="--c:#4fe3c1">after</span></span></div>
        <canvas id="cmp-ch${i}"></canvas><div class="axis" id="cmp-ax${i}"></div></div>`).join("")}</div>
      <div class="actions"><a class="btn ghost" href="?scenario=${A.id}">Open “before”</a>
        <a class="btn" href="?scenario=${B.id}&compare=${A.id}">Open “after”</a></div>`);
    $("#cmp-a").onchange = (e) => compare(e.target.value, bId);
    $("#cmp-b").onchange = (e) => compare(aId, e.target.value);
    requestAnimationFrame(() => pairs.forEach(([a, b], i) => drawCurves($(`#cmp-ch${i}`), $(`#cmp-ax${i}`), a, b)));
  }

  function drawCurves(cv, ax, a, b) {
    const dpr = devicePixelRatio, w = cv.clientWidth, h = cv.clientHeight;
    cv.width = w * dpr; cv.height = h * dpr;
    const g = cv.getContext("2d");
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    const all = [...a.t, ...b.t], t0 = Math.min(...all), t1 = Math.max(...all);
    const vmax = Math.max(1e-6, ...a.v.filter((v) => v != null), ...b.v.filter((v) => v != null)) * 1.08;
    const X = (t) => ((t - t0) / Math.max(1, t1 - t0)) * w, Y = (v) => h - (v / vmax) * (h - 8);
    g.strokeStyle = "rgba(255,255,255,.06)";
    for (let i = 1; i < 4; i++) { g.beginPath(); g.moveTo(0, (h * i) / 4); g.lineTo(w, (h * i) / 4); g.stroke(); }
    for (const [c, color, fill] of [[a, "#8b94ab", false], [b, "#4fe3c1", true]]) {
      g.beginPath();
      c.t.forEach((t, i) => c.v[i] != null && g[i ? "lineTo" : "moveTo"](X(t), Y(c.v[i])));
      g.strokeStyle = color; g.lineWidth = fill ? 2 : 1.5; g.setLineDash(fill ? [] : [4, 3]); g.stroke();
      if (fill) {
        g.lineTo(X(c.t.at(-1)), h); g.lineTo(X(c.t[0]), h); g.closePath();
        const gr = g.createLinearGradient(0, 0, 0, h);
        gr.addColorStop(0, "rgba(79,227,193,.25)"); gr.addColorStop(1, "rgba(79,227,193,0)");
        g.fillStyle = gr; g.fill();
      }
    }
    const lab = (t) => (t1 - t0 < 4 * 3600 && t0 < 3600 * 3 ? mmss(t) : hhmm(t));   // evacuation: time since alarm
    const unit = a.unit === "p/m2" ? " people per m²" : "";
    ax.innerHTML = `<span>${lab(t0)}</span><span>max ${vmax / 1.08 >= 10 ? fmt(Math.round(vmax / 1.08)) : (vmax / 1.08).toFixed(2)}${unit}</span><span>${lab(t1)}</span>`;
  }

  // plain names for run settings ("agents 5000" -> "5,000 people")
  const ARG = { agents: (v) => `${fmt(+v)} people`, attendance: (v) => `${fmt(+v)} attending`, period: (v) => `class period ${v}`,
    time: (v) => `at ${v}`, start: (v) => `starts ${v}`, trigger: (v) => `alarm in ${short(String(v))}`, venue: (v) => `at ${v}`,
    source: (v) => (v === "normal_day_exam" ? "exam season" : "normal day") };
  const argTxt = (k, v) => (ARG[k] ? ARG[k](v) : `${k} ${v}`);

  // -------------------------------------------------------------- what-if form
  let spec = null;
  async function whatIf() {
    open(`<h3>What-if</h3><p class="lead">Loading controls…</p>`);
    spec = spec ?? await fetch("/api/whatif/spec").then((r) => (r.ok ? r.json() : null)).catch(() => null);
    if (!spec) {
      return open(`<h3>What-if</h3><p class="lead">This panel needs the local server running:
        <span class="mono">.venv/bin/python scripts/serve.py</span>, then reload this page.</p>`);
    }
    const sc = spec.scenarios[scenario], O = spec.options;
    const jobs = await fetch("/api/runs").then((r) => r.json()).catch(() => []);
    let pre = null;                                              // filled in from the Ask sheet ("Edit")
    try { pre = JSON.parse(params.get("prefill") ?? "null"); } catch { pre = null; }
    if (pre?.scenario !== scenario) pre = null;
    const base = { ...(me.args ?? {}), ...(pre?.args ?? {}) };
    const wi0 = JSON.parse(JSON.stringify(pre?.whatif ?? me.whatif ?? {}));     // start from this run's what-if (if any)
    const num = (id, label, v, attrs = "", hint = "") => `<label class="fld"><span>${label}</span>
      <input id="${id}" type="number" value="${v ?? ""}" ${attrs}/>${hint ? `<em>${hint}</em>` : ""}</label>`;
    const sel = (id, label, options, v) => `<label class="fld"><span>${label}</span><select id="${id}">${options
      .map(([val, txt]) => `<option value="${esc(val)}" ${String(val) === String(v) ? "selected" : ""}>${esc(txt)}</option>`).join("")}</select></label>`;
    const tog = (id, label, on, hint) => `<div class="tg ${on ? "on" : ""}" data-id="${id}"><span class="switch"></span>
      <div><b>${label}</b>${hint ? `<em>${hint}</em>` : ""}</div></div>`;

    // base settings (as CLI arguments of the run script)
    const argHTML = sc.args.map((k) => {
      if (k === "agents") return num("a-agents", "Number of people", base.agents ?? replay?.meta.agents, `min="${O.population.min}" max="${O.population.max}" step="100"`);
      if (k === "attendance") return num("a-attendance", "People attending", base.attendance, `min="100" max="12000" step="100"`);
      if (k === "time") return `<label class="fld"><span>Fire alarm time</span><input id="a-time" type="time" value="${base.time ?? "11:30"}"/></label>`;
      if (k === "start") return `<label class="fld"><span>Event starts at</span><input id="a-start" type="time" value="${base.start ?? "18:00"}"/></label>`;
      if (k === "period") return sel("a-period", "Classes changing for", O.periods.map((p, i) => [i + 1, `Period ${i + 1} · ${p[0]}`]), base.period ?? 3);
      if (k === "trigger") return sel("a-trigger", "Fire alarm in", O.buildings.map((b) => [b, short(b)]), base.trigger ?? replay?.meta.trigger);
      if (k === "venue") return sel("a-venue", "Venue", O.venues.map((v) => [v, v]), base.venue ?? replay?.meta.venue);
      if (k === "source") return sel("a-source", "Type of day", [["normal_day", "Normal day"], ["normal_day_exam", "Exam season"]], base.source ?? "normal_day");
      return "";
    }).join("");

    const C = new Set(sc.controls);
    const block = (title, html, note = "") => `<section class="grp"><h4>${title}</h4>${note ? `<p class="note">${note}</p>` : ""}${html}</section>`;
    let ctl = "";
    if (C.has("rain")) ctl += block("Weather", tog("rain", "Rain", wi0.rain,
      `people walk a little slower outside, and ${Math.round(O.rain.indoor_preference * 100)}% of those who would sit on the lawns stay indoors`));
    if (C.has("offsets")) ctl += block("Start classes later", `<div class="grid">${O.blocks.map((b, i) =>
      num(`off-${i}`, short(b), wi0.offsets?.[b] ?? 0, `min="0" max="30" step="5"`, "minutes later")).join("")}</div>`,
      "Spreading start times means fewer people walk at the same moment. Each block stands for one department (a guess for now, ASSUMPTION).");
    if (C.has("counters") || C.has("seats")) ctl += block("Canteen size", Object.keys(O.canteen.seats).map((p, i) => `
      <div class="grid two"><div class="nm">${p}</div>${num(`cnt-${i}`, "Food counters", wi0.counters?.[p] ?? O.canteen.counters[p], `min="1" max="20"`)}
      ${num(`seat-${i}`, "Seats", wi0.seats?.[p] ?? O.canteen.seats[p], `min="10" max="1500" step="10"`)}</div>`).join(""));
    if (C.has("closed_gates")) ctl += block("Close a gate", `<div class="chips">${O.gates.map((g) =>
      `<button class="pill ${wi0.closed_gates?.includes(g) ? "on" : ""}" data-gate="${esc(g)}">${short(g)}</button>`).join("")}</div>`,
      "No one can come in or go out through a closed gate.");
    if (C.has("exit_delta")) ctl += block("Add or close building exits", `<div class="grid">${O.buildings.map((b) =>
      `<div class="step" data-b="${esc(b)}"><span>${short(b)}</span><button data-d="-1">−</button><b>${wi0.exit_delta?.[b] ?? 0}</b><button data-d="1">+</button></div>`).join("")}</div>`,
      "+1 adds an exit, −1 closes one exit or staircase. Every building always keeps at least one exit.");
    if (C.has("extra_shuttles")) ctl += block("Buses", num("shuttles", "Extra buses", wi0.extra_shuttles ?? 0, `min="0" max="20"`,
      "added in the morning and to each evening trip home"));
    if (C.has("no_campus_parking") || C.has("footbridge")) ctl += block("Roads and crossing",
      tog("nopark", "Close the campus road to cars", wi0.no_campus_parking, "nobody can use Parking 1 — everyone parks outside and walks in") +
      tog("bridge", "Footbridge over Bellahalli Main Road", wi0.footbridge, "people cross on a bridge instead of walking across the road"));
    if (C.has("gate_check") || C.has("vph")) ctl += block("Gate and road", `<div class="grid">
      ${num("gcheck", "Security check per car", wi0.gate_check ?? O.traffic.gate_check, `min="0" max="30"`, "seconds")}
      ${num("vph", "Traffic passing by", wi0.vph ?? O.traffic.vph, `min="0" max="1500" step="50"`, "vehicles per hour, each way")}</div>`);

    open(`
      <h3>What-if</h3>
      <p class="lead">Starting point: <b>${esc(me.label)}</b>. Change something below and press <b>Run</b>.
        The same pretend people are used every time, so any difference comes only from your change. All numbers are assumed until calibrated.</p>
      <section class="grp"><h4>Ready-made examples</h4><div class="presets">${(spec.presets ?? []).map((p, i) => `
        <button class="preset ${p.run_id && p.base_id ? "ready" : ""}" data-i="${i}" title="${esc(p.note ?? "")}">
          <b>${esc(p.name)}</b><span>${SCN[p.scenario] ?? p.scenario} · ${p.run_id && p.base_id ? "ready to view" : "not run yet — click to run"}</span></button>`).join("")}
        </div></section>
      <section class="grp"><h4>Change right away (no new run)</h4><p class="note">Use the bar at the bottom of the screen for the time of day, the play speed (10×, 60× …)
        ${me.scenario === "normal_day" || ["facilities", "traffic"].includes(scenario) ? "and how many people are shown" : "and the view"}.
        ${["evacuation", "event", "class_change"].includes(scenario) ? "Here the number of people decides how crowded it gets, so set it below and run again." : ""}</p></section>
      <section class="grp"><h4>Starting setup</h4><div class="grid">${argHTML}</div></section>
      ${ctl}
      <div class="runbar">
        <div class="desc" id="wi-desc"></div>
        ${sc.preview ? "" : `<span class="eta">${sc.eta}</span>`}
        <div class="seg mode" id="wi-mode" style="${sc.preview ? "" : "display:none"}" title="Fast preview: about half the time, rough numbers. Full accuracy: slower, use these for decisions.">
          <button data-mode="full" class="on">Full accuracy <small>${sc.eta}</small></button>
          <button data-mode="preview">Fast preview <small>≈ ½ time</small></button></div>
        <button class="btn" id="wi-run">Run</button>
      </div>
      <div class="job" id="wi-job"></div>`);

    // presets: open the cached comparison, or compute preset + baseline now
    body.querySelectorAll(".preset").forEach((el) => (el.onclick = async () => {
      const p = spec.presets[+el.dataset.i];
      if (p.run_id && p.base_id) { location.search = `?scenario=${p.run_id}&compare=${p.base_id}`; return; }
      baseJob = (await post({ scenario: p.scenario, args: p.baseline_args ?? p.args, whatif: {}, label: `${p.name} (baseline)` })).j;
      const { j } = await post({ scenario: p.scenario, args: p.args, whatif: p.whatif ?? {}, label: p.name });
      poll(j.id);
    }));

    // interactions
    body.querySelectorAll(".tg").forEach((el) => (el.onclick = () => { el.classList.toggle("on"); describe(); }));
    body.querySelectorAll(".pill").forEach((el) => (el.onclick = () => { el.classList.toggle("on"); describe(); }));
    body.querySelectorAll(".step button").forEach((el) => (el.onclick = () => {
      const b = el.parentElement.querySelector("b");
      b.textContent = Math.max(-3, Math.min(3, +b.textContent + +el.dataset.d));
      el.parentElement.classList.toggle("on", +b.textContent !== 0);
      describe();
    }));
    body.querySelectorAll(".step").forEach((el) => el.classList.toggle("on", +$("b", el).textContent !== 0));
    body.querySelectorAll("input,select").forEach((el) => (el.oninput = describe));

    function collect() {
      const args = {}, wi = {};
      for (const k of sc.args) {
        const el = $(`#a-${k}`);
        if (el) args[k] = el.type === "number" ? +el.value : el.value;
      }
      if ($('.tg[data-id="rain"]')?.classList.contains("on")) wi.rain = true;
      const offs = {};
      O.blocks.forEach((b, i) => { const v = +($(`#off-${i}`)?.value ?? 0); if (v) offs[b] = v; });
      if (Object.keys(offs).length) wi.offsets = offs;
      const cnt = {}, seats = {};
      Object.keys(O.canteen.seats).forEach((p, i) => {
        const c = $(`#cnt-${i}`), s = $(`#seat-${i}`);
        if (c && +c.value !== O.canteen.counters[p]) cnt[p] = +c.value;
        if (s && +s.value !== O.canteen.seats[p]) seats[p] = +s.value;
      });
      if (Object.keys(cnt).length) wi.counters = cnt;
      if (Object.keys(seats).length) wi.seats = seats;
      const gates = [...body.querySelectorAll(".pill.on")].map((el) => el.dataset.gate);
      if (gates.length) wi.closed_gates = gates;
      const ex = {};
      body.querySelectorAll(".step").forEach((el) => { const v = +$("b", el).textContent; if (v) ex[el.dataset.b] = v; });
      if (Object.keys(ex).length) wi.exit_delta = ex;
      if (+($("#shuttles")?.value ?? 0)) wi.extra_shuttles = +$("#shuttles").value;
      if ($('.tg[data-id="nopark"]')?.classList.contains("on")) wi.no_campus_parking = true;
      if ($('.tg[data-id="bridge"]')?.classList.contains("on")) wi.footbridge = true;
      if ($("#gcheck") && +$("#gcheck").value !== O.traffic.gate_check) wi.gate_check = +$("#gcheck").value;
      if ($("#vph") && +$("#vph").value !== O.traffic.vph) wi.vph = +$("#vph").value;
      return { args, wi };
    }
    function describe() {
      const { args, wi } = collect();
      const parts = [];
      for (const [k, v] of Object.entries(args)) if (String(v) !== String(base[k] ?? "")) parts.push(argTxt(k, v));
      if (wi.rain) parts.push("rain");
      for (const [b, v] of Object.entries(wi.offsets ?? {})) parts.push(`${short(b)} +${v} min`);
      for (const [p, v] of Object.entries(wi.counters ?? {})) parts.push(`${p}: ${v} food counters`);
      for (const [p, v] of Object.entries(wi.seats ?? {})) parts.push(`${p} ${v} seats`);
      for (const g of wi.closed_gates ?? []) parts.push(`${short(g)} closed`);
      for (const [b, v] of Object.entries(wi.exit_delta ?? {})) parts.push(`${short(b)} ${v > 0 ? "+" : ""}${v} exit`);
      if (wi.extra_shuttles) parts.push(`+${wi.extra_shuttles} extra buses`);
      if (wi.no_campus_parking) parts.push("campus road closed to cars");
      if (wi.footbridge) parts.push("footbridge");
      if (wi.gate_check != null) parts.push(`security check ${wi.gate_check} s per car`);
      if (wi.vph != null) parts.push(`${wi.vph} passing vehicles/hour`);
      $("#wi-desc").innerHTML = parts.length ? parts.map((p) => `<span class="chip">${esc(p)}</span>`).join("")
        : `<span class="muted">Nothing changed yet — this would repeat the starting run.</span>`;
    }
    describe();

    let mode = "full";
    body.querySelectorAll("#wi-mode button").forEach((b) => (b.onclick = () => {
      body.querySelectorAll("#wi-mode button").forEach((x) => x.classList.toggle("on", x === b));
      mode = b.dataset.mode;
    }));
    const post = (req) => fetch("/api/runs", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(req) }).then(async (r) => ({ ok: r.ok, j: await r.json() }));

    let baseJob = null;                       // a preview is compared with the baseline in preview too
    $("#wi-run").onclick = async () => {
      const { args, wi } = collect();
      const baseId = me.whatif ? me.base : me.id;
      baseJob = null;
      if (mode === "preview") baseJob = (await post({ scenario, args, whatif: {}, mode, label: "baseline (preview)" })).j;
      const { ok, j } = await post({ scenario, args, whatif: wi, mode, base: baseId, live: ["evacuation", "event", "class_change"].includes(scenario) });
      if (!ok) { $("#wi-job").innerHTML = `<div class="err">${esc(j.error)}</div>`; return; }
      poll(j.id);
    };
    const live = jobs.find((j) => j.scenario === scenario && ["queued", "running"].includes(j.state));
    if (live) poll(live.id);

    async function poll(id) {
      $("#wi-run").disabled = true;
      const j = await fetch(`/api/runs/${id}`).then((r) => r.json());
      const log = j.log.slice(-4).map((l) => `<div>${esc(l)}</div>`).join("");
      if (["queued", "running"].includes(j.state)) {
        $("#wi-job").innerHTML = `<div class="prog"><span class="spin"></span>
            <div class="pbar"><div style="width:${j.pct}%"></div></div><b>${j.pct}%</b>
            ${j.stream ? `<a class="btn small" href="?live=${j.id}${baseJob ? `&basejob=${baseJob.id}` : ""}">Watch live</a>` : ""}
            <button class="btn ghost small" id="wi-cancel">Cancel</button></div>
          <div class="phase">${esc(j.phase)} · ${Math.round(j.seconds)} s${j.mode === "preview" ? " · preview – approximate" : ""}</div>
          <div class="log mono">${log}</div>`;
        $("#wi-cancel").onclick = () => fetch(`/api/runs/${id}/cancel`, { method: "POST" });
        return setTimeout(() => poll(id), 1000);
      }
      $("#wi-run").disabled = false;
      if (j.state === "cancelled") { $("#wi-job").innerHTML = `<div class="err">Cancelled.</div>`; return; }
      if (j.state === "error") {
        $("#wi-job").innerHTML = `<div class="err">Something went wrong: ${esc(j.error ?? "")}</div><div class="log mono">${log}</div>`;
        return;
      }
      // done or cached: compare with the baseline (the preview baseline for a preview run)
      let base = j.base;
      if (baseJob) base = (await fetch(`/api/runs/${baseJob.id}`).then((r) => r.json())).run_id ?? null;
      const cmp = base && base !== j.run_id ? `&compare=${base}` : "";
      $("#wi-job").innerHTML = `<div class="ok">${j.state === "cached" ? "Already run before — loaded instantly" :
          `Done in ${Math.round(j.seconds)} s`}: <b>${esc(j.run_id)}</b>${j.mode === "preview" ? ' <span class="chip warn">preview – approximate</span>' : ""}</div>
        <div class="log mono">${log}</div>
        <div class="actions"><a class="btn" href="?scenario=${j.run_id}${cmp}">See the result ${cmp ? "and compare" : ""}</a></div>`;
    }
  }

  // -------------------------------------------------------------- optimizer (Stage 9)
  const fmtU = (v, unit) => (v == null ? "–" : unit === "s" ? mmss(v) : unit === "p/m2" ? `${v.toFixed(2)} people/m²` : fmt(Math.round(v)));
  const fmtN = (v, unit) => (unit === "p/m2" && v != null ? v.toFixed(2) : fmtU(v, unit));     // number without the unit
  const cap = (s) => s[0].toUpperCase() + s.slice(1);
  const CAT = { free: "free", low: "low", medium: "medium", construction: "construction" };
  async function optimizeSheet() {
    open(`<h3>Find the best change</h3><p class="lead">Loading…</p>`);
    spec = spec ?? await fetch("/api/whatif/spec").then((r) => (r.ok ? r.json() : null)).catch(() => null);
    if (!spec) return open(`<h3>Find the best change</h3><p class="lead">This needs the local server running: <span class="mono">.venv/bin/python scripts/serve.py</span>.</p>`);
    const O = spec.optimizer, metrics = O.metrics[scenario];
    if (!metrics) return open(`<h3>Find the best change</h3><p class="lead">First open a fire drill, event, class change, canteen & library or
      buses & parking run — this tool improves one of those.</p>`);
    const args = scenario === "facilities" || !me.args ? (me.args ?? O.defaults[scenario]) : me.args;
    open(`
      <h3>Find the best change</h3>
      <p class="lead">The computer tries many possible changes to <b>${esc(me.label.split(" · what-if")[0])}</b>${
        ["evacuation", "event", "class_change"].includes(scenario) ? " using quick, rough runs" : ""}. It then checks the 3 best
        changes carefully, several times each, and suggests a change only if it helps by more than the small random
        differences between runs.</p>
      <div class="warnbox">Numbers are assumed until calibrated. <b>Recommendations are only as reliable as the assumed inputs.</b></div>
      <section class="grp"><h4>Goal</h4><div class="grid">
        <label class="fld" style="grid-column: span 2"><span>What should be reduced?</span><select id="op-metric">${metrics.map(([m, l]) => `<option value="${m}">${esc(cap(l))}</option>`).join("")}</select></label>
        <label class="fld"><span>How many changes to try</span><input id="op-budget" type="number" min="5" max="200" value="${O.budget}"/></label>
        <label class="fld"><span>Repeat runs for each of the best changes</span><input id="op-seeds" type="number" min="2" max="5" value="${O.seeds}"/></label>
      </div>
      <div class="chips" id="op-filter" style="margin-top:12px">${O.filters.map(([k, l], i) =>
        `<button class="pill keep ${i ? "" : "on"}" data-f="${k}">${l}</button>`).join("")}</div></section>
      <div class="runbar"><div class="desc"><span class="muted">Starting point: ${esc(Object.entries(args).map(([k, v]) => argTxt(k, v)).join(" · "))}</span></div>
        <button class="btn" id="op-run">Find the best change</button></div>
      <div class="job" id="op-job"></div><div id="op-res"></div>`, true);
    let filter = "all";
    if (params.get("metric") && metrics.some(([m]) => m === params.get("metric"))) $("#op-metric").value = params.get("metric");
    if (params.get("filter")) {
      filter = params.get("filter");
      body.querySelectorAll("#op-filter .pill").forEach((x) => x.classList.toggle("on", x.dataset.f === filter));
    }
    body.querySelectorAll("#op-filter .pill").forEach((b) => (b.onclick = () => {
      body.querySelectorAll("#op-filter .pill").forEach((x) => x.classList.toggle("on", x === b));
      filter = b.dataset.f;
    }));
    $("#op-run").onclick = async () => {
      const r = await fetch("/api/optimize", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ scenario, metric: $("#op-metric").value, budget: +$("#op-budget").value,
          seeds: +$("#op-seeds").value, filter, args }) });
      const j = await r.json();
      if (!r.ok) { $("#op-job").innerHTML = `<div class="err">${esc(j.error)}</div>`; return; }
      poll();
    };
    // show the last result for this scenario, and pick up a running optimization
    const last = await fetch("../output/optimizer/index.json").then((r) => (r.ok ? r.json() : [])).catch(() => []);
    const mine = last.filter((x) => x.scenario === scenario).at(-1);
    if (mine) show(mine.id);
    const st = await fetch("/api/optimize").then((r) => r.json());
    if (st.state === "running") poll();

    async function poll() {
      $("#op-run").disabled = true;
      const j = await fetch("/api/optimize").then((r) => r.json());
      if (j.state === "running") {
        $("#op-job").innerHTML = `<div class="prog"><span class="spin"></span><div class="pbar"><div style="width:${j.pct}%"></div></div>
          <b>${j.done}/${j.total}</b><button class="btn ghost small" id="op-cancel">Cancel</button></div>
          <div class="phase">${esc(j.phase)} · ${j.pct}% of this step</div>`;
        $("#op-cancel").onclick = () => fetch("/api/optimize/cancel", { method: "POST" });
        return setTimeout(poll, 1500);
      }
      $("#op-run").disabled = false;
      $("#op-job").innerHTML = j.state === "error" ? `<div class="err">${esc(j.error)}</div>` : j.state === "cancelled" ? `<div class="err">Cancelled.</div>` : "";
      if (j.state === "done") show(j.result_id);
    }

    async function show(id) {
      const R = await fetch(`../output/optimizer/${id}/result.json`, { cache: "no-store" }).then((r) => r.json());
      const u = R.unit, b = R.baseline, rec = R.recommendation;
      const rows = [...R.verified.map((r) => ({ ...r, full: true })), ...R.screened.map((r) => ({ ...r, full: false }))];
      const verdict = (r) => !r.full ? (r.mode === "preview" ? `<span class="tagm pv">preview – approximate</span>`
          : `<span class="tagm noise">tried once</span>`) :
        r.worse ? `<span class="tagm worse">makes it worse</span>` : r.within_noise ? `<span class="tagm noise">too small to trust</span>` : `<span class="tagm real">clear gain</span>`;
      const pct = (r) => r.pct == null ? "–" : `<span class="${r.pct < 0 ? "better" : r.pct > 0 ? "worse" : ""}">${r.pct > 0 ? "+" : ""}${r.pct.toFixed(1)}%</span>`;
      $("#op-res").innerHTML = `
        ${rec ? `<div class="recbox"><div class="k">Our suggestion · ${esc(rec.cost)}</div><b>${esc(rec.name)}</b>
            <div class="big">${fmtU(b.full_mean, u)} → ${fmtU(rec.value, u)} <small>${Math.abs(rec.pct).toFixed(0)}% better · ${fmtU(rec.min, u) === fmtU(rec.max, u) ? `${fmtU(rec.min, u)}` : `between ${fmtU(rec.min, u)} and ${fmtU(rec.max, u)}`} in all ${rec.n_seeds} repeat runs</small></div>
            <p>${esc(rec.sentence.startsWith(rec.name + ". ") ? rec.sentence.slice(rec.name.length + 2) : rec.sentence)}</p></div>`
          : `<div class="recbox none"><div class="k">No clear winner</div><p>${esc(R.no_recommendation)}</p></div>`}
        <div class="oneline" style="font-size:12px;color:var(--muted)">These results are for <b>${esc(Object.entries(R.args).map(([k, v]) => argTxt(k, v)).join(" · "))}</b>.
          Goal: reduce the <b>${esc(R.metric_label)}</b>. We tried ${R.runs_screening} changes${R.screen_mode === "preview" ? " using quick, rough runs" : ""}${
          R.sampled ? " (picked at random to stay within the limit)" : ""} and then ran the best ones ${R.runs_verification} more times in full.
          Today the result is ${fmtU(b.full_mean, u)} (${fmtU(b.full_min, u) === fmtU(b.full_max, u) ? `the same in all ${R.seeds} runs`
          : `between ${fmtU(b.full_min, u)} and ${fmtU(b.full_max, u)}; it varies by about ±${fmtU(b.noise_std, u)} from run to run by chance`}).
          This took ${Math.max(1, Math.round(R.seconds))} second${Math.round(R.seconds) > 1 ? "s" : ""}.</div>
        <div class="chips" id="op-view" style="margin:12px 0 4px"><span class="muted" style="font-size:11px">Show:</span>
          <button class="pill keep on" data-v="all">Any change</button><button class="pill keep" data-v="no_construction">No building work</button>
          <button class="pill keep" data-v="free">Free changes only</button></div>
        <table class="kpis opt"><thead><tr><th>#</th><th>What to change</th><th>Result</th><th>Compared with today</th><th>Cost</th><th>How sure</th></tr></thead>
          <tbody>${rows.map((r, i) => `<tr data-cat="${r.category}"><td>${i + 1}</td>
            <td>${esc(r.name)}${r.full && fmtN(r.min, u) !== fmtN(r.max, u) ? ` <small>(range ${fmtN(r.min, u)} to ${fmtN(r.max, u)})</small>` : ""}</td>
            <td>${fmtU(r.value, u)}</td><td>${pct(r)}</td><td><span class="cost ${CAT[r.category]}">${esc(r.cost)}</span></td><td>${verdict(r)}</td></tr>`).join("")}</tbody></table>
        <div class="actions">
          <a class="btn ghost" href="../output/optimizer/${id}/table.csv" download="${id}.csv">Export CSV</a>
          ${rec && rec.run_id && b.run_id ? `<a class="btn" href="?scenario=${rec.run_id}&compare=${b.run_id}">Compare today with the suggestion</a>` : ""}</div>`;
      body.querySelectorAll("#op-view .pill").forEach((btn) => (btn.onclick = () => {
        body.querySelectorAll("#op-view .pill").forEach((x) => x.classList.toggle("on", x === btn));
        const v = btn.dataset.v;
        body.querySelectorAll("table.opt tbody tr").forEach((tr) => {
          const c = tr.dataset.cat;
          tr.style.display = v === "all" || (v === "free" ? c === "free" : c !== "construction") ? "" : "none";
        });
      }));
    }
  }

  // -------------------------------------------------------------- Ask in your own words (Stage 10)
  const EXAMPLES = ["What if the main gate is blocked during lunch?", "Stagger SV Block by 10 minutes and make it rain",
    "Evacuate Main Block at 11:30 with 3000 people", "Find the best way to cut canteen queues without building anything"];
  let lastText = "";
  function askSheet() {
    open(`<h3>Ask in your own words</h3>
      <p class="lead">Describe a situation or a change. The app turns it into simulation settings and shows them to you
        first — nothing runs until you press <b>Run</b>.</p>
      <div class="askbox"><textarea id="ask-text" rows="2" maxlength="500" placeholder="e.g. evacuate Main Block at 11:30 with 3000 people">${esc(lastText)}</textarea>
        <button class="btn" id="ask-go">Understand</button></div>
      <div class="chips" id="ask-ex">${EXAMPLES.map((e) => `<button class="pill keep">${esc(e)}</button>`).join("")}</div>
      <div id="ask-out"></div>`);
    const ta = $("#ask-text");
    ta.focus();
    body.querySelectorAll("#ask-ex .pill").forEach((b) => (b.onclick = () => { ta.value = b.textContent; understand(); }));
    ta.onkeydown = (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); understand(); } };
    $("#ask-go").onclick = understand;
    if (params.get("ask") && !lastText) { ta.value = params.get("ask"); understand(); }     // ?ask=<text>

    async function understand() {
      lastText = ta.value.trim();
      if (!lastText) return;
      $("#ask-out").innerHTML = `<div class="phase"><span class="spin"></span> Reading your request…</div>`;
      const r = await fetch("/api/ask", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: lastText }) }).catch(() => null);
      if (!r) return ($("#ask-out").innerHTML = `<div class="err">This needs the local server: <span class="mono">.venv/bin/python scripts/serve.py</span></div>`);
      const P = await r.json();
      if (!r.ok) return ($("#ask-out").innerHTML = `<div class="err">${esc(P.error)}</div>`);
      const list = (title, xs, cls = "") => xs.length ? `<div class="asklist ${cls}"><b>${title}</b><ul>${xs.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>` : "";
      $("#ask-out").innerHTML = `<div class="askcard ${P.route}">
          <div class="k"><span class="tagm ${P.parser === "ai" ? "real" : "noise"}">${P.parser === "ai" ? "AI" : "keyword"}</span>
            ${P.parser_note ? `<span class="muted">${esc(P.parser_note)}</span>` : ""}</div>
          ${P.summary.length ? `<b class="ttl">${esc(P.summary[0])}</b>${P.summary.slice(1).map((l) => `<div>${esc(l)}</div>`).join("")}` : ""}
          ${list("I assumed", P.assumed)}
          ${list("Please note", P.notes, "warn")}
          ${P.questions.map((q) => `<div class="askq"><b>${esc(q.text)}</b>${q.options.length ? `<div class="chips">${q.options.map((o) =>
            `<button class="pill keep" data-o="${esc(o)}">${esc(o)}</button>`).join("")}</div>` : ""}</div>`).join("")}
          ${P.route === "ask" ? `<p class="muted">Change your text above and press Understand again.</p>` : `<div class="actions">
            <button class="btn ghost" id="ask-edit">Edit</button><button class="btn" id="ask-run">${P.route === "optimise" ? "Find the best change" : "Run"}</button></div>`}
        </div><div class="job" id="ask-job"></div>`;
      body.querySelectorAll(".askq .pill").forEach((b) => (b.onclick = () => { ta.value = `${ta.value.trim()} (${b.dataset.o})`; ta.focus(); }));
      if (P.route === "ask") return;
      const R = P.request;
      $("#ask-edit").onclick = () => {
        if (!P.view_run) return ($("#ask-job").innerHTML = `<div class="err">No ${esc(SCN[R.scenario])} run to edit yet — press Run instead.</div>`);
        location.search = P.route === "optimise"
          ? `?scenario=${P.view_run}&optimize&metric=${P.optimise.metric}&filter=${P.optimise.filter}`
          : `?scenario=${P.view_run}&whatif&prefill=${encodeURIComponent(JSON.stringify(R))}`;
      };
      $("#ask-run").onclick = () => (P.route === "optimise" ? runOptimise(P) : runWhatIf(P));
    }
  }

  const postRun = (req) => fetch("/api/runs", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(req) }).then(async (r) => ({ ok: r.ok, j: await r.json() }));

  async function runOptimise(P) {
    const O = (spec = spec ?? await fetch("/api/whatif/spec").then((r) => r.json())).optimizer;
    const r = await fetch("/api/optimize", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ scenario: P.scenario, metric: P.optimise.metric, budget: O.budget, seeds: O.seeds,
        filter: P.optimise.filter, args: P.args }) });
    const j = await r.json();
    if (!r.ok) return ($("#ask-job").innerHTML = `<div class="err">${esc(j.error)}</div>`);
    if (P.view_run) location.search = `?scenario=${P.view_run}&optimize`;
    else $("#ask-job").innerHTML = `<div class="ok">The search has started. Open a ${esc(SCN[P.scenario])} run and press <b>Best change</b> to follow it.</div>`;
  }

  async function runWhatIf(P) {
    $("#ask-run").disabled = true;
    const R = P.request;
    let baseId = P.base_ready, baseJob = null;
    if (!baseId && Object.keys(R.whatif).length) baseJob = (await postRun({ ...R, whatif: {}, label: `${SCN[R.scenario]} (starting point)` })).j;
    const { ok, j } = await postRun({ ...R, label: lastText.slice(0, 80), base: baseId, live: ["evacuation", "event", "class_change"].includes(R.scenario) });
    if (!ok) return ($("#ask-job").innerHTML = `<div class="err">${esc(j.error)}</div>`);
    const tick = async () => {
      const s = await fetch(`/api/runs/${j.id}`).then((r) => r.json());
      if (["queued", "running"].includes(s.state)) {
        $("#ask-job").innerHTML = `<div class="prog"><span class="spin"></span><div class="pbar"><div style="width:${s.pct}%"></div></div>
          <b>${s.pct}%</b>${s.stream ? `<a class="btn small" href="?live=${j.id}${baseId ? `&base=${baseId}` : baseJob ? `&basejob=${baseJob.id}` : ""}">Watch live</a>` : ""}
          <button class="btn ghost small" id="ask-cancel">Cancel</button></div>
          <div class="phase">${esc(s.phase || "waiting for its turn")} · ${Math.round(s.seconds)} s</div>`;
        $("#ask-cancel").onclick = () => fetch(`/api/runs/${j.id}/cancel`, { method: "POST" });
        return setTimeout(tick, 1000);
      }
      if (s.state === "cancelled" || s.state === "error") {
        $("#ask-run").disabled = false;
        return ($("#ask-job").innerHTML = `<div class="err">${s.state === "cancelled" ? "Cancelled." : `Something went wrong: ${esc(s.error ?? "")}`}</div>`);
      }
      if (baseJob) baseId = (await fetch(`/api/runs/${baseJob.id}`).then((r) => r.json())).run_id ?? null;
      const cmp = baseId && baseId !== s.run_id ? `&compare=${baseId}` : "";
      $("#ask-job").innerHTML = `<div class="ok">${s.state === "cached" ? "Already run before — loaded instantly" : `Done in ${Math.round(s.seconds)} s`}.</div>
        <div class="explain" id="ask-expl"><span class="spin"></span> Writing a short explanation…</div>
        <div class="actions"><a class="btn" href="?scenario=${s.run_id}${cmp}">See the result${cmp ? " and compare" : ""}</a></div>`;
      const E = await fetch("/api/explain", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ run_id: s.run_id, base_id: cmp ? baseId : null }) }).then((r) => r.json()).catch(() => null);
      $("#ask-expl").innerHTML = E?.text ? `<p>${esc(E.text)}</p><div class="by">${E.by === "ai" ? "Written by AI from the run's numbers only"
        : "Standard summary"}${E.note && E.by !== "ai" ? ` · ${esc(E.note)}` : ""}</div>` : "";
    };
    tick();
  }

  // -------------------------------------------------------------- buttons + URL
  const bar = document.createElement("div");
  bar.className = "glass actions-bar";
  bar.innerHTML = `<button id="btn-ask"><svg viewBox="0 0 24 24"><path d="M4 5h16v11H9l-5 4z"/><path d="M8 9h8M8 12h5"/></svg>Ask</button>
    <button id="btn-whatif"><svg viewBox="0 0 24 24"><path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0"/><circle cx="16" cy="6" r="2"/><circle cx="10" cy="12" r="2"/><circle cx="18" cy="18" r="2"/></svg>What-if</button>
    <button id="btn-compare"><svg viewBox="0 0 24 24"><path d="M5 20V10M12 20V4M19 20v-7"/></svg>Compare</button>
    <button id="btn-optimize"><svg viewBox="0 0 24 24"><path d="M12 3l2.6 5.6L20 9.3l-4 4 1 5.7-5-2.8-5 2.8 1-5.7-4-4 5.4-.7z"/></svg>Best change</button>`;
  document.body.append(bar);
  if (staticDemo) ["#btn-ask", "#btn-whatif", "#btn-optimize"].forEach((s) => $(s).remove());   // need the local app
  if (me.mode === "preview") {                 // never let a preview pass as a final result
    const tag = document.createElement("div");
    tag.className = "notice preview-tag";
    tag.innerHTML = `<span class="dot"></span>Fast Preview – approximate (coarser time step). Re-run in Full Accuracy for final numbers.`;
    document.body.append(tag);
  }
  if (!staticDemo) {
    $("#btn-whatif").onclick = whatIf;
    $("#btn-ask").onclick = askSheet;
    $("#btn-optimize").onclick = optimizeSheet;
  }
  const defaultBefore = () => me.base ?? sameScenario.find((r) => r.id !== runId && !r.whatif)?.id ?? sameScenario.find((r) => r.id !== runId)?.id;
  $("#btn-compare").onclick = () => compare(params.get("compare") ?? defaultBefore(), runId);
  if (params.has("compare")) compare(params.get("compare"), runId);
  else if (staticDemo) return;
  else if (params.has("whatif")) whatIf();
  else if (params.has("optimize")) optimizeSheet();
  else if (params.has("ask")) askSheet();
}
