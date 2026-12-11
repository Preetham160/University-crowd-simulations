// Stage 12 C: "Uncertainty" sheet. Shows the saved results of scripts/run_ensemble.py (ranges over many seeds)
// and scripts/run_sensitivity.py (which assumption matters most, as a tornado chart). Reads static files only:
//   ../output/ensembles/index.json + <id>/summary.json, ../output/sensitivity/index.json + <id>/summary.json
// so it also works in the static demo. Opens with ?uncertainty (or ?uncertainty=<ensemble id>).

const $ = (s, el = document) => el.querySelector(s);
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const mmss = (s) => (s < 10 ? `${s.toFixed(1)} s` : `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, "0")}`);
const NOTE = (n) => `Based on ${n} simulated runs with assumed inputs. These ranges show simulation randomness and
  assumed-input sensitivity, not real-world prediction.`;
// run scenario -> ensemble / sensitivity names
const NAMES = { evacuation: ["evacuation"], event: ["event"], class_change: ["class_change"], facilities: ["canteen", "library"] };

/** value -> text by unit (same style as the Compare sheet). */
function show(v, unit, html = true) {
  if (v == null) return "–";
  if (unit === "s") return mmss(v);
  if (unit === "p/m2") return html ? `${v.toFixed(2)} <small>p/m²</small>` : `${v.toFixed(2)} p/m²`;
  return (Math.round(v * 10) / 10).toLocaleString("en-IN");
}
const getJSON = (u) => fetch(u).then((r) => (r.ok ? r.json() : null)).catch(() => null);

export function setupUncertainty({ scenario, params }) {
  const bar = $(".actions-bar");
  if (!bar) return;
  const btn = document.createElement("button");
  btn.id = "btn-uncertainty";
  btn.innerHTML = `<svg viewBox="0 0 24 24"><path d="M3 12h4M17 12h4"/><rect x="7" y="8" width="10" height="8" rx="2"/><path d="M12 5v14"/></svg>Uncertainty`;
  bar.append(btn);

  const wrap = document.createElement("div");
  wrap.className = "sheet-wrap";
  wrap.innerHTML = `<div class="glass sheet wide"><button class="x" title="Close (Esc)">×</button><div class="body"></div></div>`;
  document.body.append(wrap);
  const body = $(".body", wrap);
  const close = () => wrap.classList.remove("open");
  $(".x", wrap).onclick = close;
  wrap.onclick = (e) => { if (e.target === wrap) close(); };
  addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });

  let ens = null, sens = null;            // index lists
  async function open(ensId) {
    wrap.classList.add("open");
    ens ??= (await getJSON("../output/ensembles/index.json")) ?? [];
    sens ??= (await getJSON("../output/sensitivity/index.json")) ?? [];
    if (!ens.length && !sens.length) {
      body.innerHTML = `<h3>Uncertainty</h3><p class="lead">No results yet. Make some with<br>
        <code>scripts/run_ensemble.py --scenario evacuation --n 20</code> (ranges) and
        <code>scripts/run_sensitivity.py --scenario evacuation</code> (which assumption matters).</p>`;
      return;
    }
    const mine = NAMES[scenario] ?? [];
    const pick = ensId && ens.find((e) => e.id === ensId)
      || [...ens].reverse().find((e) => mine.includes(e.name)) || ens.at(-1);
    const name = pick?.name ?? [...sens].reverse().find((s) => mine.includes(s.name))?.name ?? sens.at(-1).name;
    const sPick = [...sens].reverse().find((s) => s.name === name);
    const [E, S] = await Promise.all([pick && pick.name === name ? getJSON(`../output/ensembles/${pick.id}/summary.json`) : null,
      sPick ? getJSON(`../output/sensitivity/${sPick.id}/summary.json`) : null]);
    render(E, S, pick?.id ?? "");
  }

  function render(E, S, ensId) {
    const opt = (list) => list.map((e) => `<option value="${e.id}" ${e.id === ensId ? "selected" : ""}>${esc(e.label)} ·
      ${e.n} runs${e.mode === "preview" ? " · preview" : ""}</option>`).join("");
    const preview = (E?.mode ?? S?.mode) === "preview";
    body.innerHTML = `
      <h3>Uncertainty</h3>
      <p class="lead">${NOTE(E?.n ?? S?.n_ok ?? 0)} <b>Numbers are assumed until calibrated.</b></p>
      ${ens.length ? `<label class="unc-pick">Results<select id="unc-sel">${opt(ens)}</select></label>` : ""}
      ${preview ? `<div class="warnbox"><b>Fast Preview – approximate</b>: quick, rough runs. Use <code>--full</code> for final numbers.</div>` : ""}
      ${E ? ensembleHTML(E) : `<p class="muted">No range results for this situation yet.</p>`}
      ${S ? tornadoHTML(S) : `<p class="muted">No “which assumption matters” results for this situation yet
        (<code>scripts/run_sensitivity.py --scenario ${esc(E?.name ?? "evacuation")}</code>).</p>`}`;
    $("#unc-sel") && ($("#unc-sel").onchange = (e) => open(e.target.value));
    if (S) {
      body.querySelectorAll(".unc-tabs button").forEach((b) => (b.onclick = () => {
        body.querySelectorAll(".unc-tabs button").forEach((x) => x.classList.toggle("on", x === b));
        $("#unc-tornado").innerHTML = tornado(S.metrics[+b.dataset.i]);
      }));
    }
  }

  // ------------------------------------------------------------ ranges
  function ensembleHTML(E) {
    const r = E.risk;
    const chance = (x, lvl) => `<div class="v ${x.over ? "worse" : ""}"><div class="k">Chance of going over the ${lvl} level
      (${x.threshold} p/m²) · ${esc(r.label.toLowerCase())}</div><span>${Math.round(100 * x.p)}%</span>
      <b>${x.over} of ${x.n} runs · 95% sure it is ${Math.round(100 * x.lo)}–${Math.round(100 * x.hi)}%</b>
      ${x.warning ? `<div class="unc-warn">${esc(x.warning)}</div>` : ""}</div>`;
    return `
      <div class="unc-meta"><span class="chip">${E.n} runs · seeds ${E.seeds[0]}–${E.seeds.at(-1)}</span>
        ${E.failed ? `<span class="chip warn">${E.failed} runs failed (left out)</span>` : ""}
        <span class="chip">What changes between runs: ${esc(E.what_varies)}</span></div>
      ${r ? `<div class="verdict">${chance(r.danger, "danger")}${chance(r.warn, "warning")}</div>` : ""}
      <div class="unc-legend"><span><i class="b90"></i>90% of runs (5th–95th)</span><span><i class="bci"></i>average: 95% sure range</span>
        <span><i class="bmed"></i>middle run</span><span><i class="bconv"></i>average as runs are added</span></div>
      <div class="unc-rows">${E.metrics.filter((m) => m.n).map(metricRow).join("")}</div>`;
  }

  function metricRow(m) {
    const lo = Math.min(m.min, m.p5), hi = Math.max(m.max, m.p95), pad = (hi - lo) * 0.08 || Math.abs(hi) * 0.05 || 1;
    const X = (v) => (100 * (v - (lo - pad))) / (hi - lo + 2 * pad);
    const c = m.convergence;
    return `<div class="unc-row">
      <div class="unc-lab"><b>${esc(m.label)}</b><span class="big">${show(m.median, m.unit)}</span>
        <small>90% of runs ${show(m.p5, m.unit)} – ${show(m.p95, m.unit)} · average ${show(m.mean, m.unit)}
        (95% sure ${show(m.ci_lo, m.unit)} – ${show(m.ci_hi, m.unit)}) · n = ${m.n}</small></div>
      <div class="unc-band" title="all runs: ${show(m.min, m.unit, false)} – ${show(m.max, m.unit, false)}">
        <div class="b90" style="left:${X(m.p5)}%;width:${Math.max(0.6, X(m.p95) - X(m.p5))}%"></div>
        <div class="bci" style="left:${X(m.ci_lo)}%;width:${Math.max(0.6, X(m.ci_hi) - X(m.ci_lo))}%"></div>
        <div class="bmed" style="left:${X(m.median)}%"></div>
        <span class="lo">${show(lo, m.unit, false)}</span><span class="hi">${show(hi, m.unit, false)}</span></div>
      <div class="unc-conv">${spark(c)}<span class="chip ${c.settled ? "" : "warn"}" title="${esc(c.note)}">${c.settled ? "settled" : "not settled"}</span></div>
    </div>`;
  }

  /** Running mean (line) and its 95% range (band) as runs are added: has the average settled? */
  function spark(c) {
    if (!c.n?.length || c.n.length < 2) return "";
    const w = 150, h = 40, all = [...c.lo, ...c.hi];
    const v0 = Math.min(...all), v1 = Math.max(...all), span = v1 - v0 || 1;
    const X = (i) => (i / (c.n.length - 1)) * w, Y = (v) => h - 3 - ((v - v0) / span) * (h - 6);
    const band = c.hi.map((v, i) => `${X(i)},${Y(v)}`).concat(c.lo.map((v, i) => `${X(i)},${Y(v)}`).reverse()).join(" ");
    const line = c.mean.map((v, i) => `${X(i)},${Y(v)}`).join(" ");
    return `<svg class="spark" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none"><polygon points="${band}"/><polyline points="${line}"/></svg>
      <small>${c.n[0]} → ${c.n.at(-1)} runs</small>`;
  }

  // ------------------------------------------------------------ tornado
  function tornadoHTML(S) {
    return `<h4 class="unc-h">Which assumption matters most</h4>
      <p class="lead">Each assumption was moved from a low to a high value while the others stayed the same
        (${S.seeds.length} runs per point, ${S.n_ok} runs in all, same seeds everywhere). Longer bar = bigger effect.
        Faded bars are <b>too small to tell apart from randomness</b>.${S.not_used.length ? ` Not used here: ${esc(S.not_used.join(", "))}.` : ""}</p>
      <div class="unc-tabs">${S.metrics.map((m, i) => `<button data-i="${i}" class="${i ? "" : "on"}">${esc(m.label)}</button>`).join("")}</div>
      <div id="unc-tornado">${tornado(S.metrics[0])}</div>`;
  }

  function tornado(m) {
    const base = m.base.mean, rows = m.inputs;
    const ext = Math.max(1e-9, ...rows.flatMap((r) => [Math.abs((r.low.mean ?? base) - base), Math.abs((r.high.mean ?? base) - base)]));
    const X = (v) => 50 + (45 * (v - base)) / ext;              // % across; base value in the middle
    const bar = (v, cls, txt) => {
      if (v == null) return "";
      const a = Math.min(X(v), 50), b = Math.max(X(v), 50);
      return `<div class="tb ${cls}" style="left:${a}%;width:${Math.max(0.4, b - a)}%" title="${txt}"></div>`;
    };
    return `<div class="tornado">
      <div class="t-axis"><span>${show(base - ext, m.unit)}</span><span>now ${show(base, m.unit)}</span><span>${show(base + ext, m.unit)}</span></div>
      ${rows.map((r) => `<div class="t-row ${r.clear ? "" : "faint"}">
        <div class="t-lab">${r.rank ? `<b>#${r.rank}</b>` : "<b>–</b>"} ${esc(r.label)}
          <small>${r.low_value} → ${r.high_value}</small></div>
        <div class="t-track"><div class="t-mid"></div>
          ${bar(r.low.mean, "low", `low ${r.low_value}: ${show(r.low.mean, m.unit, false)}`)}
          ${bar(r.high.mean, "high", `high ${r.high_value}: ${show(r.high.mean, m.unit, false)}`)}</div>
        <div class="t-eff">${r.effect == null ? "–" : `${r.effect >= 0 ? "+" : "−"}${show(Math.abs(r.effect), m.unit)}`}
          ${r.effect_pct != null ? `<small>${r.effect_pct >= 0 ? "+" : "−"}${Math.abs(r.effect_pct).toFixed(0)}%</small>` : ""}
          ${r.clear ? "" : `<small class="t-n">too small to tell apart</small>`}</div></div>`).join("")}
      <div class="unc-legend"><span><i class="tl"></i>low value</span><span><i class="th"></i>high value</span></div>
      <div class="oneline">${esc(m.sentence)}</div></div>`;
  }

  btn.onclick = () => open(params.get("uncertainty") || null);
  if (params.has("uncertainty")) open(params.get("uncertainty") || null);
}
