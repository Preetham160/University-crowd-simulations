// Stage 12 addendum: results in everyday words (Simple mode). Everything here SHOWS text written by
// campustwin/plain.py from the runs' own numbers; this file only adds layout, tooltips and the Simple / Detailed switch.
// Simple = summary, risk verdict (word + icon, never colour alone), range bars, "What does this mean?",
// "What can I do about it?". Detailed adds the statistics (body.detailed shows .details-only blocks).

const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

/** Seconds -> "9 min 45 s" (same rules as campustwin/plain.py fmt_time). */
export function fmtTime(s) {
  s = Math.round(s);
  if (s < 60) return `${s} s`;
  if (s < 3600) return s % 60 ? `${Math.floor(s / 60)} min ${s % 60} s` : `${s / 60} min`;
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
  return m ? `${h} h ${m} min` : `${h} h`;
}
export function fmtValue(v, unit) {
  if (v == null) return "unknown";
  if (unit === "s") return fmtTime(v);
  if (unit === "p/m2") return `${v.toFixed(1)} people per m²`;
  if (unit === "%") return `${Math.round(v)}%`;
  return Math.round(v).toLocaleString("en-IN");
}

// ------------------------------------------------------------ glossary tooltips
let GLOSSARY = {};
export async function loadGlossary() {
  GLOSSARY = await fetch("glossary.json").then((r) => (r.ok ? r.json() : {})).catch(() => ({}));
  return GLOSSARY;
}
/** Escape a plain sentence and mark the first use of each glossary term with a tooltip (hover or tap).
 *  One pass over the text with all terms at once (longest first), so inserted tooltips are never re-scanned. */
export function termify(text) {
  const terms = Object.keys(GLOSSARY).filter((t) => t.length >= 4).sort((a, b) => b.length - a.length);
  if (!terms.length) return esc(text);
  const re = new RegExp(`(?<![\\w])(${terms.map((t) => esc(t).replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})(?![\\w])`, "gi");
  const seen = new Set();
  return esc(text).replace(re, (m) => {
    const key = terms.find((t) => esc(t).toLowerCase() === m.toLowerCase());
    if (!key || seen.has(key)) return m;
    seen.add(key);
    return `<span class="term" tabindex="0" data-tip="${esc(GLOSSARY[key])}">${m}</span>`;
  });
}

// ------------------------------------------------------------ Simple / Detailed
export const isDetailed = () => localStorage.getItem("ct-detailed") === "1";
export function applyDetailed() { document.body.classList.toggle("detailed", isDetailed()); }
/** Segmented switch; calls onChange after flipping. */
export function detailSwitch(onChange) {
  const el = document.createElement("div");
  el.className = "seg detail-seg";
  el.setAttribute("role", "group");
  el.setAttribute("aria-label", "How much to show");
  const draw = () => {
    el.innerHTML = `<button class="${isDetailed() ? "" : "on"}" data-d="0" aria-pressed="${!isDetailed()}">Simple</button>
      <button class="${isDetailed() ? "on" : ""}" data-d="1" aria-pressed="${isDetailed()}">Detailed</button>`;
    el.querySelectorAll("button").forEach((b) => (b.onclick = () => {
      localStorage.setItem("ct-detailed", b.dataset.d);
      applyDetailed(); draw(); onChange?.();
    }));
  };
  draw();
  return el;
}

// ------------------------------------------------------------ building blocks
export function verdictHTML(v) {
  if (!v) return "";
  return `<div class="verdict-badge lvl-${v.level}" role="status">
    <span class="icon" aria-hidden="true">${v.icon}</span><span class="word">${esc(v.word)}</span>
    <span class="why">${termify(v.why)}</span>
    <span class="src term" tabindex="0" data-tip="${esc(v.source)}">Where does this limit come from?</span></div>`;
}

/** "best case — typical — worst case" bar per key result (from an ensemble). */
export function rangeBarsHTML(ranges) {
  if (!ranges?.length) return "";
  return `<div class="ranges">${ranges.map((r) => {
    const lo = r.best, hi = r.worst, pad = (hi - lo) * 0.15 || Math.abs(hi) * 0.1 || 1;
    const X = (v) => (100 * (v - (lo - pad))) / (hi - lo + 2 * pad);
    return `<div class="range">
      <div class="r-label">${esc(r.label)}</div>
      <div class="r-bar" role="img" aria-label="${esc(r.text)}">
        <div class="r-span" style="left:${X(lo)}%;width:${Math.max(1, X(hi) - X(lo))}%"></div>
        <div class="r-dot" style="left:${X(r.typical)}%"></div></div>
      <div class="r-ticks"><span>${termify("best case")}<b>${fmtValue(r.best, r.unit)}</b></span>
        <span class="mid">${termify("typical")}<b>${fmtValue(r.typical, r.unit)}</b></span>
        <span class="end">${termify("worst case")}<b>${fmtValue(r.worst, r.unit)}</b></span></div></div>`;
  }).join("")}</div>`;
}

/** Crowding levels (from assumptions, with their sources as tooltips). */
export function levelsHTML(levels) {
  if (!levels?.length) return "";
  return `<div class="levels"><div class="box-h">How crowded is crowded? (${termify("people per m²")})</div>
    ${levels.map((lv, i) => `<div class="lv lv${i}" tabindex="0" data-tip="${esc(lv.source)}">
      <span class="sw" aria-hidden="true"></span><b>${esc(lv.name)}</b>
      <span class="from">${i ? `${lv.from} or more` : `below ${levels[1]?.from ?? ""}`}</span>
      <span class="mean">${esc(lv.meaning)}</span></div>`).join("")}</div>`;
}

export function actionsHTML(sens) {
  if (!sens) return `<p>We have not yet tested which changes help most here.</p>`;
  if (!sens.actions?.length) return `<p>${esc(sens.no_actions ?? "")}</p>`;
  return `<ol class="acts">${sens.actions.map((x) => `<li><b>${esc(x.text)}</b>
    <span class="cost cost-${x.category}">${x.category === "construction" ? "🏗 " : x.category === "free" ? "✓ " : "₹ "}${esc(x.cost)}</span>
    <small>${termify(x.why)}</small></li>`).join("")}</ol>`;
}

/** The whole Simple card. plain = run or ensemble plain dict; sens = sensitivity plain dict (or null). */
export function plainCardHTML({ plain, sens = null, ranges = null, rangesN = null, title = "", reportHref = null }) {
  if (!plain) return "";
  const summary = [...plain.summary, ...(sens?.matters?.slice(0, 1) ?? [])];
  return `<div class="plain">
    ${title ? `<div class="plain-title">${esc(title)}</div>` : ""}
    ${verdictHTML(plain.verdict)}
    <p class="plain-sum">${summary.map(termify).join(" ")}</p>
    ${rangesN && ranges?.length ? `<div class="box-h">Range over ${rangesN} ${termify("simulated runs")} with the same settings</div>` : ""}
    ${rangeBarsHTML(ranges?.length ? ranges : plain.ranges)}
    <div class="box"><div class="box-h">What does this mean?</div>${(plain.meaning ?? []).map((m) => `<p>${termify(m)}</p>`).join("")}</div>
    <div class="box"><div class="box-h">What can I do about it?</div>${actionsHTML(sens)}</div>
    ${levelsHTML(plain.levels)}
    <div class="limits">${termify(plain.limits)} <b>Numbers are assumed until calibrated.</b></div>
    <div class="plain-links">${reportHref ? `<a class="btn" href="${reportHref}" target="_blank" rel="noopener">Export report</a>` : ""}
      <a class="btn ghost" href="glossary.html" target="_blank" rel="noopener">Glossary</a></div>
  </div>`;
}

/** "How to read this" (max 5 lines), shown until dismissed. */
export function howToReadHTML() {
  if (localStorage.getItem("ct-howto-hidden") === "1") return "";
  return `<div class="howto" role="note"><button class="x" aria-label="Dismiss">×</button><b>How to read this</b>
    <ol><li>Start with the coloured badge: it says Low risk, Watch or High risk in words.</li>
    <li>The short text explains the result in everyday words.</li>
    <li>Each bar shows the best case, the typical result and the worst case.</li>
    <li>Underlined words explain themselves: hover or tap them.</li>
    <li>Switch to “Detailed” for the full statistics.</li></ol></div>`;
}
export function bindHowTo(root) {
  const h = root.querySelector(".howto .x");
  if (h) h.onclick = () => { localStorage.setItem("ct-howto-hidden", "1"); h.parentElement.remove(); };
}

// ------------------------------------------------------------ finding the matching ensemble / sensitivity result
const NAMES = { evacuation: ["evacuation"], event: ["event"], class_change: ["class_change"], facilities: ["canteen", "library"] };
const getJSON = (u) => fetch(u).then((r) => (r.ok ? r.json() : null)).catch(() => null);
let IDX = null;
export async function indexes() {
  IDX ??= { ens: (await getJSON("../output/ensembles/index.json")) ?? [], sens: (await getJSON("../output/sensitivity/index.json")) ?? [] };
  return IDX;
}
export const namesFor = (scenario) => NAMES[scenario] ?? [];
/** Newest sensitivity summary for a name (or null). */
export async function sensitivityFor(name) {
  const { sens } = await indexes();
  const hit = [...sens].reverse().find((s) => s.name === name);
  return hit ? getJSON(`../output/sensitivity/${hit.id}/summary.json`) : null;
}
/** Newest ensemble summary of the same name AND the same run settings (or null). */
export async function ensembleFor(name, args) {
  const { ens } = await indexes();
  for (const e of [...ens].reverse().filter((x) => x.name === name)) {
    const s = await getJSON(`../output/ensembles/${e.id}/summary.json`);
    if (s && JSON.stringify(Object.entries(s.args).sort()) === JSON.stringify(Object.entries(args ?? {}).sort()) && !Object.keys(s.whatif ?? {}).length) return s;
  }
  return null;
}
export { getJSON, esc };

// ------------------------------------------------------------ tooltips: one floating box for every [data-tip]
// (hover, keyboard focus or tap), so tips are never cut off by scrolling panels.
export function installTips() {
  if (document.getElementById("tip")) return;
  const tip = document.createElement("div");
  tip.id = "tip";
  tip.setAttribute("role", "tooltip");
  document.body.append(tip);
  const show = (el) => {
    tip.textContent = el.dataset.tip;
    const r = el.getBoundingClientRect();
    tip.style.left = `${Math.max(8, Math.min(innerWidth - 328, r.left))}px`;
    tip.style.top = `${r.bottom + 8 + 120 > innerHeight ? r.top - 8 - tip.offsetHeight : r.bottom + 8}px`;
    tip.classList.add("on");
  };
  const hide = () => tip.classList.remove("on");
  for (const ev of ["mouseover", "focusin"]) {
    document.addEventListener(ev, (e) => { const el = e.target.closest?.("[data-tip]"); el ? show(el) : hide(); });
  }
  document.addEventListener("click", (e) => { const el = e.target.closest?.("[data-tip]"); el ? show(el) : hide(); });
  document.addEventListener("scroll", hide, true);
}
