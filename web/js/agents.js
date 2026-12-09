// Crowd replay: turns a scenario replay (paths + trips) into moving people.
// Each agent's position is computed from its current trip, so playback is smooth at
// any speed and the timeline can be scrubbed freely.
import * as THREE from "three";

export const PURPOSE_COLORS = ["#2fd3ad", "#5b8cff", "#ffa928", "#b18cff", "#6ad46a", "#ff6b8a", "#e3e7f0"];
export const PURPOSE_LABELS = ["Arriving", "To class", "To food", "To library", "To lawn", "Leaving", "Staff/faculty"];
const DWELL_COLOR = "#f4f1ea";

/** Small deterministic hash -> [0, 1). */
const hash = (i, k) => {
  let h = Math.imul(i ^ (k * 0x9e3779b1), 0x85ebca6b);
  h ^= h >>> 13; h = Math.imul(h, 0xc2b2ae35); h ^= h >>> 16;
  return (h >>> 0) / 4294967296;
};

export class Crowd {
  constructor(scene, replay) {
    this.r = replay;
    const N = replay.meta.agents;
    this.trips = Int32Array.from(replay.trips);
    this.start = Int32Array.from(replay.agents.start);
    this.speed = Float32Array.from(replay.agents.speed);
    this.gone = Float64Array.from(replay.agents.gone, (g) => (g == null ? Infinity : g));
    this.origin = Int32Array.from(replay.agents.origin);
    this.hostel = Uint8Array.from(replay.agents.home, (h) => +(h === "hostel"));
    this.cursor = Int32Array.from(this.start, (s) => s - 1);
    this.lastColor = new Int8Array(N).fill(-2);
    this.offset = Float32Array.from({ length: N }, (_, i) => (hash(i, 1) - 0.5) * 2.6);   // walk side-by-side
    this.paths = replay.paths.map((p) => {
      const pts = Float32Array.from(p.pts), n = pts.length / 2, cum = new Float32Array(n);
      for (let k = 1; k < n; k++) cum[k] = cum[k - 1] + Math.hypot(pts[2 * k] - pts[2 * k - 2], pts[2 * k + 1] - pts[2 * k - 1]);
      return { pts, cum, len: cum[n - 1] };
    });
    this.places = replay.places;
    this.dwellR = replay.places.map((p) => (p.kind === "lawn" ? p.radius * 0.85 : p.kind === "bus_bay" ? 9 : 7));
    this.occupancy = new Int32Array(replay.places.length);
    this.n = Math.min(N, replay.meta.default_population ?? 1500);

    // One instanced mesh for everyone: a slightly enlarged person-sized capsule.
    const geo = new THREE.CapsuleGeometry(0.42, 1.2, 3, 8).translate(0, 1.02, 0);
    const mat = new THREE.MeshStandardMaterial({ roughness: 0.55, metalness: 0.05 });
    this.mesh = new THREE.InstancedMesh(geo, mat, N);
    this.mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    this.mesh.frustumCulled = false;
    this.mesh.castShadow = true;
    this.mesh.instanceMatrix.array.fill(0);
    const white = new THREE.Color(1, 1, 1);
    for (let i = 0; i < N; i++) this.mesh.setColorAt(i, white);
    this.colors = PURPOSE_COLORS.map((c) => new THREE.Color(c)).concat([new THREE.Color(DWELL_COLOR)]);
    scene.add(this.mesh);
    this.stats = { onCampus: 0, walking: 0, outdoors: 0, inside: 0, byPurpose: new Int32Array(7) };
  }

  setCount(n) {
    this.n = n;
    const a = this.mesh.instanceMatrix.array;
    a.fill(0, n * 16);                       // hide everyone above the slider value
    this.mesh.instanceMatrix.needsUpdate = true;
  }

  /** Position every agent at simulation time T (seconds since midnight). */
  update(T, scale = 1) {
    const { trips, start, cursor, paths, places } = this;
    const a = this.mesh.instanceMatrix.array;
    const occ = this.occupancy.fill(0);
    const st = this.stats;
    st.walking = st.outdoors = st.inside = 0;
    st.byPurpose.fill(0);
    let colorDirty = false;

    for (let i = 0; i < this.n; i++) {
      const s = start[i], e = start[i + 1];
      let k = cursor[i];
      while (k + 1 < e && trips[(k + 1) * 4] <= T) k++;     // forward in time
      while (k >= s && trips[k * 4] > T) k--;               // backward (scrubbing)
      cursor[i] = k;

      const m = i * 16;
      let x = 0, y = 0, color = -1;
      if (k < s) {                                          // not yet arrived
        if (this.hostel[i]) { occ[this.origin[i]]++; st.inside++; }
        a[m] = a[m + 5] = a[m + 10] = 0;
        continue;
      }
      const t0 = trips[k * 4], path = paths[trips[k * 4 + 1]], dest = trips[k * 4 + 2], purpose = trips[k * 4 + 3];
      const d = (T - t0) * this.speed[i];
      if (d < path.len) {
        // walking: find the segment by binary search on cumulative length
        const cum = path.cum;
        let lo = 0, hi = cum.length - 1;
        while (hi - lo > 1) { const mid = (lo + hi) >> 1; if (cum[mid] <= d) lo = mid; else hi = mid; }
        const p = path.pts, f = (d - cum[lo]) / (cum[hi] - cum[lo] || 1);
        const dx = p[2 * hi] - p[2 * lo], dy = p[2 * hi + 1] - p[2 * lo + 1], L = Math.hypot(dx, dy) || 1;
        x = p[2 * lo] + dx * f - (dy / L) * this.offset[i];
        y = p[2 * lo + 1] + dy * f + (dx / L) * this.offset[i];
        color = purpose;
        st.walking++; st.byPurpose[purpose]++;
      } else if (T >= this.gone[i]) {                       // left campus
        a[m] = a[m + 5] = a[m + 10] = 0;
        continue;
      } else if (places[dest].open) {                       // standing around outdoors
        const ang = hash(i, 2) * 6.283, rr = this.dwellR[dest] * Math.sqrt(hash(i, 3));
        x = places[dest].xy[0] + Math.cos(ang) * rr;
        y = places[dest].xy[1] + Math.sin(ang) * rr;
        color = 7;
        st.outdoors++;
      } else {                                              // inside a building
        occ[dest]++; st.inside++;
        a[m] = a[m + 5] = a[m + 10] = 0;
        continue;
      }
      a[m] = a[m + 5] = a[m + 10] = scale; a[m + 15] = 1;
      a[m + 12] = x; a[m + 13] = 0.15; a[m + 14] = -y;
      if (color !== this.lastColor[i]) { this.mesh.setColorAt(i, this.colors[color]); this.lastColor[i] = color; colorDirty = true; }
    }
    st.onCampus = st.walking + st.outdoors + st.inside;
    this.mesh.instanceMatrix.needsUpdate = true;
    if (colorDirty) this.mesh.instanceColor.needsUpdate = true;
  }

  /** People on campus and walking, in 5-minute bins over the day (for the chart). */
  dayCurve(bin = 300) {
    const [d0, d1] = this.r.meta.day, nb = Math.ceil((d1 - d0) / bin);
    const on = new Float32Array(nb), walk = new Float32Array(nb);
    for (let i = 0; i < this.n; i++) {
      const s = this.start[i], e = this.start[i + 1];
      const arrive = this.hostel[i] ? d0 : this.trips[s * 4];
      const leave = Math.min(this.gone[i], d1);
      for (let b = Math.max(0, Math.floor((arrive - d0) / bin)); b < Math.min(nb, Math.ceil((leave - d0) / bin)); b++) on[b]++;
      for (let k = s; k < e; k++) {
        const t0 = this.trips[k * 4], t1 = t0 + this.paths[this.trips[k * 4 + 1]].len / this.speed[i];
        for (let b = Math.max(0, Math.floor((t0 - d0) / bin)); b <= Math.min(nb - 1, Math.floor((t1 - d0) / bin)); b++) walk[b]++;
      }
    }
    return { on, walk, bin, d0, d1 };
  }
}
