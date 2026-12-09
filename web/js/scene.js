// Three.js scene for the campus: ground, roads, areas, buildings, gates, zones.
// Coordinates: campus.json uses x = east, y = north (metres).
// In Three.js we map that to (x, height, -y) so north points to -Z.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { CSS2DRenderer, CSS2DObject } from "three/addons/renderers/CSS2DRenderer.js";
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js";

export const TYPE_COLORS = {
  academic: "#7c9cff", library: "#b18cff", admin: "#5ec8ff", canteen: "#ffb547",
  hostel: "#ff7aa8", staff_housing: "#f28b6b", utility: "#6b7488", other: "#9aa5bd",
};
const AREA_COLORS = { green: 0x1b3a2b, sport: 0x1f4a37, parking: 0x232a3a, construction: 0x2a2620, farmland: 0x18261b };

// ---------- small geometry helpers ----------
const v3 = (x, y, h = 0) => new THREE.Vector3(x, h, -y);

function shapeOf(ring, holes = []) {
  const s = new THREE.Shape(ring.map(([x, y]) => new THREE.Vector2(x, y)));
  for (const h of holes) s.holes.push(new THREE.Path(h.map(([x, y]) => new THREE.Vector2(x, y))));
  return s;
}

/** Flat filled polygons lying on the ground at height h (one draw call). */
function flat(shapes, color, h, opacity = 1) {
  const geo = new THREE.ShapeGeometry(shapes).rotateX(-Math.PI / 2);
  const mat = new THREE.MeshStandardMaterial({
    color, roughness: 0.95, metalness: 0, transparent: opacity < 1, opacity,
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

const allLabels = [];   // [{obj, priority}] used for decluttering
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

/** Canvas texture of lit windows: one cell = 4 m wide x 3.5 m (one storey) tall. */
function windowTexture() {
  const c = document.createElement("canvas");
  c.width = 64; c.height = 64;
  const g = c.getContext("2d");
  g.fillStyle = "#000"; g.fillRect(0, 0, 64, 64);
  g.fillStyle = "#ffd59a"; g.fillRect(10, 18, 44, 26);
  const t = new THREE.CanvasTexture(c);
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.repeat.set(1 / 4, 1 / 3.5);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

// ---------- the scene ----------
export function createCampusScene(container, campus) {
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.setSize(innerWidth, innerHeight);
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.05;
  container.appendChild(renderer.domElement);

  const labelRenderer = new CSS2DRenderer();
  labelRenderer.setSize(innerWidth, innerHeight);
  Object.assign(labelRenderer.domElement.style, { position: "absolute", inset: "0", pointerEvents: "none" });
  container.appendChild(labelRenderer.domElement);

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x070a12);
  scene.fog = new THREE.Fog(0x070a12, 700, 1700);

  // Cameras: perspective (3D) and orthographic (top-down, north up).
  const persp = new THREE.PerspectiveCamera(42, innerWidth / innerHeight, 1, 5000);
  const ortho = new THREE.OrthographicCamera(-1, 1, 1, -1, 1, 3000);
  ortho.up.set(0, 0, -1);
  const HOME = { pos: new THREE.Vector3(330, 300, 430), target: new THREE.Vector3(0, 0, -10) };
  persp.position.set(700, 900, 1100);

  const controls3d = new OrbitControls(persp, renderer.domElement);
  Object.assign(controls3d, { enableDamping: true, dampingFactor: 0.08, maxPolarAngle: Math.PI * 0.47,
    minDistance: 40, maxDistance: 1400, autoRotateSpeed: 0.6 });
  controls3d.target.copy(HOME.target);
  const controlsTop = new OrbitControls(ortho, renderer.domElement);
  Object.assign(controlsTop, { enableRotate: false, enableDamping: true, screenSpacePanning: true, minZoom: 0.5, maxZoom: 12 });
  controlsTop.enabled = false;

  let camera = persp, controls = controls3d;

  // Lights
  const hemi = new THREE.HemisphereLight(0xbfd4ff, 0x141a26, 0.9);
  const sun = new THREE.DirectionalLight(0xfff1dc, 2.2);
  sun.castShadow = true;
  sun.shadow.mapSize.set(4096, 4096);
  Object.assign(sun.shadow.camera, { left: -450, right: 450, top: 450, bottom: -450, near: 10, far: 2000 });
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

  // Ground + faint grid
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(6000, 6000).rotateX(-Math.PI / 2),
    new THREE.MeshStandardMaterial({ color: 0x0c111c, roughness: 1 }));
  ground.receiveShadow = true;
  scene.add(ground);
  const grid = new THREE.GridHelper(3000, 120, 0x1a2234, 0x121827);
  grid.position.y = 0.01;
  grid.material.transparent = true; grid.material.opacity = 0.5;
  scene.add(grid);

  // Campus boundary: soft fill + glowing outline
  const gCampus = layer("boundary");
  gCampus.add(flat([shapeOf(campus.boundary)], 0x111827, 1));
  gCampus.add(outline(campus.boundary, 0x7c9cff, 0.4, 0.9));
  gCampus.add(outline(campus.boundary, 0x4fe3c1, 0.6, 0.25));

  // Ground areas (parks, pitches, parking...)
  const gAreas = layer("green");
  const byKind = {};
  for (const a of campus.areas) (byKind[a.kind] ??= []).push(shapeOf(a.polygon));
  for (const [kind, shapes] of Object.entries(byKind)) gAreas.add(flat(shapes, AREA_COLORS[kind] ?? 0x222222, 2));

  // Roads and footpaths
  const gRoads = layer("roads");
  const roadShapes = (k) => campus.roads[k].map((p) => shapeOf(p.outer, p.holes));
  gRoads.add(flat(roadShapes("road"), 0x1f2738, 3));
  gRoads.add(flat(roadShapes("path"), 0x2c364b, 4));

  // Context buildings around campus (merged into one mesh)
  const gContext = layer("context");
  if (campus.context_buildings.length) {
    const geo = mergeGeometries(campus.context_buildings.map((b) =>
      new THREE.ExtrudeGeometry(shapeOf(b.footprint), { depth: b.height, bevelEnabled: false }).rotateX(-Math.PI / 2)));
    const m = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ color: 0x1a2030, roughness: 0.9 }));
    m.castShadow = m.receiveShadow = true;
    gContext.add(m, new THREE.LineSegments(new THREE.EdgesGeometry(geo, 30),
      new THREE.LineBasicMaterial({ color: 0x3a4560, transparent: true, opacity: 0.35 })));
  }

  // Campus buildings: one mesh each so they can be picked
  const gBuildings = layer("buildings");
  const gLabels = layer("labels");
  const winTex = windowTexture();
  const buildingMeshes = [];
  for (const b of campus.buildings) {
    const geo = new THREE.ExtrudeGeometry(shapeOf(b.footprint), { depth: b.height, bevelEnabled: false }).rotateX(-Math.PI / 2);
    const base = new THREE.Color(TYPE_COLORS[b.type] ?? TYPE_COLORS.other);
    const schematic = b.source === "schematic";
    const roof = new THREE.MeshStandardMaterial({ color: base.clone().multiplyScalar(1.1), roughness: 0.6, metalness: 0.1,
      transparent: schematic, opacity: schematic ? 0.5 : 1 });
    const wall = new THREE.MeshStandardMaterial({ color: base.clone().multiplyScalar(0.55), roughness: 0.55, metalness: 0.15,
      emissive: 0xffc57a, emissiveMap: winTex, emissiveIntensity: 0, transparent: schematic, opacity: schematic ? 0.5 : 1 });
    const mesh = new THREE.Mesh(geo, [roof, wall]);   // ExtrudeGeometry groups: 0 = caps, 1 = sides
    mesh.castShadow = mesh.receiveShadow = true;
    mesh.userData = { building: b, base };
    mesh.scale.y = 0.001;                              // grows in on load
    mesh.add(new THREE.LineSegments(new THREE.EdgesGeometry(geo, 30),
      new THREE.LineBasicMaterial({ color: 0xffffff, transparent: true, opacity: schematic ? 0.6 : 0.16 })));
    gBuildings.add(mesh);
    buildingMeshes.push(mesh);
    if (!b.name.startsWith("Unnamed")) {
      const l = label(tidy(b.name), "", 50 + Math.log10(1 + b.capacity) * 10);
      l.position.copy(v3(b.center[0], b.center[1], b.height + 2));
      gLabels.add(l);
    }
  }

  // Gates
  const gGates = layer("gates");
  for (const p of campus.points.filter((p) => p.kind === "gate")) {
    const big = p.main ? 1.6 : 1;
    const color = p.internal ? 0x8aa0c8 : 0x4fe3c1;
    const pillar = new THREE.Mesh(new THREE.CylinderGeometry(1.2 * big, 1.2 * big, 7 * big, 20),
      new THREE.MeshStandardMaterial({ color, emissive: color, emissiveIntensity: 0.9 }));
    pillar.position.copy(v3(p.xy[0], p.xy[1], 3.5 * big));
    const ring = new THREE.Mesh(new THREE.RingGeometry(4 * big, 5.2 * big, 40).rotateX(-Math.PI / 2),
      new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.55 }));
    ring.position.copy(v3(p.xy[0], p.xy[1], 0.3));
    ring.userData.pulse = true;
    const l = label(tidy(p.name), "gate", p.main ? 200 : p.internal ? 20 : 120);
    l.position.copy(v3(p.xy[0], p.xy[1], 9 * big));
    gGates.add(pillar, ring, l);
  }

  // Point venues (food court, TFC, clinic): floating gems
  const gVenues = layer("venues");
  for (const p of campus.points.filter((p) => p.kind !== "gate")) {
    const color = p.kind === "food" ? 0xffb547 : 0xff6b8a;
    const gem = new THREE.Mesh(new THREE.OctahedronGeometry(2.6),
      new THREE.MeshStandardMaterial({ color, emissive: color, emissiveIntensity: 0.7, roughness: 0.3 }));
    gem.position.copy(v3(p.xy[0], p.xy[1], 6));
    gem.userData.bob = Math.random() * 6;
    const l = label(p.name, "bus", 35);
    l.position.copy(v3(p.xy[0], p.xy[1], 11));
    gVenues.add(gem, l);
  }

  // Assumed zones: assembly points + bus bay
  const gZones = layer("zones");
  for (const ap of campus.zones.assembly_points) {
    const disc = flat([shapeOf(ap.polygon)], 0x3ddc84, 6, 0.16);
    disc.material.emissive = new THREE.Color(0x3ddc84); disc.material.emissiveIntensity = 0.4;
    disc.userData.pulse = true;
    const l = label(ap.name, "ap", 90);
    l.position.copy(v3(ap.center[0], ap.center[1], 3));
    gZones.add(disc, outline(ap.polygon, 0x6cf0a0, 0.5, 0.8), l);
  }
  if (campus.zones.bus_bay) {
    const bb = campus.zones.bus_bay;
    gZones.add(flat([shapeOf(bb.polygon)], 0xffb547, 6, 0.3), outline(bb.polygon, 0xffb547, 0.5, 0.9));
    const c = bb.polygon.reduce((s, [x, y]) => [s[0] + x / bb.polygon.length, s[1] + y / bb.polygon.length], [0, 0]);
    const l = label(tidy(bb.name), "bus", 80);
    l.position.copy(v3(c[0], c[1], 3));
    gZones.add(l);
  }

  // ---------- sun / time of day ----------
  function setSunHour(h) {
    // Bengaluru ~13°N: sun rises in the east, passes slightly south of zenith, sets west.
    const t = (h - 6) / 12;                                    // 0 at sunrise .. 1 at sunset
    const el = Math.max(0.04, Math.sin(Math.PI * t)) * THREE.MathUtils.degToRad(78);
    const az = THREE.MathUtils.degToRad(90 + 180 * t);         // clockwise from north
    sun.position.set(Math.cos(el) * Math.sin(az), Math.sin(el), -Math.cos(el) * Math.cos(az)).multiplyScalar(900);
    const day = Math.min(1, Math.sin(Math.PI * t) * 1.6);      // 0 = dusk, 1 = full day
    sun.intensity = 0.4 + 2.0 * day;
    sun.color.setHSL(0.08, 0.9 - 0.6 * day, 0.6 + 0.3 * day);
    hemi.intensity = 0.45 + 0.55 * day;
    for (const m of buildingMeshes) m.material[1].emissiveIntensity = 0.9 * (1 - day);
  }

  // ---------- camera handling ----------
  let fly = null;   // active camera animation
  function flyTo(pos, target, ms = 1400) {
    fly = { p0: persp.position.clone(), t0: controls3d.target.clone(), p1: pos, t1: target, start: performance.now(), ms };
  }
  function focusBuilding(b) {
    if (camera === ortho) {
      controlsTop.target.copy(v3(b.center[0], b.center[1]));
      ortho.position.set(b.center[0], 1000, -b.center[1]);
      ortho.zoom = 3; ortho.updateProjectionMatrix();
      return;
    }
    const t = v3(b.center[0], b.center[1], b.height * 0.4);
    const d = 70 + Math.sqrt(b.area_m2) * 1.6 + b.height;
    const dir = persp.position.clone().sub(controls3d.target).setY(0).normalize();
    flyTo(t.clone().add(dir.multiplyScalar(d)).setY(t.y + d * 0.75), t);
  }
  const resetView = () => (camera === ortho ? setTopDown(true) : flyTo(HOME.pos.clone(), HOME.target.clone()));

  function setTopDown(on) {
    camera = on ? ortho : persp;
    controls3d.enabled = !on; controlsTop.enabled = on;
    controls = on ? controlsTop : controls3d;
    if (on) {
      ortho.position.set(0, 1000, -10); controlsTop.target.set(0, 0, -10);
      ortho.zoom = 1; resize();
    }
    sun.castShadow = !on;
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
    const f = on ? 1.35 : 1;
    mesh.material[0].color.copy(mesh.userData.base).multiplyScalar(1.1 * f);
    mesh.material[1].color.copy(mesh.userData.base).multiplyScalar(0.55 * f);
  }
  function setHovered(mesh) {
    if (mesh === hovered) return;
    if (hovered !== selected) highlight(hovered, false);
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
  let growT = 0, frame = 0;
  persp.lookAt(HOME.target);
  flyTo(HOME.pos.clone(), HOME.target.clone(), 2600);

  renderer.setAnimationLoop(() => {
    const dt = clock.getDelta(), t = clock.elapsedTime;
    if (growT < 1) {                                   // buildings rise in, staggered
      growT = Math.min(1, growT + dt / 1.8);
      buildingMeshes.forEach((m, i) => (m.scale.y = Math.max(0.001, ease(THREE.MathUtils.clamp(growT * 1.6 - i * 0.04, 0, 1)))));
    }
    if (fly) {
      const k = ease(Math.min(1, (performance.now() - fly.start) / fly.ms));
      persp.position.lerpVectors(fly.p0, fly.p1, k);
      controls3d.target.lerpVectors(fly.t0, fly.t1, k);
      if (k >= 1) fly = null;
    }
    scene.traverse((o) => {                             // gentle ambient motion
      if (o.userData.pulse && o.material) o.material.opacity = (o.geometry.type === "RingGeometry" ? 0.35 : 0.12) + 0.12 * (1 + Math.sin(t * 2.2));
      if (o.userData.bob !== undefined) { o.rotation.y = t + o.userData.bob; o.position.y = 6 + Math.sin(t * 1.6 + o.userData.bob) * 0.8; }
    });
    controls.update();
    renderer.render(scene, camera);
    labelRenderer.render(scene, camera);
    if (++frame % 6 === 0) declutter();
  });

  return { layers, pick, setHovered, setSelected, focusBuilding, resetView, setTopDown, setSunHour,
    setAutoRotate: (on) => (controls3d.autoRotate = on), buildingMeshes };
}
