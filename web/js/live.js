// Stage 10 part B: watch a crowd run while it is being simulated (?live=<job id>).
// Frames come over a WebSocket (/ws/live) from scripts/serve.py: the people walking right now (decimetres) and a
// few numbers. Shows a LIVE badge, progress, pause / cancel. When the run ends — or if streaming fails — the normal
// replay opens (?scenario=<run id>), so the static replay path is unchanged.
import * as THREE from "three";
import { peopleMaterial } from "./scene.js";

const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const clock = (t) => [3600, 60, 1].map((d, i) => String(Math.floor(t / d) % (i ? 60 : 24)).padStart(2, "0")).join(":");
const LABEL = { safe: "Safe at meeting points", arrived: "Arrived", in_venue: "In the venue", walking: "Walking now",
  max_density: "Most crowded spot (people/m²)" };

export function setupLive({ view, params }) {
  const jid = params.get("live");
  const box = document.createElement("div");
  box.className = "glass livebox";
  box.innerHTML = `<div class="lv-top"><span class="live-badge"><i></i>LIVE</span><b id="lv-title">Connecting…</b>
      <span class="lv-clock" id="lv-clock"></span></div>
    <div class="lv-prog"><div class="pbar"><div id="lv-bar" style="width:0%"></div></div><b id="lv-pct">0%</b></div>
    <div class="lv-phase" id="lv-phase">waiting for the simulation…</div>
    <div class="lv-stats" id="lv-stats"></div>
    <div class="lv-btns"><button class="btn ghost small" id="lv-pause">Pause</button>
      <button class="btn ghost small" id="lv-cancel">Cancel</button></div>
    <div class="lv-note" id="lv-note">You see the people who are walking right now, coloured by how crowded it is
      around them. The full replay (with everyone) opens when the run ends.</div>`;
  document.body.append(box);
  document.body.classList.add("live-mode");          // the replay player bar has nothing to play yet
  const $ = (s) => box.querySelector(s);
  // left panel + picker: say what is shown instead of the (absent) replay
  const legend = document.querySelector("#people-legend");
  if (legend) legend.innerHTML = `
    <li><span class="sw" style="background:#5b99ff;color:#5b99ff"></span>Walking, room to move</li>
    <li><span class="sw" style="background:#ffc040;color:#ffc040"></span>Crowded (≥ half the warning level)</li>
    <li><span class="sw" style="background:#ff4d3a;color:#ff4d3a"></span>Crowded (≥ warning level)</li>`;
  const picker = document.querySelector("#scenario");
  if (picker) { picker.insertAdjacentHTML("afterbegin", `<option selected>● Live run</option>`); picker.selectedIndex = 0; }

  // people: one capsule per walking person, re-used every frame (grows when needed)
  let mesh = null, cap = 0, thr = { warn: 4, danger: 5 }, scale = 1, lastXY = [];
  view.onFrame((dt, s) => {                     // people grow when zoomed out (same scale as the replay)
    if (Math.abs(s - scale) > 0.05 * scale) { scale = s; if (lastXY.length) draw(lastXY); }
  });
  const m4 = new THREE.Matrix4(), col = new THREE.Color();
  const C = { free: new THREE.Color("#5b99ff"), dense: new THREE.Color("#ffc040"), critical: new THREE.Color("#ff4d3a") };
  function draw(xy) {
    lastXY = xy;
    const n = xy.length / 2;
    if (n > cap) {
      if (mesh) { view.scene.remove(mesh); mesh.dispose(); }
      cap = Math.max(256, Math.ceil(n * 1.5));
      mesh = new THREE.InstancedMesh(new THREE.CapsuleGeometry(0.42, 1.2, 3, 8).translate(0, 1.02, 0), peopleMaterial(), cap);
      mesh.frustumCulled = false;
      view.scene.add(mesh);
    }
    // local density: people in the 3 x 3 m around each person / 9 m² (like the replay's density colours)
    const cells = new Map(), key = (i, j) => i * 100003 + j;
    for (let k = 0; k < n; k++) {
      const c = key(Math.floor(xy[2 * k] / 10), Math.floor(xy[2 * k + 1] / 10));
      cells.set(c, (cells.get(c) ?? 0) + 1);
    }
    for (let k = 0; k < n; k++) {
      const x = xy[2 * k] / 10, y = xy[2 * k + 1] / 10, i = Math.floor(x), j = Math.floor(y);
      let cnt = 0;
      for (let di = -1; di <= 1; di++) for (let dj = -1; dj <= 1; dj++) cnt += cells.get(key(i + di, j + dj)) ?? 0;
      const d = cnt / 9;
      mesh.setMatrixAt(k, m4.makeScale(scale, scale, scale).setPosition(x, 0.15, -y));
      mesh.setColorAt(k, col.copy(d >= thr.warn ? C.critical : d >= thr.warn / 2 ? C.dense : C.free));
    }
    mesh.count = n;
    mesh.instanceMatrix.needsUpdate = true;
    if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
  }

  function status(st, f) {
    $("#lv-title").textContent = st.label || "Simulation running";
    $("#lv-bar").style.width = `${st.pct}%`;
    $("#lv-pct").textContent = `${st.pct}%`;
    $("#lv-phase").textContent = st.paused ? "Paused" : st.state === "queued" ? "Waiting for its turn…" : `${st.phase} · ${Math.round(st.seconds)} s`;
    $("#lv-pause").textContent = st.paused ? "Resume" : "Pause";
    box.classList.toggle("paused", !!st.paused);
    if (!st.stream && st.state === "running")
      $("#lv-note").textContent = "This run is not being streamed (another live view is open, or it's not a crowd run). Progress only; the replay opens when it ends.";
    if (f) {
      $("#lv-clock").textContent = clock(f.t);
      const m = f.m, total = m.total ? ` / ${m.total.toLocaleString("en-IN")}` : "";
      $("#lv-stats").innerHTML = Object.entries(m).filter(([k]) => LABEL[k]).map(([k, v]) =>
        `<div><span>${LABEL[k]}</span><b>${k === "max_density" ? v.toFixed(2) : v.toLocaleString("en-IN")}${["safe", "arrived", "in_venue"].includes(k) ? total : ""}</b></div>`).join("");
    }
  }

  let done = false, paused = false, sock = null;
  const base = params.get("base");
  async function openResult(runId, baseId) {
    let b = baseId ?? base;
    if (!b && params.get("basejob")) b = (await fetch(`/api/runs/${params.get("basejob")}`).then((r) => r.json()).catch(() => ({}))).run_id;
    location.search = `?scenario=${runId}${b && b !== runId ? `&compare=${b}` : ""}`;
  }
  function finish(e) {
    done = true;
    box.classList.add("ended");
    if (e.state === "done" || e.state === "cached") {
      $("#lv-phase").textContent = "Finished — opening the full replay…";
      $("#lv-bar").style.width = "100%";
      setTimeout(() => openResult(e.run_id, e.base), 1200);
    } else {
      $("#lv-phase").textContent = e.state === "cancelled" ? "Cancelled." : `Something went wrong: ${e.error ?? ""}`;
      $(".lv-btns").innerHTML = `<a class="btn ghost small" href="?">Back to the campus</a>`;
    }
  }
  // fallback: no live frames -> follow the job over plain HTTP and open the replay when it is ready
  async function fallback(why) {
    if (done) return;
    box.classList.add("nolive");
    $(".live-badge").innerHTML = "<i></i>NOT LIVE";
    $("#lv-note").textContent = `${why} The result will open as a normal replay when the run is ready.`;
    const poll = async () => {
      const j = await fetch(`/api/runs/${jid}`).then((r) => (r.ok ? r.json() : null)).catch(() => null);
      if (!j) return ($("#lv-phase").textContent = "This run is no longer known to the server.");
      status(j);
      if (["queued", "running"].includes(j.state)) return setTimeout(poll, 1500);
      finish({ ...j, base: j.base });
    };
    poll();
  }

  try {
    sock = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/live?job=${encodeURIComponent(jid)}`);
  } catch { fallback("Live streaming is not available."); }
  if (sock) {
    sock.onmessage = (ev) => {
      const m = JSON.parse(ev.data);
      if (m.type === "hello") thr = m.thresholds;
      else if (m.type === "frame") { draw(m.frame.xy); status(m.status, m.frame); paused = m.status.paused; }
      else if (m.type === "status") { status(m); paused = m.paused; }
      else if (m.type === "end") finish(m);
      else if (m.type === "busy") { sock.close(); fallback("Another live view is already open."); }
      else if (m.type === "error") { sock.close(); fallback(m.error + "."); }
    };
    sock.onclose = () => { if (!done) fallback("The live connection closed."); };
  }
  $("#lv-pause").onclick = () => sock?.readyState === 1 && sock.send(paused ? "resume" : "pause");
  $("#lv-cancel").onclick = () => (sock?.readyState === 1 ? sock.send("cancel") : fetch(`/api/runs/${jid}/cancel`, { method: "POST" }));
}
