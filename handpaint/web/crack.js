// Crack tool: draw cracks with a crack brush, and lay the model under a reference picture so lines land in place.
// The picture and the model are matched by point pairs (`hp camera solve`); lines are stored with `hp crack add`.

// Where picture pixel (px, py) sits on screen: x = v.x + v.k * px. The three.js camera for a camera solved by
// `hp camera solve` (Blender space, Z up), so that the model lies exactly under the picture at that zoom and pan.
export function pictureCamera(cam, v, w, h, near = 0.01, far = 1000) {
  const f = cam.f * v.k, cx = v.x + v.k * cam.centre[0], cy = v.y + v.k * cam.centre[1];
  const up = (p) => [p[0], p[2], -p[1]];                     // Blender -> three
  const [x, y, z] = cam.rot.map(up), e = up(cam.eye);
  return {
    // column-major, as THREE.Matrix4.fromArray takes them
    world: [...x, 0, ...y, 0, ...z, 0, ...e, 1],
    projection: [2 * f / w, 0, 0, 0, 0, 2 * f / h, 0, 0, 1 - 2 * cx / w, 2 * cy / h - 1, -(far + near) / (far - near), -1,
      0, 0, -2 * far * near / (far - near), 0],
  };
}

// zoom around the pointer
export function zoomAt(v, x, y, factor, min = 0.05, max = 40) {
  const k = Math.min(max, Math.max(min, v.k * factor));
  return { k, x: x - (x - v.x) * k / v.k, y: y - (y - v.y) * k / v.k };
}

export const fit = (w, h, iw, ih) => { const k = Math.min(w / iw, h / ih); return { k, x: (w - iw * k) / 2, y: (h - ih * k) / 2 }; };

const NEED = 6;

export function createCrackTool(E) {
  const { THREE, S, API, $, h, esc, view, camera, controls, renderer, overlay, meshes, hitAt, toBlender, fromBlender,
    edit, toast, setBusy, errText, resize, canvas2d, size2d, diag, startCamera } = E;
  const bar = $('#crackBar'), T = { brushes: [], cams: [], cam: null, v: null, line: null, match: null, active: false };
  const img = h('<img class="refpic" alt="Ảnh mẫu" hidden>');
  view.append(img);

  const layers = () => (S.layers || []).filter((l) => l.type === 'crack_lines');
  const layer = () => layers().find((l) => l.id === $('#crackLayer').value) || layers().at(-1);
  const brush = () => T.brushes.find((b) => b.name === $('#crackBrush').value) || T.brushes[0];
  const rect = () => view.getBoundingClientRect();
  const at = (ev) => { const r = rect(); return [ev.clientX - r.left, ev.clientY - r.top]; };

  async function load() {
    const r = await API.read(['crack', 'brushes']);
    if (r.ok) T.brushes = r.brushes;
    $('#crackBrush').innerHTML = T.brushes.map((b) => `<option value="${esc(b.name)}">${esc(b.label || b.name)}</option>`).join('');
    onBrush();
    await loadCams();
  }
  async function loadCams(pick) {
    const r = await API.cameras();
    T.cams = r.ok ? r.cameras : [];
    $('#crackCam').innerHTML = '<option value="">Góc tự do</option>' + T.cams.map((c) =>
      `<option value="${esc(c.name)}">Ảnh: ${esc(c.name)}</option>`).join('');
    if (pick) { $('#crackCam').value = pick; showPicture(pick); }
  }
  // brush sizes are for a 5.7 m block; the layer scales them to its model (border.py model_scale)
  const usual = () => brush().width * (layer()?.params.size_scale || diag() / 5.731);
  const cm = (v) => `${+(+v).toFixed(+v < 1 ? 2 : 1)} cm`;
  function onBrush() {
    if (!brush()) return;
    const w = usual() * 100, s = $('#crackSize');
    s.min = w * 0.15; s.max = w * 5; s.step = w / 50; s.value = w; T.asBrush = true; $('#crackSizeV').textContent = cm(w);
  }
  function refresh() {
    const cur = $('#crackLayer').value, ls = layers();
    $('#crackLayer').innerHTML = [...ls].reverse().map((l) => `<option value="${esc(l.id)}">${esc(l.name)}</option>`).join('')
      + '<option value="">Lớp nứt mới</option>';
    $('#crackLayer').value = ls.some((l) => l.id === cur) ? cur : (ls.at(-1)?.id || '');
    if (T.active) drawLines();
  }

  // ---------------------------------------------------------------- picture over the model
  function placePicture() {
    if (!T.v) return;
    img.style.transform = `translate(${T.v.x}px, ${T.v.y}px) scale(${T.v.k})`;
    if (!T.cam) return;
    const r = rect(), c = pictureCamera(T.cam, T.v, r.width, r.height, camera.near, camera.far);
    camera.matrixAutoUpdate = false;
    camera.matrix.fromArray(c.world); camera.matrix.decompose(camera.position, camera.quaternion, camera.scale);
    camera.updateMatrixWorld(true);
    camera.projectionMatrix.fromArray(c.projection);
    camera.projectionMatrixInverse.copy(camera.projectionMatrix).invert();
  }
  function showPicture(name) {
    leavePicture();
    const c = T.cams.find((x) => x.name === name);
    if (!c) return;
    T.cam = c; controls.enabled = false;
    // start on the model, not on the whole sheet: the picture may hold many small drawings
    const pts = c.pairs || [], r = rect();
    const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
    const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
    const k = 0.7 * Math.min(r.width / Math.max(x1 - x0, 1), r.height / Math.max(y1 - y0, 1));
    T.v = { k, x: r.width / 2 - k * (x0 + x1) / 2, y: r.height / 2 - k * (y0 + y1) / 2 };
    img.src = API.cameraPicture(name); img.hidden = false; img.style.opacity = $('#crackOpacity').value / 100;
    placePicture();
  }
  function leavePicture() {
    if (!T.cam) return;
    T.cam = null; T.v = null; img.hidden = true;
    camera.matrixAutoUpdate = true; camera.scale.set(1, 1, 1);
    controls.enabled = true;
    startCamera(); resize();
  }

  // ---------------------------------------------------------------- matching a picture: pairs of points
  let pane = null;
  function openMatch(file) {
    $('#crackCam').value = ''; leavePicture(); closeMatch();
    const M = T.match = { file, pairs: [], pic: null, model: null, v: null, w: 0, h: 0 };
    pane = h(`<div class="refpane"><div class="pic"><img alt="Ảnh mẫu"></div><div class="marks"></div>
      <div class="refbar"><span class="msg"></span><span class="grow"></span>
        <button class="undo">Bỏ cặp cuối</button><button class="go primary">Khớp ảnh</button><button class="x">Đóng</button></div></div>`);
    view.append(pane);
    const im = pane.querySelector('img');
    im.onload = () => { M.w = im.naturalWidth; M.h = im.naturalHeight; const r = pane.getBoundingClientRect(); M.v = fit(r.width, r.height - 44, M.w, M.h); marks(); };
    im.onerror = () => { toast('Không đọc được ảnh này.', true); closeMatch(); };
    M.url = URL.createObjectURL(file); im.src = M.url;
    let drag = null;
    const pic = pane.querySelector('.pic');
    pic.oncontextmenu = (e) => e.preventDefault();
    pic.onpointerdown = (e) => { drag = { x: e.clientX, y: e.clientY, vx: M.v?.x, vy: M.v?.y, far: 0 }; pic.setPointerCapture?.(e.pointerId); };
    pic.onpointermove = (e) => {
      if (!drag || !M.v) return;
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      drag.far = Math.max(drag.far, Math.hypot(dx, dy));
      if (drag.far > 4) { M.v = { ...M.v, x: drag.vx + dx, y: drag.vy + dy }; marks(); }
    };
    pic.onpointerup = (e) => {
      const d = drag; drag = null;
      if (!d || d.far > 4 || !M.v) return;
      const r = pane.getBoundingClientRect(), p = [(e.clientX - r.left - M.v.x) / M.v.k, (e.clientY - r.top - M.v.y) / M.v.k];
      if (p[0] < 0 || p[1] < 0 || p[0] > M.w || p[1] > M.h) return;
      M.pic = p; pair();
    };
    pic.onwheel = (e) => {
      e.preventDefault(); if (!M.v) return;
      const r = pane.getBoundingClientRect();
      M.v = zoomAt(M.v, e.clientX - r.left, e.clientY - r.top, Math.exp(-e.deltaY * 0.0015)); marks();
    };
    pane.querySelector('.undo').onclick = () => { if (M.pic || M.model) M.pic = M.model = null; else M.pairs.pop(); marks(); };
    pane.querySelector('.x').onclick = closeMatch;
    pane.querySelector('.go').onclick = solve;
    // the model moves to the free half of the view
    shiftModel(); marks();
  }
  function shiftModel() {
    if (!T.match) return;
    const r = rect();
    camera.setViewOffset(r.width, r.height, -r.width / 4, 0, r.width, r.height);
  }
  function closeMatch() {
    if (!T.match) return;
    URL.revokeObjectURL(T.match.url); T.match = null; pane?.remove(); pane = null;
    camera.clearViewOffset(); drawLines();
  }
  function pair() {
    const M = T.match;
    if (M.pic && M.model) { M.pairs.push([...M.pic, ...M.model].map((x) => +x.toFixed(5))); M.pic = M.model = null; }
    marks();
  }
  function marks() {
    const M = T.match;
    if (!M || !pane) return;
    const n = M.pairs.length;
    if (M.v) {
      pane.querySelector('img').style.transform = `translate(${M.v.x}px, ${M.v.y}px) scale(${M.v.k})`;
      const dot = (p, t, c = '') => `<i class="${c}" style="left:${M.v.x + M.v.k * p[0]}px;top:${M.v.y + M.v.k * p[1]}px">${t}</i>`;
      pane.querySelector('.marks').innerHTML = M.pairs.map((p, i) => dot(p, i + 1)).join('') + (M.pic ? dot(M.pic, n + 1, 'new') : '');
    }
    pane.querySelector('.go').disabled = n < NEED;
    pane.querySelector('.undo').disabled = !n && !M.pic && !M.model;
    pane.querySelector('.msg').textContent = M.pic ? `Điểm ${n + 1}: giờ bấm đúng chỗ đó trên model bên phải.`
      : M.model ? `Điểm ${n + 1}: giờ bấm đúng chỗ đó trên ảnh.`
        : n < NEED ? `Bấm một góc dễ nhận trên ảnh, rồi bấm góc đó trên model. Đã có ${n}/${NEED} cặp.`
          : `Đã có ${n} cặp. Bấm Khớp ảnh, hoặc thêm cặp cho chắc hơn.`;
    drawPairs();
  }
  function drawPairs() {
    overlay.clear();
    const M = T.match;
    if (!M || !meshes.length) return;
    const all = [...M.pairs.map((p) => [p.slice(2), 0xffd84a]), ...(M.model ? [[M.model, 0xff5a36]] : [])];
    for (const [p, color] of all) {
      const s = new THREE.Mesh(new THREE.SphereGeometry(diag() * 0.007, 12, 8), new THREE.MeshBasicMaterial({ color, depthTest: false }));
      s.position.copy(meshes[0].localToWorld(fromBlender(p))); s.renderOrder = 10; overlay.add(s);
    }
  }
  async function solve() {
    const M = T.match;
    const name = (prompt('Tên cho góc ảnh này (chữ thường, số, dấu _)', 'anh_mau') || '').trim();
    if (!name) return;
    setBusy(1);
    try {
      const r = await API.solveCamera(M.file, name, M.pairs);
      if (!r.ok) return toast(errText(r), true);
      const res = r.result || r;
      const worst = res.error_px.indexOf(Math.max(...res.error_px)) + 1;
      closeMatch();
      await loadCams(name);
      toast(res.notes?.length ? `Khớp còn lệch ${res.mean_error_px} px trên ảnh, lệch nhất là cặp ${worst}. Thử khớp lại nếu chưa đúng chỗ.`
        : `Đã khớp, lệch trung bình ${res.mean_error_px} px trên ảnh.`, !!res.notes?.length);
    } catch (e) { toast('Không khớp được ảnh: ' + e.message, true); } finally { setBusy(-1); }
  }

  // ---------------------------------------------------------------- lines
  function drawLines() {
    if (T.match) return drawPairs();
    overlay.clear();
    if (!T.active || $('#crackMode').value !== 'remove' || !meshes.length) return;
    for (const l of layer()?.params.lines || []) {
      const g = new THREE.BufferGeometry().setFromPoints(l.points.map((p) => meshes[0].localToWorld(fromBlender(p))));
      const o = new THREE.Line(g, new THREE.LineBasicMaterial({ color: 0xff5a36, depthTest: false, transparent: true, opacity: 0.9 }));
      o.renderOrder = 10; overlay.add(o);
    }
  }
  const dist = (p, a, b) => {
    const d = [0, 1, 2].map((k) => b[k] - a[k]), L = d[0] ** 2 + d[1] ** 2 + d[2] ** 2 || 1e-12;
    const t = Math.max(0, Math.min(1, d.reduce((s, x, k) => s + x * (p[k] - a[k]), 0) / L));
    return Math.hypot(...d.map((x, k) => a[k] + t * x - p[k]));
  };
  function nearest(p) {
    let best = null, bd = Infinity;
    for (const l of layer()?.params.lines || []) {
      for (let i = 1; i < l.points.length; i++) { const d = dist(p, l.points[i - 1], l.points[i]); if (d < bd) { bd = d; best = l; } }
    }
    return bd < Math.max(0.02, diag() * 0.02) ? best : null;
  }
  // width along the line on screen, like the brush profile, so the preview tapers the way the crack will
  function preview() {
    const L = T.line, c = canvas2d(), b = brush();
    c.clearRect(0, 0, c.canvas.width, c.canvas.height);
    const n = L.px.length;
    if (n < 2) return;
    const w = parseFloat($('#crackSize').value) / 100 * L.pxPerM;
    c.strokeStyle = 'rgba(30,20,14,.85)'; c.lineCap = 'round';
    for (let i = 1; i < n; i++) {
      const u = i / (n - 1);
      let k = 1; while (k < b.profile.length - 1 && b.profile[k][0] < u) k++;
      const [u0, w0] = b.profile[k - 1], [u1, w1] = b.profile[k];
      c.lineWidth = Math.max(1, w * (w0 + (w1 - w0) * Math.min(1, Math.max(0, (u - u0) / Math.max(u1 - u0, 1e-6)))));
      c.beginPath(); c.moveTo(...L.px[i - 1]); c.lineTo(...L.px[i]); c.stroke();
    }
  }
  function add(ev) {
    const hit = hitAt(ev), L = T.line;
    if (!hit) return;
    const p = toBlender(hit.local).map((x) => +x.toFixed(4)), last = L.pts.at(-1);
    if (last && Math.hypot(...p.map((x, k) => x - last[k])) < diag() * 0.003) return;
    if (!L.pxPerM) {
      const right = new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld, 0).multiplyScalar(0.1).add(hit.point).project(camera);
      L.pxPerM = Math.abs(right.x - hit.point.clone().project(camera).x) * rect().width / 2 / 0.1;
    }
    L.pts.push(p); L.px.push(at(ev)); preview();
  }
  async function finish() {
    const L = T.line, c = canvas2d(); T.line = null;
    try {
      if (L.pts.length < 2) return;
      // a drag across a gap lands on a surface further away: one crack per side, not a line through the air
      const parts = [[L.pts[0]]];
      for (let i = 1; i < L.pts.length; i++) {
        const far = Math.hypot(...L.pts[i].map((x, k) => x - L.pts[i - 1][k])), px = Math.hypot(L.px[i][0] - L.px[i - 1][0], L.px[i][1] - L.px[i - 1][1]);
        if (far > diag() * 0.06 && far * L.pxPerM > px * 2.5) parts.push([]);
        parts.at(-1).push(L.pts[i]);
      }
      const line = { brush: brush().name, strength: $('#crackStrength').value / 100, seed: 1 + Math.floor(Math.random() * 99999) };
      if (!T.asBrush) line.width = +(parseFloat($('#crackSize').value) / 100).toFixed(5);
      const lines = parts.filter((p) => p.length > 1).map((points) => ({ ...line, points }));
      if (!lines.length) return;
      const l = $('#crackLayer').value;
      const r = await edit(['crack', 'add'], ['--set', S.set, '--lines', JSON.stringify(lines), ...(l ? ['--layer', l] : ['--new'])], { quiet: true });
      if (r.ok && r.result?.layer) { refresh(); $('#crackLayer').value = r.result.layer; }
    } finally { c.clearRect(0, 0, c.canvas.width, c.canvas.height); }
  }

  // ---------------------------------------------------------------- pointer, called by app.js while the tool is on
  let pan = null;
  function down(ev) {
    if (T.cam && ev.button !== 0) { pan = { x: ev.clientX, y: ev.clientY, v: T.v }; renderer.domElement.setPointerCapture(ev.pointerId); return true; }
    if (ev.button !== 0 || T.match || $('#crackMode').value === 'remove') return false;
    if (S.locked) { toast('Material đã chốt: mở chốt trước khi vẽ.', true); return true; }
    renderer.domElement.setPointerCapture(ev.pointerId);
    size2d(); T.line = { pts: [], px: [], pxPerM: 0 }; add(ev);
    return true;
  }
  function move(ev) {
    if (pan) { T.v = { k: pan.v.k, x: pan.v.x + ev.clientX - pan.x, y: pan.v.y + ev.clientY - pan.y }; placePicture(); }
    if (T.line) add(ev);
  }
  function up(ev, moved) {
    if (pan) { pan = null; return true; }
    if (T.line) { finish(); return true; }
    if (moved > 4 || ev.button !== 0) return true;
    const hit = hitAt(ev);
    if (!hit) return true;
    const p = toBlender(hit.local);
    if (T.match) { T.match.model = p; pair(); return true; }
    if (S.locked) { toast('Material đã chốt: mở chốt trước khi xoá.', true); return true; }
    const l = nearest(p);
    if (!l) toast('Không có vết nứt nào gần chỗ bấm');
    else edit(['crack', 'remove'], [l.id, '--set', S.set, '--layer', layer().id], { quiet: true });
    return true;
  }
  renderer.domElement.addEventListener('wheel', (e) => {
    if (!T.active || !T.cam) return;
    e.preventDefault(); T.v = zoomAt(T.v, ...at(e), Math.exp(-e.deltaY * 0.0015)); placePicture();
  }, { passive: false });

  function mouse() {
    // left draws; while matching or deleting a click acts and a drag turns the model
    const turn = T.match || $('#crackMode').value === 'remove';
    controls.mouseButtons = turn ? { LEFT: THREE.MOUSE.ROTATE, MIDDLE: THREE.MOUSE.DOLLY, RIGHT: THREE.MOUSE.PAN }
      : { LEFT: -1, MIDDLE: THREE.MOUSE.DOLLY, RIGHT: THREE.MOUSE.ROTATE };
  }
  function setActive(on) {
    if (on === T.active) return;
    T.active = on; bar.hidden = !on;
    if (on) { if (!T.brushes.length) load().catch((e) => toast(e.message, true)); refresh(); mouse(); drawLines(); }
    else { closeMatch(); leavePicture(); $('#crackCam').value = ''; overlay.clear(); }
  }

  $('#crackBrush').onchange = onBrush;
  $('#crackSize').oninput = () => { T.asBrush = false; $('#crackSizeV').textContent = cm($('#crackSize').value); };
  $('#crackMode').onchange = () => { mouse(); drawLines(); };
  $('#crackLayer').onchange = drawLines;
  $('#crackCam').onchange = () => { closeMatch(); const n = $('#crackCam').value; if (n) showPicture(n); else leavePicture(); mouse(); };
  $('#crackOpacity').oninput = () => { img.style.opacity = $('#crackOpacity').value / 100; };
  $('#crackMatch').onclick = () => $('#crackFile').click();
  $('#crackFile').onchange = () => { const f = $('#crackFile').files[0]; $('#crackFile').value = ''; if (f) { openMatch(f); mouse(); } };

  return { setActive, refresh, down, move, up, resized: () => { placePicture(); shiftModel(); }, state: T };
}
