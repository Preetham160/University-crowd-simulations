// Evacuation replay: per-second JuPedSim positions (Int16, decimetres) interpolated smoothly,
// people coloured by local crowd density, plus a live density heatmap on the ground.
import * as THREE from "three";

const SENTINEL = -32768;
export const SAFE_COLOR = "#3ddc84";
// density ramp (p/m²): calm blue -> yellow (warn) -> red (danger)
function ramp(d, warn, danger, out) {
  const t = Math.min(1, d / danger);
  if (d < warn * 0.5) out.setRGB(0.36, 0.6, 1.0);                                  // free flow
  else if (d < warn) out.setRGB(1.0, 0.82 - 0.2 * (d / warn), 0.25);              // dense
  else out.setRGB(1.0, 0.35 * (1 - t), 0.25 * (1 - t));                           // critical
  return out;
}

export class EvacCrowd {
  constructor(scene, replay, traj) {
    this.r = replay;
    this.traj = new Int16Array(traj);
    const N = (this.N = replay.meta.agents);
    this.F = replay.meta.frames;
    this.dt = replay.meta.frame_dt;
    this.thr = replay.meta.thresholds;
    this.arrive = Float32Array.from(replay.agents.arrive, (v) => (v == null ? Infinity : v));
    this.ap = Int16Array.from(replay.agents.ap);
    this.aps = replay.assembly_points;
    this.tick = 0;

    const geo = new THREE.CapsuleGeometry(0.42, 1.2, 3, 8).translate(0, 1.02, 0);
    this.mesh = new THREE.InstancedMesh(geo, new THREE.MeshStandardMaterial({ roughness: 0.55 }), N);
    this.mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    this.mesh.frustumCulled = false;
    this.mesh.castShadow = true;
    this.mesh.instanceMatrix.array.fill(0);
    const c = new THREE.Color(1, 1, 1);
    for (let i = 0; i < N; i++) this.mesh.setColorAt(i, c);
    scene.add(this.mesh);

    // ---- live density grid + heatmap texture ----
    const g = replay.density;
    this.g = g;
    this.counts = new Float32Array(g.nx * g.ny);
    this.dens = new Float32Array(g.nx * g.ny);
    this.pixels = new Uint8Array(g.nx * g.ny * 4);
    this.tex = new THREE.DataTexture(this.pixels, g.nx, g.ny, THREE.RGBAFormat);
    this.tex.magFilter = this.tex.minFilter = THREE.LinearFilter;
    this.tex.needsUpdate = true;
    const w = g.nx * g.cell, h = g.ny * g.cell;
    const plane = new THREE.Mesh(new THREE.PlaneGeometry(w, h).rotateX(-Math.PI / 2),
      new THREE.MeshBasicMaterial({ map: this.tex, transparent: true, depthWrite: false, opacity: 0.9 }));
    plane.position.set(g.x0 + w / 2, 0.35, -(g.y0 + h / 2));
    plane.renderOrder = 2;
    this.heat = plane;
    scene.add(plane);
    this.mode = "live";        // live | peak
    this.peakCells = g.peak;   // [ix, iy, density*100]

    this.stats = { moving: 0, safe: 0, maxDensity: 0, maxAt: null };
    this._c = new THREE.Color();
  }

  /** Position everyone at t seconds after the alarm. */
  update(t, scale = 1) {
    const { traj, N, F, g } = this;
    const a = this.mesh.instanceMatrix.array;
    const f = Math.min(F - 1, Math.max(0, Math.floor(t / this.dt) - 1));   // frame k is at (k+1)*dt
    const f2 = Math.min(F - 1, f + 1);
    const frac = Math.min(1, Math.max(0, t / this.dt - 1 - f));
    const xs = new Float32Array(N), ys = new Float32Array(N), live = new Uint8Array(N);
    let moving = 0, safe = 0;
    this.counts.fill(0);

    for (let i = 0; i < N; i++) {
      const p = (f * N + i) * 2, q = (f2 * N + i) * 2;
      let x, y;
      if (traj[p] !== SENTINEL && t >= this.dt) {
        x = traj[p] / 10; y = traj[p + 1] / 10;
        if (traj[q] !== SENTINEL) { x += (traj[q] / 10 - x) * frac; y += (traj[q + 1] / 10 - y) * frac; }
        live[i] = 1; moving++;
        const ix = Math.floor((x - g.x0) / g.cell), iy = Math.floor((y - g.y0) / g.cell);
        if (ix >= 0 && iy >= 0 && ix < g.nx && iy < g.ny) this.counts[iy * g.nx + ix]++;
      } else if (t >= this.arrive[i]) {
        // safe: standing in the assembly area (spread deterministically)
        const ap = this.aps[this.ap[i]], ang = i * 2.399, rr = ap.radius * 0.8 * Math.sqrt(((i * 7919) % 1000) / 1000);
        x = ap.center[0] + Math.cos(ang) * rr; y = ap.center[1] + Math.sin(ang) * rr;
        live[i] = 2; safe++;
      } else { a[i * 16] = a[i * 16 + 5] = a[i * 16 + 10] = 0; continue; }   // inside a building / not involved
      xs[i] = x; ys[i] = y;
      const m = i * 16;
      a[m] = a[m + 5] = a[m + 10] = scale; a[m + 15] = 1;
      a[m + 12] = x; a[m + 13] = 0.15; a[m + 14] = -y;
    }

    // density = people in a 3x3-cell window / area (same method as the Python metrics).
    // The full-grid pass is heavier, so it runs every 3rd frame.
    const { nx, ny, cell } = g, area = 9 * cell * cell;
    if (this.tick++ % 3 === 0) {
    let maxD = 0, maxIdx = -1;
    for (let iy = 0; iy < ny; iy++) for (let ix = 0; ix < nx; ix++) {
      let s = 0;
      for (let dy = -1; dy <= 1; dy++) { const yy = iy + dy; if (yy < 0 || yy >= ny) continue;
        for (let dx = -1; dx <= 1; dx++) { const xx = ix + dx; if (xx >= 0 && xx < nx) s += this.counts[yy * nx + xx]; } }
      const d = s / area, k = iy * nx + ix;
      this.dens[k] = d;
      if (d > maxD) { maxD = d; maxIdx = k; }
    }
    this.stats = { moving, safe, maxDensity: maxD,
      maxAt: maxIdx >= 0 ? [g.x0 + ((maxIdx % nx) + 0.5) * cell, g.y0 + (Math.floor(maxIdx / nx) + 0.5) * cell] : null };
    this.paintHeat();
    } else { this.stats.moving = moving; this.stats.safe = safe; }

    // colour each moving person by the density around them; safe people green
    for (let i = 0; i < N; i++) {
      if (!live[i]) continue;
      if (live[i] === 2) this.mesh.setColorAt(i, this._c.set(SAFE_COLOR));
      else {
        const ix = Math.floor((xs[i] - g.x0) / cell), iy = Math.floor((ys[i] - g.y0) / cell);
        const d = ix >= 0 && iy >= 0 && ix < nx && iy < ny ? this.dens[iy * nx + ix] : 0;
        this.mesh.setColorAt(i, ramp(d, this.thr.warn, this.thr.danger, this._c));
      }
    }
    this.mesh.instanceMatrix.needsUpdate = true;
    this.mesh.instanceColor.needsUpdate = true;
  }

  paintHeat() {
    const px = this.pixels, { warn, danger } = this.thr, c = this._c;
    px.fill(0);
    const put = (k, d) => {
      if (d < 0.25) return;
      ramp(d, warn, danger, c);
      px[k * 4] = c.r * 255; px[k * 4 + 1] = c.g * 255; px[k * 4 + 2] = c.b * 255;
      px[k * 4 + 3] = Math.min(220, 60 + (d / danger) * 200);
    };
    if (this.mode === "peak") for (const [ix, iy, v] of this.peakCells) put(iy * this.g.nx + ix, v / 100);
    else for (let k = 0; k < this.dens.length; k++) put(k, this.dens[k]);
    this.tex.needsUpdate = true;
  }
}
