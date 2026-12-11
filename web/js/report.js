// Printable one-page report (Stage 12 addendum). Shows ONLY the plain-language text written by campustwin/plain.py
// (from the runs' numbers) plus a small map with the trouble spots. ?run=<id>&ens=<id,id>&sens=<id,id>
const q = new URLSearchParams(location.search);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const get = (u) => fetch(u).then((r) => (r.ok ? r.json() : null)).catch(() => null);
const ids = (k) => (q.get(k) ?? "").split(",").filter(Boolean);
const fmtT = (s) => { s = Math.round(s); return s < 60 ? `${s} s` : s % 60 ? `${Math.floor(s / 60)} min ${s % 60} s` : `${s / 60} min`; };
const show = (v, u) => (v == null ? "unknown" : u === "s" ? fmtT(v) : u === "p/m2" ? `${v.toFixed(1)} people per m²` : Math.round(v).toLocaleString("en-IN"));

const [index, campus] = await Promise.all([get("../output/runs/index.json"), get("../data/campus.json")]);
const run = (index ?? []).find((e) => e.id === q.get("run"));
const ens = (await Promise.all(ids("ens").map((i) => get(`../output/ensembles/${i}/summary.json`)))).filter(Boolean);
const sens = (await Promise.all(ids("sens").map((i) => get(`../output/sensitivity/${i}/summary.json`)))).filter(Boolean);
const P = run?.plain ?? ens[0]?.plain;
const title = run?.label ?? ens[0]?.label ?? "CampusTwin";
const summary = [...(P?.summary ?? []), ...sens.flatMap((s) => s.plain?.matters?.slice(0, 1) ?? [])];
const ranges = ens.flatMap((e) => e.plain?.ranges ?? []);
const actions = sens.flatMap((s) => s.plain?.actions ?? []).slice(0, 3);
const callouts = run?.plain?.callouts ?? [];
const n = ens[0]?.n ?? 1;
const v = P?.verdict;

/** Small top-down campus map: building footprints + numbered trouble spots. */
function map() {
  if (!campus || !callouts.length) return "";
  const pts = campus.buildings.flatMap((b) => b.footprint);
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
  const x0 = Math.min(...xs) - 30, x1 = Math.max(...xs) + 30, y0 = Math.min(...ys) - 30, y1 = Math.max(...ys) + 30;
  const W = 640, H = (W * (y1 - y0)) / (x1 - x0), X = (x) => ((x - x0) / (x1 - x0)) * W, Y = (y) => H - ((y - y0) / (y1 - y0)) * H;
  const poly = (fp) => fp.map(([x, y]) => `${X(x).toFixed(1)},${Y(y).toFixed(1)}`).join(" ");
  return `<svg class="map" viewBox="0 0 ${W} ${H.toFixed(0)}" role="img" aria-label="Campus map with trouble spots">
    ${campus.buildings.map((b) => `<polygon points="${poly(b.footprint)}"/>`).join("")}
    ${callouts.map((c, i) => `<g class="spot"><circle cx="${X(c.xy[0])}" cy="${Y(c.xy[1])}" r="16"/>
      <text x="${X(c.xy[0])}" y="${Y(c.xy[1]) + 6}">${i + 1}</text></g>`).join("")}</svg>`;
}

document.title = `CampusTwin report · ${title}`;
document.getElementById("r").innerHTML = `
  <header><div class="brand">CampusTwin · REVA University</div><h1>${esc(title)}</h1>
    <p class="lede">${esc(summary[0] ?? "")}</p></header>
  ${v ? `<div class="verdict lvl-${v.level}"><span class="icon">${esc(v.icon)}</span><b>${esc(v.word)}</b>
    <span>${esc(v.why)}</span><small>Where this limit comes from: ${esc(v.source)}</small></div>` : ""}
  <h2>In short</h2><p>${summary.slice(1).map(esc).join(" ")}</p>
  ${ranges.length ? `<h2>Best case, typical and worst case (${n} runs)</h2><div class="ranges">${ranges.map((r) => `<div class="range">
    <b>${esc(r.label)}</b><span>best case ${show(r.best, r.unit)}</span><span class="t">typical ${show(r.typical, r.unit)}</span>
    <span>worst case ${show(r.worst, r.unit)}</span></div>`).join("")}</div>` : ""}
  ${callouts.length ? `<h2>Trouble spots</h2><div class="spots">${map()}<ol>${callouts.map((c) =>
    `<li><b>${esc(c.title)}</b><br>${c.detail.map(esc).join(" ")}</li>`).join("")}</ol></div>` : ""}
  <h2>What can be done</h2>${actions.length ? `<ol>${actions.map((a) => `<li><b>${esc(a.text)}</b> (${esc(a.cost)}). ${esc(a.why)}</li>`).join("")}</ol>`
    : `<p>${sens.length ? esc(sens[0].plain?.no_actions) : "We have not yet tested which changes help most here."}</p>`}
  ${P?.meaning?.length ? `<h2>What this means</h2>${P.meaning.map((m) => `<p>${esc(m)}</p>`).join("")}` : ""}
  <div class="limits"><b>Limits.</b> Based on ${n} simulated run${n === 1 ? "" : "s"} using assumed inputs. These are estimates,
    not predictions, until calibrated with real campus data. <b>Numbers are assumed until calibrated.</b></div>
  <footer>Map data © OpenStreetMap contributors (ODbL). Synthetic people only, no personal data.</footer>`;
