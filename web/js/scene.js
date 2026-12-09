// Three.js scene for the campus: sky, ground, roads, areas, trees, buildings, gates, zones.
// Coordinates: campus.json uses x = east, y = north (metres).
// In Three.js we map that to (x, height, -y) so north points to -Z.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { CSS2DRenderer, CSS2DObject } from "three/addons/renderers/CSS2DRenderer.js";
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js";
import { Sky } from "three/addons/objects/Sky.js";

export const TYPE_COLORS = {
  academic: "#7c9cff", library: "#b18cff", admin: "#5ec8ff", canteen: "#ffb547",
  hostel: "#ff7aa8", staff_housing: "#f28b6b", utility: "#6b7488", other: "#9aa5bd",
};
// Realistic material palette
const AREA_COLORS = { green: 0x4d7535, sport: 0x3f7a35, parking: 0x55585e, construction: 0x8a6c50, farmland: 0x76804a };
const FACADES = [0xe9e3d7, 0xdcd6cc, 0xefe9de, 0xd8cfc0, 0xc8826a];   // cream, light grey, off-white, sand, brick
const ROOFS = [0x9c9a93, 0x8f8d87, 0xa7a39a];

/** Material for instanced people: lit normally, plus a faint glow in their own colour so
 *  they stay readable at dusk/night. */
export function peopleMaterial() {
  const m = new THREE.MeshStandardMaterial({ roughness: 0.55, metalness: 0.05 });
  m.onBeforeCompile = (s) => {
    s.fragmentShader = s.fragmentShader.replace("#include <emissivemap_fragment>",
      "#include <emissivemap_fragment>\n#ifdef USE_INSTANCING_COLOR\n totalEmissiveRadiance += vColor * 0.35;\n#endif");
  };
  return m;
}

// ---------- small geometry helpers ----------
export const v3 = (x, y, h = 0) => new THREE.Vector3(x, h, -y);

function shapeOf(ring, holes = []) {
  const s = new THREE.Shape(ring.map(([x, y]) => new THREE.Vector2(x, y)));
  for (const h of holes) s.holes.push(new THREE.Path(h.map(([x, y]) => new THREE.Vector2(x, y))));
  return s;
}

/** Flat filled polygons lying on the ground at layer index h (one draw call). */
function flat(shapes, color, h, opacity = 1) {
  const geo = new THREE.ShapeGeometry(shapes).rotateX(-Math.PI / 2);
  const mat = new THREE.MeshStandardMaterial({
    color, roughness: 0.95, metalness: 0, transparent: opacity < 1, opacity, depthWrite: opacity === 1,
    polygonOffset: true, polygonOffsetFactor: -h * 10, polygonOffsetUnits: -h * 10,
  });
  const m = new THREE.Mesh(geo, mat);
  m.position.y = h * 0.02;
  m.receiveShadow = true;
  return m;
}

function outline(ring, color, h, opacity = 1) {
  const pts = [...ring, ring[0]].map(([x, y]) => v3(x, y, h));
  return new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts),
    new THREE.LineBasicMaterial({ color, transparent: true, opacity }));
}

/** Ray-casting point-in-polygon test on [[x, y], ...]. */
export function inPoly([px, py], ring) {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i], [xj, yj] = ring[j];
    if ((yi > py) !== (yj > py) && px < ((xj - xi) * (py - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

// Deterministic pseudo-random numbers so trees/facades look the same every load.
function rng(seed) {
  return () => ((seed = (seed * 1664525 + 1013904223) >>> 0) / 4294967296);
}

// ---------- labels with priority-based decluttering ----------
const allLabels = [];
const tidy = (name) => name.replace(/ \((assumed|unnamed in OSM)\)/g, "");

function label(text, cls = "", priority = 0) {
  const el = document.createElement("div");
  el.className = `label ${cls}`;
  el.textContent = text;
  const obj = new CSS2DObject(el);
  allLabels.push({ obj, priority });
  return obj;
}

/** Hide lower-priority labels that overlap higher-priority ones on screen. */
function declutter() {
  const taken = [];
  for (const { obj } of [...allLabels].sort((a, b) => b.priority - a.priority)) {
    const el = obj.element;
    el.classList.remove("hidden");
    if (!obj.parent?.visible || el.style.display === "none") continue;
    const r = el.getBoundingClientRect();
    if (!r.width) continue;
    const pad = 4;
    if (taken.some((t) => r.left < t.right + pad && r.right > t.left - pad && r.top < t.bottom + pad && r.bottom > t.top - pad))
      el.classList.add("hidden");
    else taken.push(r);
  }
}

// ---------- procedural facade textures (one cell = 4 m wide x 3.5 m storey) ----------
function facadeTextures() {
  const mk = (draw) => {
    const c = document.createElement("canvas");
    c.width = c.height = 128;
    draw(c.getContext("2d"));
    const t = new THREE.CanvasTexture(c);
    t.wrapS = t.wrapT = THREE.RepeatWrapping;
    t.repeat.set(1 / 4, 1 / 3.5);
    t.colorSpace = THREE.SRGBColorSpace;
    t.anisotropy = 4;
    return t;
  };
  const albedo = mk((g) => {
    g.fillStyle = "#ffffff"; g.fillRect(0, 0, 128, 128);                 // wall (tinted by material colour)
    g.fillStyle = "#d8d8d8"; g.fillRect(0, 0, 128, 10);                  // floor slab band
    g.fillStyle = "#3c4a5a"; g.fillRect(18, 34, 92, 66);                 // window glass
    g.fillStyle = "#6f8297"; g.fillRect(18, 34, 92, 10);                 // sky reflection on glass
    g.fillStyle = "#ececec"; g.fillRect(62, 34, 4, 66);                  // mullion
  });
  const glow = mk((g) => {
    g.fillStyle = "#000"; g.fillRect(0, 0, 128, 128);
    g.fillStyle = "#ffd29a"; g.fillRect(18, 34, 44, 66);
    g.fillStyle = "#ffe3bd"; g.fillRect(66, 34, 44, 66);
  });
  return { albedo, glow };
}

// ---------- the scene ----------
export function createCampusScene(container, campus) {
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.75));
  renderer.setSize(innerWidth, innerHeight);
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 0.85;
  container.appendChild(renderer.domElement);

  const labelRenderer = new CSS2DRenderer();
  labelRenderer.setSize(innerWidth, innerHeight);
  Object.assign(labelRenderer.domElement.style, { position: "absolute", inset: "0", pointerEvents: "none" });
  container.appendChild(labelRenderer.domElement);

  const scene = new THREE.Scene();
  const fog = new THREE.Fog(0xb9c6d3, 900, 2800);
  scene.fog = fog;

  // Physical sky dome, driven by the sun position
  const sky = new Sky();
  sky.scale.setScalar(20000);
  sky.material.uniforms.turbidity.value = 7;
  sky.material.uniforms.rayleigh.value = 1.4;
  sky.material.uniforms.mieCoefficient.value = 0.006;
  sky.material.uniforms.mieDirectionalG.value = 0.82;
  scene.add(sky);

  // Cameras: perspective (3D) and orthographic (top-down, north up).
  const persp = new THREE.PerspectiveCamera(42, innerWidth / innerHeight, 1, 30000);
  const ortho = new THREE.OrthographicCamera(-1, 1, 1, -1, 1, 30000);
  ortho.up.set(0, 0, -1);
  const HOME = { pos: new THREE.Vector3(330, 280, 430), target: new THREE.Vector3(0, 0, -10) };
  persp.position.set(700, 900, 1100);

  const controls3d = new OrbitControls(persp, renderer.domElement);
  Object.assign(controls3d, { enableDamping: true, dampingFactor: 0.08, maxPolarAngle: Math.PI * 0.475,
    minDistance: 25, maxDistance: 1600, autoRotateSpeed: 0.6 });
  controls3d.target.copy(HOME.target);
  const controlsTop = new OrbitControls(ortho, renderer.domElement);
  Object.assign(controlsTop, { enableRotate: false, enableDamping: true, screenSpacePanning: true, minZoom: 0.5, maxZoom: 14 });
  controlsTop.enabled = false;
  let camera = persp, controls = controls3d;

  // Lights
  const hemi = new THREE.HemisphereLight(0xcfe0ff, 0x4a4436, 0.9);
  const sun = new THREE.DirectionalLight(0xfff1dc, 2.6);
  sun.castShadow = true;
  sun.shadow.mapSize.set(4096, 4096);
  Object.assign(sun.shadow.camera, { left: -450, right: 450, top: 450, bottom: -450, near: 10, far: 2500 });
  sun.shadow.bias = -0.0004;
  sun.shadow.normalBias = 0.6;
  scene.add(hemi, sun, sun.target);

  // ---------- layers ----------
  const layers = {};
  const layer = (name) => {
    const g = new THREE.Group();
    scene.add(g);
    return (layers[name] = g);
  };

  // Ground (muted earth/grass) and paved campus
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(12000, 12000).rotateX(-Math.PI / 2),
    new THREE.MeshStandardMaterial({ color: 0x66704c, roughness: 1 }));
  ground.receiveShadow = true;
  scene.add(ground);

  const gCampus = layer("boundary");
  gCampus.add(flat([shapeOf(campus.boundary)], 0x9d9686, 1));
  gCampus.add(outline(campus.boundary, 0x5b6170, 0.4, 0.8));

  // Ground areas (parks, pitches, parking...)
  const gAreas = layer("green");
  const byKind = {};
  for (const a of campus.areas) (byKind[a.kind] ??= []).push(shapeOf(a.polygon));
  for (const [kind, shapes] of Object.entries(byKind)) gAreas.add(flat(shapes, AREA_COLORS[kind] ?? 0x777777, 2));

  // Roads (asphalt) and footpaths (pavers)
  const gRoads = layer("roads");
  const roadShapes = (k) => campus.roads[k].map((p) => shapeOf(p.outer, p.holes));
  gRoads.add(flat(roadShapes("road"), 0x3d4046, 3));
  gRoads.add(flat(roadShapes("path"), 0xb9ab92, 4));

  // Context buildings around campus (merged into one mesh)
  const gContext = layer("context");
  if (campus.context_buildings.length) {
    const geo = mergeGeometries(campus.context_buildings.map((b) =>
      new THREE.ExtrudeGeometry(shapeOf(b.footprint), { depth: b.height, bevelEnabled: false }).rotateX(-Math.PI / 2)));
    const m = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ color: 0xcfc4b1, roughness: 0.9 }));
    m.castShadow = m.receiveShadow = true;
    gContext.add(m);
  }

  // Campus buildings: one mesh each so they can be picked
  const gBuildings = layer("buildings");
  const gLabels = layer("labels");
  const tex = facadeTextures();
  const buildingMeshes = [];
  for (const b of campus.buildings) {
    const geo = new THREE.ExtrudeGeometry(shapeOf(b.footprint), { depth: b.height, bevelEnabled: false }).rotateX(-Math.PI / 2);
    const r = rng(b.osm_id ?? b.id.length);
    const schematic = b.source === "schematic";
    const real = { wall: new THREE.Color(FACADES[Math.floor(r() * FACADES.length)]),
                   roof: new THREE.Color(ROOFS[Math.floor(r() * ROOFS.length)]) };
    const use = new THREE.Color(TYPE_COLORS[b.type] ?? TYPE_COLORS.other);
    const roof = new THREE.MeshStandardMaterial({ color: real.roof, roughness: 0.85,
      transparent: schematic, opacity: schematic ? 0.5 : 1 });
    const wall = new THREE.MeshStandardMaterial({ color: real.wall, map: tex.albedo, roughness: 0.7, metalness: 0.05,
      emissive: 0xffc57a, emissiveMap: tex.glow, emissiveIntensity: 0, transparent: schematic, opacity: schematic ? 0.5 : 1 });
    const mesh = new THREE.Mesh(geo, [roof, wall]);   // ExtrudeGeometry groups: 0 = caps (roof), 1 = sides (walls)
    mesh.castShadow = mesh.receiveShadow = true;
    mesh.userData = { building: b, real, use, colors: real };
    mesh.scale.y = 0.001;                              // grows in on load
    const edges = new THREE.LineSegments(new THREE.EdgesGeometry(geo, 30),
      new THREE.LineBasicMaterial({ color: 0x000000, transparent: true, opacity: schematic ? 0.6 : 0.12 }));
    mesh.add(edges);
    gBuildings.add(mesh);
    buildingMeshes.push(mesh);
    if (!b.name.startsWith("Unnamed")) {
      const l = label(tidy(b.name), "", 50 + Math.log10(1 + b.capacity) * 10);
      l.position.copy(v3(b.center[0], b.center[1], b.height + 2));
      gLabels.add(l);
    }
  }

  // ---------- trees (two instanced meshes: trunks + canopies) ----------
  const gTrees = layer("trees");
  {
    const rand = rng(42);
    const blocked = (p) =>
      campus.buildings.some((b) => Math.hypot(p[0] - b.center[0], p[1] - b.center[1]) < 120 && inPoly(p, b.footprint)) ||
      campus.zones.assembly_points.some((a) => Math.hypot(p[0] - a.center[0], p[1] - a.center[1]) < a.radius + 3) ||
      campus.areas.some((a) => a.kind === "sport" && inPoly(p, a.polygon));
    const spots = [];
    // Scatter inside lawns/gardens (~1 tree per 150 m²), leaving assembly lawns open.
    for (const a of campus.areas.filter((a) => a.kind === "green")) {
      const xs = a.polygon.map((p) => p[0]), ys = a.polygon.map((p) => p[1]);
      const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
      const n = Math.min(160, ((x1 - x0) * (y1 - y0)) / 150);
      for (let i = 0; i < n; i++) {
        const p = [x0 + rand() * (x1 - x0), y0 + rand() * (y1 - y0)];
        if (inPoly(p, a.polygon) && !blocked(p)) spots.push(p);
      }
    }
    // A line of trees just inside the campus wall.
    const ring = campus.boundary;
    for (let i = 0; i < ring.length; i++) {
      const [ax, ay] = ring[i], [bx, by] = ring[(i + 1) % ring.length];
      const len = Math.hypot(bx - ax, by - ay), nx = -(by - ay) / len, ny = (bx - ax) / len;
      for (let s = 6; s < len - 6; s += 9 + rand() * 4) {
        for (const side of [1, -1]) {
          const p = [ax + ((bx - ax) * s) / len + nx * 5 * side, ay + ((by - ay) * s) / len + ny * 5 * side];
          if (inPoly(p, ring) && !blocked(p)) { spots.push(p); break; }
        }
      }
    }
    const trunkGeo = new THREE.CylinderGeometry(0.18, 0.28, 1, 6).translate(0, 0.5, 0);
    const crownGeo = new THREE.IcosahedronGeometry(1, 1);
    const trunks = new THREE.InstancedMesh(trunkGeo, new THREE.MeshStandardMaterial({ color: 0x5a4632, roughness: 1 }), spots.length);
    const crowns = new THREE.InstancedMesh(crownGeo, new THREE.MeshStandardMaterial({ roughness: 0.9, flatShading: true }), spots.length);
    const m = new THREE.Matrix4(), q = new THREE.Quaternion(), c = new THREE.Color();
    spots.forEach(([x, y], i) => {
      const h = 3 + rand() * 3, s = 2.2 + rand() * 2.2;
      m.compose(v3(x, y), q, new THREE.Vector3(1, h, 1));
      trunks.setMatrixAt(i, m);
      q.setFromEuler(new THREE.Euler(0, rand() * 6, 0));
      m.compose(v3(x, y, h + s * 0.6), q, new THREE.Vector3(s, s * (0.8 + rand() * 0.3), s));
      crowns.setMatrixAt(i, m);
      crowns.setColorAt(i, c.setHSL(0.24 + rand() * 0.08, 0.45 + rand() * 0.2, 0.22 + rand() * 0.1));
    });
    trunks.castShadow = crowns.castShadow = true;
    crowns.receiveShadow = true;
    gTrees.add(trunks, crowns);
  }

  // Gates
  const gGates = layer("gates");
  for (const p of campus.points.filter((p) => p.kind === "gate")) {
    const big = p.main ? 1.6 : 1;
    const color = p.internal ? 0x8aa0c8 : 0x2fd3ad;
    const pillar = new THREE.Mesh(new THREE.CylinderGeometry(1.1 * big, 1.1 * big, 6 * big, 20),
      new THREE.MeshStandardMaterial({ color, emissive: color, emissiveIntensity: 0.6 }));
    pillar.position.copy(v3(p.xy[0], p.xy[1], 3 * big));
    const ring = new THREE.Mesh(new THREE.RingGeometry(4 * big, 5.2 * big, 40).rotateX(-Math.PI / 2),
      new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.55, depthWrite: false }));
    ring.position.copy(v3(p.xy[0], p.xy[1], 0.3));
    ring.userData.pulse = 0.35;
    const l = label(tidy(p.name), "gate", p.main ? 200 : p.internal ? 20 : 120);
    l.position.copy(v3(p.xy[0], p.xy[1], 8 * big));
    gGates.add(pillar, ring, l);
  }

  // Point venues (food court, TFC, clinic): floating markers
  const gVenues = layer("venues");
  for (const p of campus.points.filter((p) => p.kind !== "gate")) {
    const color = p.kind === "food" ? 0xffa928 : 0xff5c7c;
    const gem = new THREE.Mesh(new THREE.OctahedronGeometry(2.2),
      new THREE.MeshStandardMaterial({ color, emissive: color, emissiveIntensity: 0.6, roughness: 0.3 }));
    gem.position.copy(v3(p.xy[0], p.xy[1], 7));
    gem.userData.bob = p.xy[0];
    const l = label(p.name, "bus", 35);
    l.position.copy(v3(p.xy[0], p.xy[1], 11));
    gVenues.add(gem, l);
  }

  // Assumed zones: assembly points + bus bay
  const gZones = layer("zones");
  for (const ap of campus.zones.assembly_points) {
    const disc = flat([shapeOf(ap.polygon)], 0x3ddc84, 6, 0.16);
    disc.material.emissive = new THREE.Color(0x3ddc84); disc.material.emissiveIntensity = 0.4;
    disc.userData.pulse = 0.1;
    const l = label(ap.name, "ap", 90);
    l.position.copy(v3(ap.center[0], ap.center[1], 3));
    gZones.add(disc, outline(ap.polygon, 0x6cf0a0, 0.5, 0.9), l);
  }
  if (campus.zones.bus_bay) {
    const bb = campus.zones.bus_bay;
    gZones.add(flat([shapeOf(bb.polygon)], 0xffb547, 6, 0.35), outline(bb.polygon, 0xffb547, 0.5, 0.9));
    const c = bb.polygon.reduce((s, [x, y]) => [s[0] + x / bb.polygon.length, s[1] + y / bb.polygon.length], [0, 0]);
    const l = label(tidy(bb.name), "bus", 80);
    l.position.copy(v3(c[0], c[1], 3));
    gZones.add(l);
  }

  // ---------- sun / time of day ----------
  const fogDay = new THREE.Color(0xc3cfdb), fogDusk = new THREE.Color(0x8a6f66), fogNight = new THREE.Color(0x0b1020);
  function setSunHour(h) {
    // Bengaluru ~13°N: sun rises east ~06:15, passes slightly south of zenith, sets west ~18:00.
    const t = (h - 6.2) / 11.8;                                   // 0 = sunrise .. 1 = sunset
    const elevSin = Math.sin(Math.PI * t);                        // < 0 at night
    const el = elevSin * THREE.MathUtils.degToRad(78);
    const az = THREE.MathUtils.degToRad(90 + 180 * THREE.MathUtils.clamp(t, 0, 1));
    const dir = new THREE.Vector3(Math.cos(el) * Math.sin(az), Math.sin(el), -Math.cos(el) * Math.cos(az));
    sky.material.uniforms.sunPosition.value.copy(dir);
    sun.position.copy(dir).multiplyScalar(1000);
    if (sun.position.y < 40) sun.position.y = 40;
    const day = THREE.MathUtils.clamp(elevSin * 2.2, 0, 1);       // 0 = dusk/night, 1 = full day
    const dusk = THREE.MathUtils.clamp(1 - Math.abs(elevSin) * 4, 0, 1);
    sun.intensity = 0.05 + 2.6 * day;
    sun.color.setHSL(0.08, 0.8 - 0.5 * day, 0.55 + 0.35 * day);
    hemi.intensity = 0.55 + 0.45 * THREE.MathUtils.clamp(elevSin * 3 + 0.4, 0, 1);   // moonlit floor at night
    hemi.color.setHSL(0.6, 0.35 - 0.2 * day, 0.75);
    fog.color.copy(elevSin < 0 ? fogNight : fogDay).lerp(fogDusk, dusk * 0.6);
    if (elevSin < 0) fog.color.lerp(fogNight, Math.min(1, -elevSin * 6));
    renderer.toneMappingExposure = 0.75 + 0.1 * day;
    const lit = THREE.MathUtils.clamp(1 - day * 1.6, 0, 1);       // windows light up at dusk
    for (const m of buildingMeshes) m.material[1].emissiveIntensity = 1.4 * lit;
  }

  // ---------- building colour mode ----------
  let colorMode = "real";
  function setColorMode(mode) {
    colorMode = mode;
    for (const m of buildingMeshes) {
      m.userData.colors = mode === "use" ? { wall: m.userData.use.clone().multiplyScalar(0.8), roof: m.userData.use }
                                         : m.userData.real;
      highlight(m, m === hovered || m === selected);
    }
  }

  // ---------- camera handling ----------
  let fly = null;   // active camera animation
  function flyTo(pos, target, ms = 1400) {
    fly = { p0: persp.position.clone(), t0: controls3d.target.clone(), p1: pos, t1: target, start: performance.now(), ms };
  }
  function focusBuilding(b) {
    if (camera === ortho) {
      controlsTop.target.copy(v3(b.center[0], b.center[1]));
      ortho.position.set(b.center[0], 2000, -b.center[1]);
      ortho.zoom = 3; ortho.updateProjectionMatrix();
      return;
    }
    const t = v3(b.center[0], b.center[1], b.height * 0.4);
    const d = 70 + Math.sqrt(b.area_m2) * 1.6 + b.height;
    const dir = persp.position.clone().sub(controls3d.target).setY(0).normalize();
    flyTo(t.clone().add(dir.multiplyScalar(d)).setY(t.y + d * 0.75), t);
  }
  function focusPoint(x, y, d = 140) {
    if (camera === ortho) {
      controlsTop.target.copy(v3(x, y));
      ortho.position.set(x, 2000, -y);
      ortho.zoom = 3; ortho.updateProjectionMatrix();
      return;
    }
    const t = v3(x, y);
    const dir = persp.position.clone().sub(controls3d.target).setY(0).normalize();
    flyTo(t.clone().add(dir.multiplyScalar(d)).setY(d * 0.8), t);
  }
  const resetView = () => (camera === ortho ? setTopDown(true) : flyTo(HOME.pos.clone(), HOME.target.clone()));

  function setTopDown(on) {
    camera = on ? ortho : persp;
    controls3d.enabled = !on; controlsTop.enabled = on;
    controls = on ? controlsTop : controls3d;
    scene.fog = on ? null : fog;                       // haze only makes sense at eye level
    if (on) {
      ortho.position.set(0, 2000, -10); controlsTop.target.set(0, 0, -10);
      ortho.zoom = 1; resize();
    }
  }

  function resize() {
    const w = innerWidth, h = innerHeight, half = 300;  // top-down shows ~600 m vertically
    persp.aspect = w / h; persp.updateProjectionMatrix();
    Object.assign(ortho, { left: -half * w / h, right: half * w / h, top: half, bottom: -half });
    ortho.updateProjectionMatrix();
    renderer.setSize(w, h); labelRenderer.setSize(w, h);
  }
  addEventListener("resize", resize);
  resize();

  // ---------- picking ----------
  const ray = new THREE.Raycaster(), ndc = new THREE.Vector2(), plane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);
  let hovered = null, selected = null;
  function pick(ev) {
    ndc.set((ev.clientX / innerWidth) * 2 - 1, -(ev.clientY / innerHeight) * 2 + 1);
    ray.setFromCamera(ndc, camera);
    const hit = gBuildings.visible ? ray.intersectObjects(buildingMeshes, false)[0] : null;
    const g = ray.ray.intersectPlane(plane, new THREE.Vector3());
    return { building: hit?.object ?? null, ground: g ? { x: g.x, y: -g.z } : null };
  }
  function highlight(mesh, on) {
    if (!mesh) return;
    const f = on ? 1.3 : 1, c = mesh.userData.colors;
    mesh.material[0].color.copy(c.roof).multiplyScalar(f);
    mesh.material[1].color.copy(c.wall).multiplyScalar(f);
  }
  function setHovered(mesh) {
    if (mesh === hovered) return;
    if (hovered && hovered !== selected) highlight(hovered, false);
    hovered = mesh;
    highlight(hovered, true);
    renderer.domElement.style.cursor = mesh ? "pointer" : "";
  }
  function setSelected(mesh) {
    if (selected && selected !== hovered) highlight(selected, false);
    selected = mesh;
    highlight(selected, true);
  }

  // ---------- render loop ----------
  const clock = new THREE.Clock();
  const ease = (t) => 1 - Math.pow(1 - t, 3);
  const frameHooks = [];
  let growT = 0, frame = 0;
  persp.lookAt(HOME.target);
  flyTo(HOME.pos.clone(), HOME.target.clone(), 2600);

  renderer.setAnimationLoop(() => {
    const dt = Math.min(clock.getDelta(), 0.1), t = clock.elapsedTime;
    if (growT < 1) {                                   // buildings rise in, staggered
      growT = Math.min(1, t / 1.8);                    // wall-clock based, so slow frames still finish
      buildingMeshes.forEach((m, i) => (m.scale.y = Math.max(0.001, ease(THREE.MathUtils.clamp(growT * 1.6 - i * 0.04, 0, 1)))));
    }
    if (fly) {
      const k = ease(Math.min(1, (performance.now() - fly.start) / fly.ms));
      persp.position.lerpVectors(fly.p0, fly.p1, k);
      controls3d.target.lerpVectors(fly.t0, fly.t1, k);
      if (k >= 1) fly = null;
    }
    for (const o of gZones.children.concat(gGates.children)) {
      if (o.userData.pulse !== undefined) o.material.opacity = o.userData.pulse + 0.12 * (1 + Math.sin(t * 2.2));
    }
    for (const o of gVenues.children) {
      if (o.userData.bob !== undefined) { o.rotation.y = t + o.userData.bob; o.position.y = 7 + Math.sin(t * 1.6 + o.userData.bob) * 0.6; }
    }
    // how much to enlarge people so they stay visible when zoomed out
    const agentScale = camera === ortho ? THREE.MathUtils.clamp(3 / ortho.zoom, 1, 3)
      : THREE.MathUtils.clamp(persp.position.distanceTo(controls3d.target) / 280, 1, 3.5);
    for (const hook of frameHooks) hook(dt, agentScale);
    controls.update();
    renderer.render(scene, camera);
    labelRenderer.render(scene, camera);
    if (++frame % 6 === 0) declutter();
  });

  return {
    scene, layers, pick, setHovered, setSelected, focusBuilding, focusPoint, resetView, setTopDown,
    setSunHour, setColorMode, buildingMeshes,
    setAutoRotate: (on) => (controls3d.autoRotate = on),
    onFrame: (fn) => frameHooks.push(fn),
  };
}
