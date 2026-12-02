// 3D view of a radial low-voltage network. The scene draws what the app tells it to;
// it holds no engineering logic. Positions are metres east (x) and north (y) of the substation.

import { t } from './gf-i18n.js';
const THREE_URL = './vendor/three.module.js';
const HOUSE = { w: 15, d: 11, h: 7 };          // drawn larger than real buildings so they stay visible
const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
const easeInOut = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
const LED = { ok: 0x3DE0BE, check: 0xF5B454, bad: 0xFF7A6B, muted: 0x6b7c80 };
const UPGRADE = 1.3;                            // a larger transformer is drawn this much bigger

export async function createScene(host, topo, handlers = {}) {
  const T = await import(THREE_URL);
  const renderer = new T.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  host.prepend(renderer.domElement);
  const scene = new T.Scene();
  const camera = new T.OrthographicCamera(-1, 1, 1, -1, -4000, 4000);
  scene.add(new T.HemisphereLight(0xd4e6e2, 0x0a0e0f, 0.9));
  const sun = new T.DirectionalLight(0xffffff, 1.4); sun.position.set(300, 800, 500); scene.add(sun);

  const P = (b) => new T.Vector3(b.x, 0, -b.y);
  const byId = new Map(topo.buses.map((b, i) => [b.id, { ...b, i, p: P(b) }]));
  const homes = topo.buses.filter((b) => b.kind === 'home');
  const xs = topo.buses.map((b) => b.x), ys = topo.buses.map((b) => -b.y);
  const bounds = { x0: Math.min(...xs), x1: Math.max(...xs), z0: Math.min(...ys), z1: Math.max(...ys) };
  const cx = (bounds.x0 + bounds.x1) / 2, cz = (bounds.z0 + bounds.z1) / 2;
  const span = Math.max(80, bounds.x1 - bounds.x0, bounds.z1 - bounds.z0);

  // ground
  const ground = new T.Mesh(new T.PlaneGeometry(span * 3, span * 3), new T.MeshStandardMaterial({ color: 0x0c1214, roughness: 1 }));
  ground.rotation.x = -Math.PI / 2; ground.position.set(cx, -0.5, cz); scene.add(ground);
  const grid = new T.GridHelper(span * 3, Math.round(span * 3 / 50), 0x162024, 0x111a1d);
  grid.position.set(cx, -0.4, cz); scene.add(grid);

  const mat4 = new T.Matrix4(), q = new T.Quaternion(), s3 = new T.Vector3(), up = new T.Vector3(0, 1, 0), col = new T.Color();

  // cables: one instance per line, laid on the ground
  const cableGeo = new T.BoxGeometry(1, 0.8, 2.6);
  const cables = new T.InstancedMesh(cableGeo, new T.MeshBasicMaterial({ color: 0xffffff }), topo.lines.length);
  const segs = topo.lines.map((l, i) => {
    const a = byId.get(l.from).p, b = byId.get(l.to).p;
    const len = Math.max(0.1, a.distanceTo(b)), ang = Math.atan2(-(b.z - a.z), b.x - a.x);
    q.setFromAxisAngle(up, ang); s3.set(len, 1, 1);
    mat4.compose(new T.Vector3((a.x + b.x) / 2, 0.4, (a.z + b.z) / 2), q, s3);
    cables.setMatrixAt(i, mat4); cables.setColorAt(i, col.set(0x1f4f47));
    return { a, b, len, ang, speed: 0, dir: 1, phase: (i * 0.137) % 1, n: Math.min(4, Math.max(1, Math.round(len / 45))) };
  });
  scene.add(cables);

  // current pulses travelling along the cables
  const pulseCount = segs.reduce((n, s) => n + s.n, 0);
  const pulses = new T.InstancedMesh(new T.BoxGeometry(4.2, 1.2, 3.2), new T.MeshBasicMaterial({ color: 0xffffff }), pulseCount);
  pulses.frustumCulled = false; scene.add(pulses);
  const pulseColor = segs.map(() => 0x3DE0BE);

  // homes: body, roof cap (status colour), capacity pillar
  const body = new T.InstancedMesh(new T.BoxGeometry(HOUSE.w, HOUSE.h, HOUSE.d), new T.MeshStandardMaterial({ color: 0xffffff, roughness: 0.9 }), homes.length);
  const roof = new T.InstancedMesh(new T.BoxGeometry(HOUSE.w * 0.92, 1.2, HOUSE.d * 0.92), new T.MeshBasicMaterial({ color: 0xffffff }), homes.length);
  const pillar = new T.InstancedMesh(new T.BoxGeometry(6, 1, 6), new T.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.9 }), homes.length);
  homes.forEach((h, k) => {
    const p = byId.get(h.id).p;
    mat4.makeTranslation(p.x, HOUSE.h / 2, p.z); body.setMatrixAt(k, mat4); body.setColorAt(k, col.set(0x2a3438));
    mat4.makeTranslation(p.x, HOUSE.h + 0.6, p.z); roof.setMatrixAt(k, mat4); roof.setColorAt(k, col.set(0x3a474c));
    mat4.makeScale(0, 0, 0); pillar.setMatrixAt(k, mat4); pillar.setColorAt(k, col.set(0x3DE0BE));
  });
  // instance matrices change after creation, so the cached bounds would cull them
  [body, roof, pillar].forEach((m) => { m.frustumCulled = false; scene.add(m); });
  const homeIndex = new Map(homes.map((h, k) => [h.id, k]));

  // substation and cable joints
  const station = byId.get(topo.station.lv_bus).p;
  const st = new T.Mesh(new T.BoxGeometry(26, 14, 20), new T.MeshStandardMaterial({ color: 0x33403f, roughness: 0.8 }));
  st.position.set(station.x, 7, station.z); scene.add(st);
  const stTop = new T.Mesh(new T.BoxGeometry(27, 1, 21), new T.MeshBasicMaterial({ color: 0x3DE0BE }));
  stTop.position.set(station.x, 14.5, station.z); scene.add(stTop);
  for (const b of topo.buses.filter((b) => b.kind === 'junction')) {
    const j = new T.Mesh(new T.CylinderGeometry(3, 3, 1.6, 12), new T.MeshBasicMaterial({ color: 0x3a474c }));
    j.position.copy(byId.get(b.id).p).setY(0.8); scene.add(j);
  }

  // selection ring and request beacon
  const ring = new T.Mesh(new T.RingGeometry(14, 16.5, 48), new T.MeshBasicMaterial({ color: 0xe4ecea, transparent: true, side: T.DoubleSide }));
  ring.rotation.x = -Math.PI / 2; ring.position.y = 0.6; ring.visible = false; scene.add(ring);
  const beacon = new T.Mesh(new T.BoxGeometry(2.2, 34, 2.2), new T.MeshBasicMaterial({ color: 0xF5B454 }));
  beacon.visible = false; scene.add(beacon);

  // devices on and beside the homes: one instance slot per home and kind, geometry built once (the village stays
  // smooth and repaints allocate nothing). Existing = neutral; requested = status colour on the outline or the light.
  const inst = (geo, mat, white = false) => {
    const m = new T.InstancedMesh(geo, mat, Math.max(1, homes.length)); m.frustumCulled = false; m.count = 0;
    if (white) for (let k = 0; k < homes.length; k++) m.setColorAt(k, col.set(0xffffff));   // colour slot exists before the first render
    scene.add(m); return m;
  };
  const dev = {
    rim: inst(new T.BoxGeometry(HOUSE.w * 0.86, 1, HOUSE.d * 0.82), new T.MeshBasicMaterial({ color: 0xffffff }), true),
    panel: inst(new T.BoxGeometry(HOUSE.w * 0.64, 0.6, HOUSE.d * 0.56), new T.MeshStandardMaterial({ color: 0x1d3f8f, roughness: 0.35, metalness: 0.2 })),
    post: inst(new T.BoxGeometry(2.4, 6, 1.6), new T.MeshStandardMaterial({ color: 0x55666b, roughness: 0.6 })),
    led: inst(new T.BoxGeometry(2.8, 1.6, 2), new T.MeshBasicMaterial({ color: 0xffffff }), true),
    hp: inst(new T.BoxGeometry(4.8, 4.2, 3.4), new T.MeshStandardMaterial({ color: 0xb9c6ca, roughness: 0.7 })),
    fan: inst(new T.CylinderGeometry(1.5, 1.5, 0.5, 16), new T.MeshBasicMaterial({ color: 0x2a3438 })),
    bat: inst(new T.BoxGeometry(2.4, 3.6, 1.6), new T.MeshStandardMaterial({ color: 0x8FB4FF, roughness: 0.5 })),
  };
  // decision markers above a home: the shape says the state, the colour repeats it (never colour alone)
  const shape = (pts) => { const sh = new T.Shape(); pts.forEach(([x, y], i) => (i ? sh.lineTo(x, y) : sh.moveTo(x, y))); return new T.ShapeGeometry(sh); };
  const L4 = 4, W1 = 1.3;
  const markGeo = {
    tick: shape([[-5, 0.2], [-1.6, -3.2], [5, 3.4], [3.6, 4.8], [-1.6, -0.4], [-3.6, -1.4]]),
    tri: shape([[0, 4.6], [4.8, -3.6], [-4.8, -3.6]]),
    ring: new T.RingGeometry(2.4, 4.4, 28),
    cross: shape([[0, W1], [L4 - W1, L4], [L4, L4 - W1], [W1, 0], [L4, -L4 + W1], [L4 - W1, -L4], [0, -W1], [-L4 + W1, -L4], [-L4, -L4 + W1], [-W1, 0], [-L4, L4 - W1], [-L4 + W1, L4]]),
  };
  const marks = Object.fromEntries(Object.entries(markGeo).map(([k, g]) => [k, inst(g, new T.MeshBasicMaterial({ color: 0xffffff, side: T.DoubleSide }), true)]));
  let markList = [];
  const homeP = (bus) => { const b = byId.get(bus); return b && b.kind === 'home' ? b.p : null; };
  function put(m, x, y, z, rotY = 0) { q.setFromAxisAngle(up, rotY); mat4.compose(v.set(x, y, z), q, s3.set(1, 1, 1)); m.setMatrixAt(m.count++, mat4); }
  function paintDevices(d = {}, markers = []) {
    Object.values(dev).forEach((m) => { m.count = 0; });
    let pvReq = 0, evReq = 0;
    for (const o of d.pv || []) {
      const p = homeP(o.bus); if (!p) continue;
      if (o.tone) { dev.rim.setColorAt(dev.rim.count, col.set(LED[o.tone] ?? LED.check)); put(dev.rim, p.x, HOUSE.h + 1.7, p.z); pvReq++; }
      put(dev.panel, p.x, HOUSE.h + 2.4, p.z);
    }
    for (const o of d.ev || []) {
      const p = homeP(o.bus); if (!p) continue;
      const x = p.x - HOUSE.w / 2 - 4, z = p.z + HOUSE.d / 2 + 1;   // beside the front corner of the home
      dev.led.setColorAt(dev.led.count, col.set(o.tone ? LED[o.tone] ?? LED.check : 0xc9d3d5));
      put(dev.post, x, 3, z); put(dev.led, x, 6.8, z);
      if (o.tone) evReq++;
    }
    for (const o of d.hp || []) {
      const p = homeP(o.bus); if (!p) continue;
      const x = p.x + HOUSE.w / 2 + 3.6, z = p.z - HOUSE.d / 2 + 2.2;   // beside the back corner
      put(dev.hp, x, 2.1, z);
      q.setFromAxisAngle(new T.Vector3(1, 0, 0), Math.PI / 2); mat4.compose(v.set(x, 2.3, z + 1.8), q, s3.set(1, 1, 1)); dev.fan.setMatrixAt(dev.fan.count++, mat4);
    }
    for (const o of d.bat || []) {
      const p = homeP(o.bus); if (!p) continue;
      put(dev.bat, p.x + HOUSE.w / 2 + 2, 1.8, p.z + HOUSE.d / 2 - 1.2);
    }
    Object.values(marks).forEach((m) => { m.count = 0; });
    markList = markers.filter((o) => marks[o.shape] && homeP(o.bus)).map((o) => {
      const m = marks[o.shape]; m.setColorAt(m.count, col.set(o.tone === 'muted' ? LED.muted : LED[o.tone] ?? LED.check)); m.count++;
      return { m, p: homeP(o.bus) };
    });
    lastMarkHalf = -1;   // place them on the next frame
    for (const m of [...Object.values(dev), ...Object.values(marks)]) { m.instanceMatrix.needsUpdate = true; if (m.instanceColor) m.instanceColor.needsUpdate = true; }
    Object.assign(host.dataset, { pv: dev.panel.count, pvRequested: pvReq, chargers: dev.post.count, chargersRequested: evReq, heatPumps: dev.hp.count, batteries: dev.bat.count, markers: markList.length });
  }
  // markers face the camera and keep a readable size when zoomed out
  let lastMarkHalf = -1, lastMarkAz = 0;
  function placeMarks() {
    if (!markList.length || (lastMarkHalf === view.half && lastMarkAz === view.az)) return;
    lastMarkHalf = view.half; lastMarkAz = view.az;
    const k = Math.max(1, view.half / 160), n = {};
    for (const o of markList) {
      const i = n[o.m.uuid] = (n[o.m.uuid] ?? -1) + 1;
      mat4.compose(v.set(o.p.x, HOUSE.h + 6 + 5 * k, o.p.z), camera.quaternion, s3.setScalar(k));
      o.m.setMatrixAt(i, mat4);
    }
    Object.values(marks).forEach((m) => { m.instanceMatrix.needsUpdate = true; });
  }

  // plan objects, rebuilt on every paint: new parallel cables. Their geometry and materials
  // are disposed before the next paint and on dispose().
  const extras = new T.Group(); scene.add(extras);
  const lineIdx = new Map(topo.lines.map((l, i) => [l.id, i]));
  const glow = [];
  function clearExtras() {
    for (const o of extras.children.slice()) { extras.remove(o); o.geometry.dispose(); o.material.dispose(); }
    glow.length = 0;
  }
  function drawExtras(p) {
    clearExtras();
    let newCables = 0;
    for (const id of p.newCables || []) {
      const s = segs[lineIdx.get(id)]; if (!s) continue;
      const dx = (s.b.x - s.a.x) / s.len, dz = (s.b.z - s.a.z) / s.len, off = 5;   // offset sideways, beside the old cable
      const m = new T.Mesh(new T.BoxGeometry(s.len, 1, 1.8), new T.MeshBasicMaterial({ color: 0x9ff7e6, transparent: true, opacity: 0.95, blending: T.AdditiveBlending, depthWrite: false }));
      m.position.set((s.a.x + s.b.x) / 2 - dz * off, 0.6, (s.a.z + s.b.z) / 2 + dx * off); m.rotation.y = s.ang;
      extras.add(m); glow.push(m); newCables++;
    }
    const kva = p.station?.upgraded ? p.station.kva : null;
    upgrade = kva ? { kva } : null;
    const k = upgrade ? UPGRADE : 1;
    st.scale.setScalar(k); st.position.y = 7 * k;
    stTop.scale.setScalar(k); stTop.position.y = 14.5 * k; stTop.material.color.set(upgrade ? LED.check : LED.ok);
    stationLabel.pos.y = 22 * k; relabel();
    Object.assign(host.dataset, { newCables, stationKva: kva ?? topo.station.sn_kva });
  }

  // labels (DOM, positioned each frame)
  const layer = document.createElement('div'); layer.className = 'labels'; host.appendChild(layer);
  let labels = [];
  let upgrade = null;   // { kva } while a larger transformer is drawn
  const stationText = () => (upgrade ? t('Substation · {from} → {kva} kVA (new)', { from: topo.station.sn_kva, kva: upgrade.kva }) : t('Substation · {kva} kVA', { kva: topo.station.sn_kva }));
  const stationLabel = { prio: 1, pos: station.clone().setY(22), el: Object.assign(document.createElement('div'), { className: 'lb station', textContent: stationText() }) };
  const relabel = () => { stationLabel.el.textContent = stationText(); stationLabel.el.classList.toggle('up', !!upgrade); stationLabel.w = 0; };
  const onLang = () => { relabel(); labels.forEach((o) => { o.w = 0; }); };
  window.addEventListener('gridform-lang', onLang);
  layer.appendChild(stationLabel.el);

  // camera: orthographic, orbiting a ground target
  const view = { x: cx, z: cz, half: 100, az: Math.PI * 0.25, el: 0.85 };
  let tween = null, w = 1, h = 1, needsFit = true;
  const dirs = () => ({ r: { x: Math.sin(view.az), z: -Math.cos(view.az) }, f: { x: -Math.cos(view.az), z: -Math.sin(view.az) } });
  function fitHalf(points) {
    const { r, f } = dirs();
    let sx = 0, sy = 0;
    for (const p of points) {
      const dx = p.x - view.x, dz = p.z - view.z;
      sx = Math.max(sx, Math.abs(dx * r.x + dz * r.z));
      sy = Math.max(sy, Math.abs((dx * f.x + dz * f.z) * Math.sin(view.el)));
    }
    return Math.max(60, Math.max(sy, sx / (w / h)) * 1.15);
  }
  function place() {
    const a = w / h;
    camera.left = -view.half * a; camera.right = view.half * a; camera.top = view.half; camera.bottom = -view.half;
    camera.position.set(view.x + Math.cos(view.az) * Math.cos(view.el) * 1500, Math.sin(view.el) * 1500, view.z + Math.sin(view.az) * Math.cos(view.el) * 1500);
    camera.lookAt(view.x, 0, view.z); camera.updateProjectionMatrix();
  }
  function go(target, ms = 520) {
    if (reduced || !ms) { Object.assign(view, target); tween = null; return; }
    tween = { from: { ...view }, to: { ...view, ...target }, t0: performance.now(), ms };
  }
  const corners = () => [{ x: bounds.x0, z: bounds.z0 }, { x: bounds.x1, z: bounds.z0 }, { x: bounds.x0, z: bounds.z1 }, { x: bounds.x1, z: bounds.z1 }];
  function fit(ms = 520) {
    const saved = { x: view.x, z: view.z }; view.x = cx; view.z = cz;
    const half = fitHalf(corners()); view.x = saved.x; view.z = saved.z;
    go({ x: cx, z: cz, half }, ms);
  }
  function size() {
    // A hidden stage (a page without the map) keeps the last real size, so the camera never divides by zero.
    if (!host.clientWidth || !host.clientHeight) return;
    w = host.clientWidth; h = host.clientHeight;
    renderer.setSize(w, h, false);
    if (needsFit) { fit(0); needsFit = false; }
    handlers.onResize?.();
  }

  // render loop
  const v = new T.Vector3();
  let last = performance.now(), raf = 0, ringT = 1, frames = 0;
  function frame(now) {
    raf = requestAnimationFrame(frame);
    const dt = Math.min(0.05, (now - last) / 1000); last = now;
    if (tween) {
      const k = Math.min(1, (now - tween.t0) / tween.ms), e = easeInOut(k);
      for (const key of ['x', 'z', 'half', 'az']) view[key] = tween.from[key] + (tween.to[key] - tween.from[key]) * e;
      if (k === 1) tween = null;
    }
    let n = 0;
    segs.forEach((s, i) => {
      if (!reduced) s.phase = (s.phase + s.dir * s.speed * dt / s.len + 1) % 1;
      q.setFromAxisAngle(up, s.ang);
      for (let j = 0; j < s.n; j++, n++) {
        const t = (s.phase + j / s.n) % 1;
        s3.setScalar(s.speed > 0 ? 1 : 0);
        mat4.compose(v.set(s.a.x + (s.b.x - s.a.x) * t, 1.1, s.a.z + (s.b.z - s.a.z) * t), q, s3);
        pulses.setMatrixAt(n, mat4); pulses.setColorAt(n, col.set(pulseColor[i]));
      }
    });
    pulses.instanceMatrix.needsUpdate = true; if (pulses.instanceColor) pulses.instanceColor.needsUpdate = true;
    if (ringT < 1) {
      ringT = Math.min(1, ringT + dt / 0.24);
      const e = 1 - Math.pow(1 - ringT, 3);
      ring.scale.setScalar(0.8 + 0.2 * e); ring.material.opacity = e;
    }
    if (!reduced && glow.length) { const o = 0.7 + 0.25 * Math.sin(now / 320); glow.forEach((m) => { m.material.opacity = o; }); }
    place(); placeMarks();
    renderer.render(scene, camera);
    if (!(++frames % 30)) host.dataset.geometries = renderer.info.memory.geometries;
    const all = [stationLabel, ...labels];
    for (const o of all) {
      v.copy(o.pos).project(camera);
      o.x = (v.x * 0.5 + 0.5) * w; o.y = (-v.y * 0.5 + 0.5) * h;
      o.el.style.transform = `translate(-50%,-100%) translate(${o.x.toFixed(1)}px,${o.y.toFixed(1)}px)`;
    }
    declutter(all);
  }
  // Two labels never overlap: greedy by priority (selected > binding element > others > names), the loser is hidden.
  function declutter(all) {
    const taken = [];
    for (const o of all.slice().sort((a, b) => b.prio - a.prio)) {
      if (!o.w) { o.w = o.el.offsetWidth; o.h = o.el.offsetHeight; if (!o.w) continue; }
      const box = { l: o.x - o.w / 2 - 2, r: o.x + o.w / 2 + 2, t: o.y - o.h - 2, b: o.y + 2 };
      const hit = taken.some((k) => box.l < k.r && box.r > k.l && box.t < k.b && box.b > k.t);
      if (o.cut !== hit) { o.cut = hit; o.el.classList.toggle('cut', hit); }
      if (!hit) taken.push(box);
    }
  }
  const ro = new ResizeObserver(size); ro.observe(host); size(); raf = requestAnimationFrame(frame);

  // pointer: drag pans, wheel zooms, click picks, hover reports
  const cv = renderer.domElement, ray = new T.Raycaster(), m2 = new T.Vector2();
  let drag = null, hoverQueued = false, lastMove = null, disposed = false;
  function pick(e) {
    const b = cv.getBoundingClientRect();
    m2.set(((e.clientX - b.left) / b.width) * 2 - 1, -((e.clientY - b.top) / b.height) * 2 + 1);
    ray.setFromCamera(m2, camera);
    const hit = ray.intersectObject(body)[0];
    return hit ? homes[hit.instanceId].id : null;
  }
  cv.addEventListener('pointerdown', (e) => { drag = { x: e.clientX, y: e.clientY, vx: view.x, vz: view.z, moved: false }; cv.setPointerCapture(e.pointerId); });
  cv.addEventListener('pointermove', (e) => {
    if (drag) {
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      if (Math.abs(dx) + Math.abs(dy) > 4) { drag.moved = true; cv.classList.add('grabbing'); }
      if (drag.moved) {
        tween = null;
        const upp = (2 * view.half) / h, { r, f } = dirs();
        view.x = drag.vx - r.x * dx * upp + f.x * dy * upp / Math.sin(view.el);
        view.z = drag.vz - r.z * dx * upp + f.z * dy * upp / Math.sin(view.el);
      }
      return;
    }
    lastMove = e;
    if (!hoverQueued) { hoverQueued = true; requestAnimationFrame(() => { hoverQueued = false; if (!disposed) handlers.onHover?.(pick(lastMove), lastMove); }); }
  });
  cv.addEventListener('pointerup', (e) => {
    cv.classList.remove('grabbing');
    if (drag && !drag.moved) handlers.onPick?.(pick(e));
    drag = null;
  });
  cv.addEventListener('pointerleave', () => handlers.onHover?.(null));
  cv.addEventListener('wheel', (e) => {
    e.preventDefault();
    const target = Math.max(30, Math.min(span * 1.6, (tween ? tween.to.half : view.half) * (e.deltaY > 0 ? 1.15 : 0.87)));
    go({ half: target }, 160);
  }, { passive: false });

  function setLabels(list) {
    labels.forEach((o) => o.el.remove());
    labels = list.filter((o) => byId.has(o.bus)).map((o) => {
      const el = document.createElement('div');
      el.className = `lb ${o.tone || ''}`; el.innerHTML = o.html; layer.appendChild(el);
      if (o.title) el.title = o.title;
      el.dataset.bus = o.bus;
      const b = byId.get(o.bus);
      return { el, prio: o.prio ?? 1, pos: b.p.clone().setY(b.kind === 'home' ? HOUSE.h + 4 : 10) };
    });
    host.dataset.labels = labels.length;
    host.dataset.names = labels.filter((o) => o.el.classList.contains('nm')).length;
  }

  return {
    homeIds: homes.map((h) => h.id),
    // paint: { cables: [{color, speed, dir}], roof: Map, body: Map, pillar: Map(bus -> {h, color}), labels, beacon, selected,
    //         newCables: [lineIds], station: {kva, upgraded},
    //         devices: {pv, ev, hp, bat: [{bus, tone}]} (tone set = requested, in that status colour; none = existing),
    //         markers: [{bus, shape: 'tick'|'tri'|'ring'|'cross', tone}] }
    paint(p) {
      drawExtras(p);
      paintDevices(p.devices, p.markers || []);
      p.cables?.forEach((c, i) => {
        cables.setColorAt(i, col.set(c.color)); segs[i].speed = c.speed; segs[i].dir = c.dir; pulseColor[i] = c.pulse ?? c.color;
      });
      cables.instanceColor.needsUpdate = true;
      homes.forEach((hm, k) => {
        roof.setColorAt(k, col.set(p.roof?.get(hm.id) ?? 0x3a474c));
        body.setColorAt(k, col.set(p.body?.get(hm.id) ?? 0x2a3438));
        const pl = p.pillar?.get(hm.id), b = byId.get(hm.id).p;
        if (pl) { mat4.compose(v.set(b.x, HOUSE.h + 1.2 + pl.h / 2, b.z), q.identity(), s3.set(1, pl.h, 1)); pillar.setColorAt(k, col.set(pl.color)); }
        else mat4.makeScale(0, 0, 0);
        pillar.setMatrixAt(k, mat4);
      });
      roof.instanceColor.needsUpdate = true; body.instanceColor.needsUpdate = true;
      pillar.instanceMatrix.needsUpdate = true; if (pillar.instanceColor) pillar.instanceColor.needsUpdate = true;
      const sel = p.selected && byId.get(p.selected);
      if (sel && (!ring.visible || ring.userData.bus !== p.selected)) { ring.position.set(sel.p.x, 0.6, sel.p.z); ringT = reduced ? 1 : 0; ring.userData.bus = p.selected; }
      ring.visible = !!sel;
      const bc = p.beacon && byId.get(p.beacon);
      beacon.visible = !!bc; if (bc) beacon.position.set(bc.p.x + HOUSE.w * 0.62, 17, bc.p.z);
      setLabels(p.labels || []);
    },
    focus(busId, ms = 560) {
      const b = byId.get(busId); if (!b) return;
      go({ x: b.p.x, z: b.p.z, half: Math.min(tween ? tween.to.half : view.half, 230) }, ms);
    },
    zoom(dir) { go({ half: Math.max(30, Math.min(span * 1.6, (tween ? tween.to.half : view.half) * (dir > 0 ? 0.72 : 1.38))) }, 220); },
    rotate(dir) { go({ az: (tween ? tween.to.az : view.az) + dir * Math.PI / 4 }, 420); },
    fit,
    // Where a home's roof is in the scene (px), as it will be once the camera tween ends.
    screenOf(busId) {
      const b = byId.get(busId); if (!b) return null;
      const tv = tween ? tween.to : view, a = tv.az, half = tv.half, upp = (2 * half) / h;
      const dx = b.p.x - tv.x, dz = b.p.z - tv.z;
      const rx = Math.sin(a), rz = -Math.cos(a), fx = -Math.cos(a), fz = -Math.sin(a);
      return { x: w / 2 + (dx * rx + dz * rz) / upp, y: h / 2 - ((dx * fx + dz * fz) * Math.sin(view.el) + (HOUSE.h + 4) * Math.cos(view.el)) / upp };
    },
    // Pan so a home is at least `gap` px clear of a box { l, r, t, b } (px in the scene). Returns whether it moved.
    reveal(busId, box, gap = 36, ms = 320) {
      const at = this.screenOf(busId); if (!at) return false;
      const tv = tween ? tween.to : view, upp = (2 * tv.half) / h, rx = Math.sin(tv.az), rz = -Math.cos(tv.az), fx = -Math.cos(tv.az), fz = -Math.sin(tv.az);
      const left = at.x - (box.l - gap), right = (box.r + gap) - at.x;
      if (at.y < box.t - gap || at.y > box.b + gap || left < 0 || right < 0) return false;
      const keep = { half: tv.half, az: tv.az };
      if (box.r - box.l > 0.6 * w) {   // a band across the scene: move the home up or down, away from it
        const dy = box.t > h / 2 ? (box.t - gap) - at.y : (box.b + gap) - at.y, k = dy * upp / Math.sin(view.el);
        go({ ...keep, x: tv.x + fx * k, z: tv.z + fz * k }, ms); return true;
      }
      const d = left < right ? left : -right;   // px the home moves left (+) or right (-)
      go({ ...keep, x: tv.x + rx * d * upp, z: tv.z + rz * d * upp }, ms);
      return true;
    },
    dispose() { disposed = true; clearExtras(); window.removeEventListener('gridform-lang', onLang);  cancelAnimationFrame(raf); ro.disconnect(); renderer.dispose(); renderer.forceContextLoss(); cv.remove(); layer.remove(); },
  };
}
