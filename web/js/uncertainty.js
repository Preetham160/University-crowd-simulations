// Stage 12: "Uncertainty" sheet, written for everyone (Stage 12 addendum). Shows saved results of
// scripts/run_ensemble.py (many runs) and scripts/run_sensitivity.py (which assumption matters), read as static files:
//   ../output/ensembles/index.json + <id>/summary.json, ../output/sensitivity/index.json + <id>/summary.json
// Simple: everyday-words summary, risk verdict, best case / typical / worst case bars, what it means, what to do,
// and the "which assumption matters" chart. Detailed adds the statistics. Opens with ?uncertainty[=<ensemble id>].
import * as P from "./plain.js";

const $ = (s, el = document) => el.querySelector(s);
const { esc, fmtValue: show } = P;

export function setupUncertainty({ scenario, params }) {
  const bar = $(".actions-bar");
  if (!bar) return;
  const btn = document.createElement("button");
  btn.id = "btn-uncertainty";
  btn.innerHTML = `<svg viewBox="0 0 24 24"><path d="M3 12h4M17 12h4"/><rect x="7" y="8" width="10" height="8" rx="2"/><path d="M12 5v14"/></svg>Uncertainty`;
  bar.append(btn);

  const wrap = document.createElement("div");
  wrap.className = "sheet-wrap";
  wrap.innerHTML = `<div class="glass sheet wide unc-sheet" role="dialog" aria-label="Uncertainty"><button class="x" title="Close (Esc)" aria-label="Close">×</button><div class="body"></div></div>`;
  document.body.append(wrap);
  const body = $(".body", wrap);
  const close = () => wrap.classList.remove("open");
  $(".x", wrap).onclick = close;
  wrap.onclick = (e) => { if (e.target === wrap) close(); };
  addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });

  let current = null;
  async function open(ensId) {
    wrap.classList.add("open");
    const { ens, sens } = await P.indexes();
    ensList = ens;
    if (!ens.length && !sens.length) {
      body.innerHTML = `<h3>Uncertainty</h3><p class="lead">No results yet. Make some with
        <code>scripts/run_ensemble.py --scenario evacuation --n 20</code> and
        <code>scripts/run_sensitivity.py --scenario evacuation</code>.</p>`;
      return;
    }
    const mine = P.namesFor(scenario);
    const pick = (ensId && ens.find((e) => e.id === ensId)) || [...ens].reverse().find((e) => mine.includes(e.name)) || ens.at(-1);
    const name = pick?.name ?? sens.at(-1).name;
    const [E, S] = await Promise.all([pick ? P.getJSON(`../output/ensembles/${pick.id}/summary.json`) : null, P.sensitivityFor(name)]);
    current = { E, S, ensId: pick?.id ?? "" };
    render();
  }

  function render() {
    const { E, S, ensId } = current;
    P.applyDetailed();
    const preview = (E?.mode ?? S?.mode) === "preview";
    const report = `report.html?${E ? `ens=${E.id}` : ""}${S ? `&sens=${S.id}` : ""}`;
    body.innerHTML = `
      <h3>Uncertainty <span class="h-sub">· how sure can we be?</span></h3>
      <div id="unc-switch"></div>
      ${P.howToReadHTML()}
      <label class="unc-pick">Situation<select id="unc-sel" aria-label="Which result">${opts(ensId)}</select></label>
      ${preview ? `<div class="warnbox"><b>Fast Preview – approximate</b>: quick, rough runs. Fine for comparing options, not for final numbers.</div>` : ""}
      ${E ? P.plainCardHTML({ plain: E.plain, sens: S?.plain, reportHref: report })
        : `<p class="muted">No “many runs” results for this situation yet.</p>`}
      ${S ? tornadoHTML(S) : ""}
      ${E ? `<div class="details-only">${detailsHTML(E)}</div>` : ""}`;
    $("#unc-switch").append(P.detailSwitch(render));
    P.bindHowTo(body);
    $("#unc-sel").onchange = (e) => open(e.target.value);
    if (S) bindTornado(S);
  }

  let ensList = [];
  const opts = (sel) => ensList.map((e) => `<option value="${e.id}" ${e.id === sel ? "selected" : ""}>${esc(e.label)} ·
      ${e.n} runs${e.mode === "preview" ? " · preview" : ""}</option>`).join("");

  // ------------------------------------------------------------ Detailed: statistics
  // @detailed-start (scripts/check_readability.py skips this part: only shown in Detailed mode)
  function detailsHTML(E) {
    const r = E.risk;
    const chance = (x, lvl) => `<div class="v ${x.over ? "worse" : ""}"><div class="k">Runs over the ${lvl} level
      (${x.threshold} people per m²) · ${esc(r.label.toLowerCase())}</div><span>${x.over} of ${x.n}</span>
      <b>${Math.round(100 * x.p)}% · likely range ${Math.round(100 * x.lo)}–${Math.round(100 * x.hi)}% (Wilson interval)</b>
      ${x.warning ? `<div class="unc-warn">${esc(x.warning)}</div>` : ""}</div>`;
    return `<h4 class="unc-h">Detailed statistics</h4>
      <p class="lead">${P.termify(E.note)} What changes between runs: ${esc(E.what_varies)}.</p>
      ${r ? `<div class="verdict">${chance(r.danger, "danger")}${chance(r.warn, "warning")}</div>` : ""}
      <div class="unc-legend"><span><i class="b90"></i>best case to worst case (5th–95th percentile)</span>
        <span><i class="bci"></i>likely range of the average (95% confidence interval)</span><span><i class="bmed"></i>typical (median)</span>
        <span><i class="bconv"></i>average as runs are added</span></div>
      <div class="unc-rows">${E.metrics.filter((m) => m.n).map(metricRow).join("")}</div>
      <table class="kpis unc-table"><thead><tr><th>Result</th><th>n</th><th>Average</th><th>Typical</th><th>Standard deviation</th>
        <th>Best case</th><th>Worst case</th><th>Likely range of the average</th></tr></thead>
        <tbody>${E.metrics.filter((m) => m.n).map((m) => `<tr><td>${esc(m.label)}</td><td>${m.n}</td><td>${show(m.mean, m.unit)}</td>
          <td>${show(m.median, m.unit)}</td><td>${show(m.sd, m.unit)}</td><td>${show(m.p5, m.unit)}</td><td>${show(m.p95, m.unit)}</td>
          <td>${show(m.ci_lo, m.unit)} – ${show(m.ci_hi, m.unit)}</td></tr>`).join("")}</tbody></table>
      <p class="lead">Every run's seed and settings: <code>output/ensembles/${esc(E.id)}/runs.csv</code></p>`;
  }

  function metricRow(m) {
    const lo = Math.min(m.min, m.p5), hi = Math.max(m.max, m.p95), pad = (hi - lo) * 0.08 || Math.abs(hi) * 0.05 || 1;
    const X = (v) => (100 * (v - (lo - pad))) / (hi - lo + 2 * pad);
    const c = m.convergence;
    return `<div class="unc-row">
      <div class="unc-lab"><b>${esc(m.label)}</b><span class="big">${show(m.median, m.unit)}</span>
        <small>best to worst case ${show(m.p5, m.unit)} – ${show(m.p95, m.unit)} · average ${show(m.mean, m.unit)}
        (likely ${show(m.ci_lo, m.unit)} – ${show(m.ci_hi, m.unit)}) · n = ${m.n}</small></div>
      <div class="unc-band" role="img" aria-label="${esc(m.label)} from ${show(m.p5, m.unit)} to ${show(m.p95, m.unit)}">
        <div class="b90" style="left:${X(m.p5)}%;width:${Math.max(0.6, X(m.p95) - X(m.p5))}%"></div>
        <div class="bci" style="left:${X(m.ci_lo)}%;width:${Math.max(0.6, X(m.ci_hi) - X(m.ci_lo))}%"></div>
        <div class="bmed" style="left:${X(m.median)}%"></div>
        <span class="lo">${show(lo, m.unit)}</span><span class="hi">${show(hi, m.unit)}</span></div>
      <div class="unc-conv">${spark(c)}<span class="chip ${c.settled ? "" : "warn"} term" tabindex="0" data-tip="${esc(c.note)}">${c.settled ? "✓ settled" : "! not settled"}</span></div>
    </div>`;
  }

  /** Running average (line) and its likely range (band) as runs are added: has the average settled? */
  function spark(c) {
    if (!c.n?.length || c.n.length < 2) return "";
    const w = 150, h = 40, all = [...c.lo, ...c.hi];
    const v0 = Math.min(...all), v1 = Math.max(...all), span = v1 - v0 || 1;
    const X = (i) => (i / (c.n.length - 1)) * w, Y = (v) => h - 3 - ((v - v0) / span) * (h - 6);
    const band = c.hi.map((v, i) => `${X(i)},${Y(v)}`).concat(c.lo.map((v, i) => `${X(i)},${Y(v)}`).reverse()).join(" ");
    const line = c.mean.map((v, i) => `${X(i)},${Y(v)}`).join(" ");
    return `<svg class="spark" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" role="img" aria-label="Average as runs are added">
      <polygon points="${band}"/><polyline points="${line}"/></svg><small>${c.n[0]} → ${c.n.at(-1)} runs</small>`;
  }

  // @detailed-end

  // ------------------------------------------------------------ which assumption matters (tornado)
  function tornadoHTML(S) {
    return `<h4 class="unc-h">Which assumption matters most?</h4>
      <p class="lead">We changed one guessed number at a time, from low to high, and kept the rest the same.
        <b>Longer bar = this assumption changes the result more.</b> Faded bars: the change was too small to tell apart from chance.
        <span class="details-only">(${S.seeds.length} runs per setting, ${S.n_ok} runs in all, the same random choices at every setting.)</span>
        ${S.not_used.length ? `Not used here: ${esc(S.not_used.join(", "))}.` : ""}</p>
      <div class="unc-tabs" role="tablist">${S.metrics.map((m, i) => `<button role="tab" data-i="${i}" class="${i ? "" : "on"}">${esc(m.label)}</button>`).join("")}</div>
      <div id="unc-tornado">${tornado(S, S.metrics[0])}</div>`;
  }
  function bindTornado(S) {
    body.querySelectorAll(".unc-tabs button").forEach((b) => (b.onclick = () => {
      body.querySelectorAll(".unc-tabs button").forEach((x) => x.classList.toggle("on", x === b));
      $("#unc-tornado").innerHTML = tornado(S, S.metrics[+b.dataset.i]);
    }));
  }
  function tornado(S, m) {
    const label = (r) => S.plain?.labels?.[r.input] ?? r.label;
    const base = m.base.mean, rows = m.inputs;
    const ext = Math.max(1e-9, ...rows.flatMap((r) => [Math.abs((r.low.mean ?? base) - base), Math.abs((r.high.mean ?? base) - base)]));
    const X = (v) => 50 + (45 * (v - base)) / ext;              // % across; today's value in the middle
    const bar = (v, cls, txt) => {
      if (v == null) return "";
      const a = Math.min(X(v), 50), b = Math.max(X(v), 50);
      return `<div class="tb ${cls}" style="left:${a}%;width:${Math.max(0.4, b - a)}%" title="${esc(txt)}"></div>`;
    };
    const val = (v) => (typeof v === "number" ? v : esc(v));
    return `<div class="tornado">
      <div class="t-axis"><span>${show(base - ext, m.unit)}</span><span>now ${show(base, m.unit)}</span><span>${show(base + ext, m.unit)}</span></div>
      ${rows.map((r) => `<div class="t-row ${r.clear ? "" : "faint"}">
        <div class="t-lab">${r.rank ? `<b>#${r.rank}</b>` : "<b>–</b>"} ${esc(label(r))}
          <small>low ${val(r.low_value)} → high ${val(r.high_value)}</small></div>
        <div class="t-track"><div class="t-mid"></div>
          ${bar(r.low.mean, "low", `low: ${show(r.low.mean, m.unit)}`)}${bar(r.high.mean, "high", `high: ${show(r.high.mean, m.unit)}`)}</div>
        <div class="t-eff">${r.effect == null ? "–" : `${r.effect >= 0 ? "+" : "−"}${show(Math.abs(r.effect), m.unit)}`}
          ${r.effect_pct != null ? `<small>${r.effect_pct >= 0 ? "+" : "−"}${Math.abs(r.effect_pct).toFixed(0)}%</small>` : ""}
          ${r.clear ? "" : `<small class="t-n">too small to tell apart</small>`}</div></div>`).join("")}
      <div class="unc-legend"><span><i class="tl"></i>low value</span><span><i class="th"></i>high value</span></div></div>`;
  }

  btn.onclick = () => open(params.get("uncertainty") || null);
  if (params.has("uncertainty")) open(params.get("uncertainty") || null);
}
