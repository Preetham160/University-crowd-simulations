// Frame-based crowd replay for JuPedSim scenarios (evacuation, events).
// Positions come as Int16 decimetres per frame; -32768 = not on the outdoor map.
// Between/after frames an agent can be "parked" (standing still at a known spot).
// People are coloured by the crowd density around them, and a live heatmap is painted on the ground.
import * as THREE from "three";
import { peopleMaterial } from "./scene.js";

const SENTINEL = -32768;
export const SAFE_COLOR = "#3ddc84";

/** density (people per m²) -> colour: calm blue, dense yellow (≥ warn/2), critical red (≥ warn). */
export function ramp(d, warn, danger, out) {
  const t = Math.min(1, d / danger);
  if (d < warn * 0.5) out.setRGB(0.36, 0.6, 1.0);
  else if (d < warn) out.setRGB(1.0, 0.82 - 0.2 * (d / warn), 0.25);
  else out.setRGB(1.0, 0.35 * (1 - t), 0.25 * (1 - t));
  return out;
}

/**
 * Live crowd density on a grid (people per m², 3x3-cell window like Python's DensityGrid) and a
 * heatmap texture laid on the ground. Usage per frame: clear(), add(x, y) for each person, compute().
 * density: {x0, y0, cell, nx, ny, peak?}; thresholds: {warn, danger}.
 */
export class DensityHeat {
  constructor(scene, density, thresholds) {
    Object.assign(this, { density, thresholds });
    const g = density;
    this.counts = new Float32Array(g.nx * g.ny);
    this.dens = new Float32Array(g.nx * g.ny);
    this.pixels = new Uint8Array(g.nx * g.ny * 4);
    this.tex = new THREE.DataTexture(this.pixels, g.nx, g.ny, THREE.RGBAFormat);
    this.tex.magFilter = this.tex.minFilter = THREE.LinearFilter;
    this.tex.needsUpdate = true;
    const w = g.nx * g.cell, h = g.ny * g.cell;
    this.mesh = new THREE.Mesh(new THREE.PlaneGeometry(w, h).rotateX(-Math.PI / 2),
      // an overlay: not darkened by night exposure or haze
      new THREE.MeshBasicMaterial({ map: this.tex, transparent: true, depthWrite: false, opacity: 0.9, toneMapped: false, fog: false }));
    this.mesh.position.set(g.x0 + w / 2, 0.35, -(g.y0 + h / 2));
    this.mesh.renderOrder = 2;
    scene.add(this.mesh);
    this.maxDensity = 0;
    this.maxAt = null;
    this._c = new THREE.Color();
  }

  clear() { this.counts.fill(0); }

  add(x, y) {
    const g = this.density, ix = Math.floor((x - g.x0) / g.cell), iy = Math.floor((y - g.y0) / g.cell);
    if (ix >= 0 && iy >= 0 && ix < g.nx && iy < g.ny) this.counts[iy * g.nx + ix]++;
  }

  /** Density (people per m²) at a point, from the last compute(). */
  at(x, y) {
    const g = this.density, ix = Math.floor((x - g.x0) / g.cell), iy = Math.floor((y - g.y0) / g.cell);
    return ix >= 0 && iy >= 0 && ix < g.nx && iy < g.ny ? this.dens[iy * g.nx + ix] : 0;
  }

  compute() {
    const { nx, ny, cell, x0, y0 } = this.density, area = 9 * cell * cell, c = this.counts;
    let maxD = 0, maxIdx = -1;
    for (let iy = 0; iy < ny; iy++) for (let ix = 0; ix < nx; ix++) {
      let s = 0;
      for (let dy = -1; dy <= 1; dy++) {
        const yy = iy + dy; if (yy < 0 || yy >= ny) continue;
        const row = yy * nx;
        for (let dx = -1; dx <= 1; dx++) { const xx = ix + dx; if (xx >= 0 && xx < nx) s += c[row + xx]; }
      }
      const d = s / area, k = iy * nx + ix;
      this.dens[k] = d;
      if (d > maxD) { maxD = d; maxIdx = k; }
    }
    this.maxDensity = maxD;
    this.maxAt = maxIdx >= 0 ? [x0 + ((maxIdx % nx) + 0.5) * cell, y0 + (Math.floor(maxIdx / nx) + 0.5) * cell] : null;
    this.paint();
  }

  paint(mode = this.mode ?? "live") {
    const px = this.pixels, { warn, danger } = this.thresholds, c = this._c;
    px.fill(0);
    const put = (k, d) => {
      if (d < 0.25) return;
      ramp(d, warn, danger, c);
      px[k * 4] = c.r * 255; px[k * 4 + 1] = c.g * 255; px[k * 4 + 2] = c.b * 255;
      px[k * 4 + 3] = Math.min(220, 60 + (d / danger) * 200);
    };
    if (mode === "peak") for (const [ix, iy, v] of this.density.peak) put(iy * this.density.nx + ix, v / 100);
    else for (let k = 0; k < this.dens.length; k++) put(k, this.dens[k]);
    this.tex.needsUpdate = true;
  }
}

export class FrameCrowd {
  /**
   * opts: { N, traj (ArrayBuffer), segments: [{t0, dt, f0, n}], thresholds, density: {x0,y0,cell,nx,ny,peak},
   *         park: {from, to, x, y} (Float32Arrays, optional), parkColor (css colour or null = by density),
   *         parkInDensity (bool) }
   */
  constructor(scene, opts) {
    Object.assign(this, opts);
    this.traj = new Int16Array(opts.traj);
    const N = this.N;

    const geo = new THREE.CapsuleGeometry(0.42, 1.2, 3, 8).translate(0, 1.02, 0);
    this.mesh = new THREE.InstancedMesh(geo, peopleMaterial(), N);
    this.mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    this.mesh.frustumCulled = false;
    this.mesh.castShadow = true;
    this.mesh.instanceMatrix.array.fill(0);
    const white = new THREE.Color(1, 1, 1);
    for (let i = 0; i < N; i++) this.mesh.setColorAt(i, white);
    scene.add(this.mesh);

    // live density grid + heatmap texture
    this.grid = new DensityHeat(scene, this.density, this.thresholds);
    this.heat = this.grid.mesh;

    this.xs = new Float32Array(N); this.ys = new Float32Array(N); this.state = new Uint8Array(N);
    this.stats = { moving: 0, parked: 0, maxDensity: 0, maxAt: null };
    this.tick = 0;
    this.lastT = null;
    this._c = new THREE.Color();
    this.parkC = this.parkColor ? new THREE.Color(this.parkColor) : null;
  }

  /** Frame index (float) at time T, or null if T is outside every recorded segment. */
  frameAt(T) {
    for (const s of this.segments) {
      const fi = (T - s.t0) / s.dt;
      if (fi >= -1 && fi <= s.n - 1) return { s, fi: Math.max(0, fi) };
    }
    return null;
  }

  update(T, scale = 1) {
    const { traj, N, state, xs, ys } = this;
    const a = this.mesh.instanceMatrix.array;
    const fr = this.frameAt(T);
    let f = -1, f2 = -1, frac = 0;
    if (fr) {
      const base = Math.floor(fr.fi);
      f = fr.s.f0 + base;
      f2 = fr.s.f0 + Math.min(fr.s.n - 1, base + 1);
      frac = fr.fi - base;
    }
    let moving = 0, parked = 0;
    this.grid.clear();
    const P = this.park;

    for (let i = 0; i < N; i++) {
      let x, y, st = 0;
      if (f >= 0 && traj[(f * N + i) * 2] !== SENTINEL) {
        const p = (f * N + i) * 2, q = (f2 * N + i) * 2;
        x = traj[p] / 10; y = traj[p + 1] / 10;
        if (traj[q] !== SENTINEL) { x += (traj[q] / 10 - x) * frac; y += (traj[q + 1] / 10 - y) * frac; }
        st = 1; moving++;
      } else if (P && T >= P.from[i] && T < P.to[i]) {
        x = P.x[i]; y = P.y[i]; st = 2; parked++;
      }
      state[i] = st;
      const m = i * 16;
      if (!st) { a[m] = a[m + 5] = a[m + 10] = 0; continue; }
      xs[i] = x; ys[i] = y;
      if (st === 1 || this.parkInDensity) this.grid.add(x, y);
      a[m] = a[m + 5] = a[m + 10] = scale; a[m + 15] = 1;
      a[m + 12] = x; a[m + 13] = 0.15; a[m + 14] = -y;
    }
    this.stats.moving = moving; this.stats.parked = parked;

    // Full-grid density pass (3x3-cell window, same as Python) every 3rd frame or when scrubbing.
    if (this.tick++ % 3 === 0 || this.lastT === null || Math.abs(T - this.lastT) > 5) {
      this.grid.compute();
      this.stats.maxDensity = this.grid.maxDensity;
      this.stats.maxAt = this.grid.maxAt;
    }
    this.lastT = T;

    const { warn, danger } = this.thresholds;
    for (let i = 0; i < N; i++) {
      if (!state[i]) continue;
      if (state[i] === 2 && this.parkC) { this.mesh.setColorAt(i, this.parkC); continue; }
      this.mesh.setColorAt(i, ramp(this.grid.at(xs[i], ys[i]), warn, danger, this._c));
    }
    this.mesh.instanceMatrix.needsUpdate = true;
    this.mesh.instanceColor.needsUpdate = true;
  }
}
