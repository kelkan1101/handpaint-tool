// HandPaint web editor. Every edit runs the same `hp` command as the CLI and MCP (through /api/run).
import * as THREE from 'three';
import { OrbitControls } from './vendor/jsm/controls/OrbitControls.js';
import { GLTFLoader } from './vendor/jsm/loaders/GLTFLoader.js';
import { createCrackTool } from './crack.js';
import { createPaintedMaterial, createOutline, updateHandpaint, setupShadowLight, setGameLight, NEUTRAL_LIGHT, DEFAULTS as SHADER_DEFAULTS } from './hp_material.js';

const HP = window.HP || {};
const $ = (s, el = document) => el.querySelector(s);
const esc = (t) => String(t ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const h = (html) => { const t = document.createElement('template'); t.innerHTML = html.trim(); return t.content.firstElementChild; };

// ------------------------------------------------------------------ API
const LiveAPI = {
  async post(url, body) {
    const r = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-HP-Token': HP.token, 'X-HP-Project': encodeURIComponent(window.__hpProject || '') }, body: JSON.stringify(body) });
    return r.json();
  },
  async info() { return (await fetch('api/info')).json(); },
  async rev() { return (await fetch('api/rev')).json(); },
  read(cmd, args = []) { return this.post('api/run', { cmd, args }); },
  run(cmd, args = [], set = null) { return this.post('api/run', { cmd, args, set }); },
  async texSrc(set, channel, rev) { return `api/texture?set=${encodeURIComponent(set)}&channel=${encodeURIComponent(channel)}&v=${encodeURIComponent(rev || '')}`; },
  meshURL() { return 'api/mesh'; },
  lock(name, note) { return this.post('api/lock', { name, note }); },
  unlock(name) { return this.post('api/unlock', { name }); },
  dismiss() { return this.post('api/dismiss-request', {}); },
  async projects() { return (await fetch('api/projects')).json(); },
  async job() { return (await fetch('api/job')).json(); },
  async upload(batch, file) {
    const r = await fetch('api/upload', { method: 'POST', body: file, headers: {
      'X-HP-Token': HP.token, 'X-HP-Project': encodeURIComponent(window.__hpProject || ''), 'X-HP-Batch': batch, 'X-HP-Filename': encodeURIComponent(file.name) } });
    return r.json();
  },
  importMesh(body) { return this.post('api/import', body); },
  async brushes() { return (await fetch('api/brushes')).json(); },
  async cameras() { return (await fetch('api/cameras')).json(); },
  cameraPicture(name) { return `api/camera-picture?name=${encodeURIComponent(name)}&v=${Date.now()}`; },
  async solveCamera(file, name, pairs) {
    const r = await fetch('api/camera', { method: 'POST', body: file, headers: {
      'X-HP-Token': HP.token, 'X-HP-Project': encodeURIComponent(window.__hpProject || ''), 'X-HP-Filename': encodeURIComponent(file.name),
      'X-HP-Name': encodeURIComponent(name), 'X-HP-Pairs': JSON.stringify(pairs) } });
    return r.json();
  },
  async importBaseColor(file, set) {
    const r = await fetch('api/basecolor', { method: 'POST', body: file, headers: {
      'X-HP-Token': HP.token, 'X-HP-Project': encodeURIComponent(window.__hpProject || ''), 'X-HP-Filename': encodeURIComponent(file.name), 'X-HP-Set': set || '' } });
    return r.json();
  },
  async importPBR(files, opts) {
    const batch = 'p' + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
    for (const f of files) {
      const r = await fetch('api/pbr-file', { method: 'POST', body: f, headers: {
        'X-HP-Token': HP.token, 'X-HP-Project': encodeURIComponent(window.__hpProject || ''), 'X-HP-Batch': batch, 'X-HP-Filename': encodeURIComponent(f.name) } });
      const j = await r.json();
      if (!j.ok) return j;
    }
    return this.post('api/pbr-import', { batch, ...opts });
  },
  pbrTexture(body) { return this.post('api/pbr-texture', body); },
  async assets() { return this.post('api/run', { cmd: ['assets', 'list'], args: ['--kind', 'texture'] }); },
  thumbSrc(name) { return `api/asset-thumb?name=${encodeURIComponent(name)}`; },
  tipSrc(name) { return `api/brush-tip?name=${encodeURIComponent(name)}`; },
  async importTip(file, name) {
    const r = await fetch('api/brush-tip', { method: 'POST', body: file, headers: {
      'X-HP-Token': HP.token, 'X-HP-Project': encodeURIComponent(window.__hpProject || ''), 'X-HP-Filename': encodeURIComponent(file.name), 'X-HP-Name': encodeURIComponent(name || '') } });
    return r.json();
  },
  openProject(project) { return this.post('api/open', { project }); },
};
let API = LiveAPI;
if (HP.mode === 'demo') API = (await import('./demo.js')).makeDemoAPI();

// ------------------------------------------------------------------ labels
const ROLES = ['base', 'light', 'shadow', 'edge', 'cavity', 'ink', 'wear'];
const ROLE_VN = { base: 'nền', light: 'sáng', shadow: 'tối', edge: 'cạnh', cavity: 'khe', ink: 'mực', wear: 'mòn' };
const TYPE_VN = {
  fill: 'màu phẳng', base_palette: 'màu nền', region_fill: 'màu từng vùng', color_variation: 'biến thiên màu',
  form_light: 'sáng tối theo khối', contact_shadow: 'bóng tiếp xúc', cavity: 'khe tối', edge_highlight: 'cạnh sáng',
  wear: 'cũ mòn', brush_breakup: 'nét cọ', lineart: 'nét mực', paint: 'tô tay',
  color_light: 'ánh sáng màu', image: 'ảnh', tone: 'tông sáng tối',
  gradient_map: 'gradient map', thickness_glow: 'phát sáng chỗ mỏng', slope_blur: 'kéo bẩn', stylize: 'cách điệu nét cọ',
  final_pass: 'hoàn thiện cuối', material_blend: 'hoà mép vật liệu', crack_lines: 'vết nứt',
};
const BLEND_STYLE_VN = { brush: 'Cọ xơ', fade: 'Mờ đều', steps: 'Chia bậc' };
const KNOB_VN = { light_dark: 'Sáng tối', edge_emphasis: 'Độ đậm cạnh', cleanliness: 'Độ sạch', detail_density: 'Độ dày chi tiết', warmth: 'Ấm lạnh' };
const PATTERNS = ['none', 'ashlar', 'flagstone', 'bricks', 'planks', 'shingles', 'panels', 'clumps', 'rings'];
const PATTERN_VN = { none: 'không', ashlar: 'đá xếp hàng', flagstone: 'đá lát', bricks: 'gạch', planks: 'ván gỗ', shingles: 'ngói', panels: 'tấm', clumps: 'khóm lá', rings: 'đá lát vòng tròn' };
const PATTERN_KEYS = ['row_h', 'brick_len', 'cell', 'jitter', 'warp', 'seed'];
const BLENDS = ['normal', 'multiply', 'screen', 'overlay', 'soft_light', 'add', 'color'];
const LAYER_TYPES = Object.keys(TYPE_VN).filter((t) => t !== 'image');
const BAKES_VN = { ao: 'AO', curvature: 'độ cong', normal_os: 'normal', position: 'vị trí', id: 'ID material', thickness: 'độ dày' };

// ------------------------------------------------------------------ state
const S = {
  info: null, set: null, status: null, layers: [], palettes: {}, history: [], style: null, lib: null,
  strokes: null, patterns: {}, overrides: null, rev: '', channel: 'final', light: 'flat', tool: 'orbit',
  tab: 'layers', open: new Set(), sel: [], inkSel: null, locked: false,
};
const curSet = () => (S.status?.sets || []).find((x) => x.name === S.set) || {};

function fmtTime(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  if (isNaN(d)) return iso;
  const p = (n) => String(n).padStart(2, '0');
  return `${p(d.getHours())}:${p(d.getMinutes())} ${p(d.getDate())}/${p(d.getMonth() + 1)}`;
}

// in-page yes/no (window.confirm is blocked in some embedded viewers)
function askConfirm(msg) {
  return new Promise((res) => {
    const d = $('#askDlg');
    $('#askMsg').textContent = msg;
    d.onclose = () => res(d.returnValue === 'ok');
    d.returnValue = '';
    d.showModal();
  });
}

let toastTimer = null;
function toast(msg, bad = false) {
  const t = $('#toast');
  t.textContent = msg; t.hidden = false; t.classList.toggle('bad', bad);
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.hidden = true; }, bad ? 7000 : 3500);
}
window.HP_toast = toast;
function errText(r) {
  const e = r?.result && !r.result.ok ? r.result : r;
  if (!e) return 'Lỗi không rõ';
  if (e.error === 'locked') return 'Material đã chốt: mở chốt trước khi sửa.';
  if (e.error === 'project_changed') return `Tab khác vừa mở project ${String(e.open_project || '').split(/[\\/]/).pop()}, nên trang này không sửa hay xuất được nữa. Tải lại trang.`;
  return (e.message || e.error || 'Lỗi') + (e.hint ? ` (${e.hint})` : '');
}

// ------------------------------------------------------------------ edits (one at a time)
let chain = Promise.resolve();
let pending = 0;
let queued = 0; // edits waiting or running; the page refreshes once the last one is done
function setBusy(d) { pending += d; $('#busy').hidden = pending <= 0; }

function edit(cmd, args = [], { reloadTex = true, refresh = true, quiet = false } = {}) {
  queued += 1;
  const job = chain.then(async () => {
    setBusy(1);
    try {
      const r = await API.run(cmd, args, S.set);
      if (!r.ok) { toast(errText(r), true); return r; }
      if (r.rev) S.rev = r.rev;
      const last = queued === 1; // more edits waiting: skip the refresh, the last one does it
      if (last && refresh) await refreshData();
      if (last && reloadTex) await loadTextures();
      if (!quiet) toast(last ? `Xong (${r.seconds ?? '?'} giây)` : `Xong, còn ${queued - 1} thay đổi đang chờ`);
      return r;
    } catch (e) {
      toast('Không gọi được server: ' + e.message, true);
      return { ok: false };
    } finally { queued -= 1; setBusy(-1); }
  });
  chain = job.catch(() => {});
  return job;
}

async function read(cmd, args = []) {
  const r = await API.read(cmd, args);
  if (r && r.ok === false) throw new Error(errText(r));
  return r;
}

// ------------------------------------------------------------------ data
async function refreshData() {
  const st = await read(['status']);
  S.status = st;
  S.locked = !!st.locked;
  if (!S.set || !st.sets.some((x) => x.name === S.set)) S.set = st.sets[0]?.name;
  const [ll, pal, hist, sty, pat, shd] = await Promise.all([
    read(['layer', 'list'], ['--set', S.set]),
    read(['palette', 'get'], ['--set', S.set]),
    read(['history'], ['--set', S.set]),
    read(['style', 'get']),
    read(['pattern', 'get'], ['--set', S.set]).catch(() => ({ patterns: {} })),
    read(['shader', 'get']).catch(() => ({ shader: {} })),
  ]);
  S.layers = ll.layers || [];
  S.palettes = pal.palettes || {};
  S.history = hist.history || [];
  S.style = sty;
  S.patterns = pat.patterns || {};
  S.patternTypes = pat.types || {};
  S.shader = shd.shader || {};
  S.shaderHelp = shd.help || {};
  S.cel = shd.cel || {};
  if (meshRoot) applyMaterials();
  S.overrides = null; // reloaded when the regions tab opens
  if (S.tool === 'ink') await loadStrokes(); else S.strokes = null;
  if (S.tool === 'crack') crackTool.refresh();
  renderTop();
  renderPanelSoon();
}

async function loadStrokes() {
  const r = await read(['lineart', 'list'], ['--set', S.set]);
  S.strokes = r.strokes || [];
  drawInkOverlay();
}

// ------------------------------------------------------------------ top bar, banner
function renderTop() {
  $('#projName').textContent = S.status?.name || '';
  const ss = $('#setSel');
  ss.innerHTML = (S.status?.sets || []).map((x) => `<option ${x.name === S.set ? 'selected' : ''}>${esc(x.name)}</option>`).join('');
  ss.hidden = (S.status?.sets || []).length < 2;

  const cs = $('#chanSel');
  const opts = [['final', 'Kết quả'], ['regions', 'Vùng (màu ngẫu nhiên)'], ['ink', 'Nét mực']];
  for (const m of curSet().baked || []) opts.push([`bake:${m}`, `Bake: ${BAKES_VN[m] || m}`]);
  for (const l of S.layers) opts.push([`solo:${l.id}`, `Chỉ lớp ${l.id} ${l.name}`]);
  for (const l of S.layers) opts.push([`upto:${l.id}`, `Tới lớp ${l.id} ${l.name}`]);
  if (!opts.some((o) => o[0] === S.channel)) S.channel = 'final';
  cs.innerHTML = opts.map(([v, t]) => `<option value="${esc(v)}" ${v === S.channel ? 'selected' : ''}>${esc(t)}</option>`).join('');

  document.body.classList.toggle('locked', S.locked);
  const pill = $('#statePill');
  pill.textContent = S.locked ? 'Đã chốt' : 'Đang sửa';
  pill.classList.toggle('locked', S.locked);
  $('#lockBtn').textContent = S.locked ? 'Mở chốt' : 'Chốt material';
  $('#lockBtn').classList.toggle('primary', !S.locked);

  const b = $('#banner');
  const req = S.status?.lock_request;
  if (S.locked) {
    const L = S.status.lock || {};
    b.className = 'banner locked'; b.hidden = false;
    b.innerHTML = `<span class="locked-note">Đã chốt bản #${esc(L.n ?? '?')} lúc ${esc(fmtTime(L.time))}${L.note ? ` · “${esc(L.note)}”` : ''}.</span>
      <span class="muted">Texture cuối nằm trong thư mục export. Agent và mọi lệnh sửa bị chặn tới khi mở chốt.</span>
      <button id="bExpWeb" class="primary">Xuất cho web</button><button id="bExpUnity">Xuất cho Unity</button>
      <button id="bUnlock">Mở chốt</button>`;
    $('#bUnlock').onclick = () => openLockDialog(false);
    $('#bExpWeb').onclick = () => doExport('web');
    $('#bExpUnity').onclick = () => doExport('unity');
  } else if (req) {
    b.className = 'banner'; b.hidden = false;
    b.innerHTML = `<span>Agent đề nghị chốt bộ <b>${esc(req.set)}</b>${req.note ? `: “${esc(req.note)}”` : ''} <span class="muted">(${esc(fmtTime(req.time))})</span></span>
      <button id="bReview" class="primary">Xem lại rồi chốt</button><button id="bDismiss">Bỏ qua</button>`;
    $('#bReview').onclick = () => openLockDialog(true);
    $('#bDismiss').onclick = async () => { await API.dismiss(); await refreshData(); };
  } else if (HP.mode === 'demo') {
    b.className = 'banner'; b.hidden = false;
    b.innerHTML = `<span>Bản xem thử trên web với khối tường đá. Thử được: xoay, xem từng lớp, <b>Chọn vùng</b> để đổi màu từng viên (màu xem gần đúng), <b>Sửa nét</b> để xem từng nét, hoàn tác và <b>Chốt</b>. Sửa lớp, palette, vân, phong cách và cọ chạy thật khi mở bằng <code>hp serve</code>.</span>`;
  } else {
    b.hidden = true;
  }
}

// ------------------------------------------------------------------ panels
// After new data arrives, rebuild the side panel, but not under a field or colour
// picker the user is still in: wait until they leave it, so their change isn't lost.
function renderPanelSoon() {
  const P = $('#panel');
  const a = document.activeElement;
  if (a && P.contains(a) && /^(INPUT|SELECT|TEXTAREA)$/.test(a.tagName)) {
    if (!S.panelWait) {
      S.panelWait = true;
      P.addEventListener('focusout', () => setTimeout(() => { S.panelWait = false; if (queued === 0) renderPanel(); }, 0), { once: true });
    }
    return;
  }
  renderPanel();
}

function renderPanel() {
  document.querySelectorAll('#tabs button').forEach((x) => x.classList.toggle('on', x.dataset.tab === S.tab));
  const P = $('#panel');
  P.innerHTML = '';
  ({ layers: panelLayers, colors: panelColors, regions: panelRegions, style: panelStyle, shader: panelShader, library: panelLibrary, history: panelHistory })[S.tab](P);
}

function paramInput(key, val) {
  if (typeof val === 'boolean') return `<input type="checkbox" data-k="${esc(key)}" data-t="bool" ${val ? 'checked' : ''}>`;
  if (typeof val === 'number') {
    const step = Number.isInteger(val) && Math.abs(val) >= 1 ? 1 : 0.01;
    return `<input type="number" data-k="${esc(key)}" data-t="num" step="${step}" value="${val}">`;
  }
  if (val === null && /_color$/.test(key)) return `<input data-k="${esc(key)}" data-t="nullstr" placeholder="tự động" value="">`;
  if (typeof val === 'string') {
    if (/^#[0-9a-fA-F]{6}$/.test(val)) return `<input type="color" data-k="${esc(key)}" data-t="str" value="${esc(val)}">`;
    if (key === 'role' || key === 'tint_role') return `<select data-k="${esc(key)}" data-t="str">${ROLES.map((r) => `<option value="${r}" ${r === val ? 'selected' : ''}>${ROLE_VN[r]}</option>`).join('')}</select>`;
    return `<input data-k="${esc(key)}" data-t="str" value="${esc(val)}">`;
  }
  return `<textarea data-k="${esc(key)}" data-t="json">${esc(JSON.stringify(val))}</textarea>`;
}

function panelLayers(P) {
  P.append(h(`<p class="muted small">Lớp trên cùng nằm trên. Bấm tên để mở thông số. “Xem riêng” cho khung 3D chỉ hiện lớp đó.</p>`));
  const list = [...S.layers].reverse();
  for (const l of list) {
    const idx = S.layers.indexOf(l);
    const el = h(`<div class="layer ${l.enabled ? '' : 'off'}">
      <div class="head">
        <button class="eye needs-draft" title="${l.enabled ? 'Ẩn lớp' : 'Hiện lớp'}">${l.enabled ? '●' : '○'}</button>
        <span class="name" title="${esc(l.id)}">${esc(l.name)} <span class="type">${esc(TYPE_VN[l.type] || l.type)}</span></span>
        <input type="range" class="needs-draft" min="0" max="100" value="${Math.round(l.opacity * 100)}" title="Độ đậm ${Math.round(l.opacity * 100)}%">
        <button class="small up needs-draft" title="Lên" ${idx === S.layers.length - 1 ? 'disabled' : ''}>▲</button>
        <button class="small down needs-draft" title="Xuống" ${idx === 0 ? 'disabled' : ''}>▼</button>
      </div></div>`);
    el.querySelector('.eye').onclick = () => edit(['layer', 'update'], [l.id, '--set', S.set, '--enabled', l.enabled ? 'false' : 'true']);
    el.querySelector('input[type=range]').onchange = (e) => edit(['layer', 'update'], [l.id, '--set', S.set, '--opacity', String(e.target.value / 100)]);
    el.querySelector('.up').onclick = () => edit(['layer', 'move'], [l.id, '--set', S.set, '--to', String(idx + 1)]);
    el.querySelector('.down').onclick = () => edit(['layer', 'move'], [l.id, '--set', S.set, '--to', String(idx - 1)]);
    el.querySelector('.name').onclick = () => { S.open.has(l.id) ? S.open.delete(l.id) : S.open.add(l.id); renderPanel(); };
    if (S.open.has(l.id)) {
      const shown = l.type === 'material_blend' ? ['a', 'b', 'style', 'width_a', 'width_b', 'ragged', 'spots', 'strength']
        : l.type === 'crack_lines' ? ['lines', 'width_scale', 'dark', 'lip', 'wobble', 'lip_side'] : [];
      const keys = Object.keys(l.params || {}).filter((k) => k !== 'strokes' && !shown.includes(k));
      const slide = (k, label, min, max, step, unit = '') => `<div class="slider needs-draft"><span>${label}</span><input type="range" data-lp="${k}" data-unit="${unit}" min="${min}" max="${max}" step="${step}" value="${l.params[k]}"><span class="v">${l.params[k]}${unit}</span></div>`;
      const pick = (k, label, opts) => `<div class="slider needs-draft"><span>${label}</span><select data-lp="${k}">${opts.map(([v, t]) => `<option value="${esc(v)}" ${v === l.params[k] ? 'selected' : ''}>${esc(t)}</option>`).join('')}</select><span></span></div>`;
      const mats = Object.keys(S.palettes).map((m) => [m, m]);
      const body = h(`<div class="body">
        <div class="kv">${keys.map((k) => `<label>${esc(k)}</label>${paramInput(k, l.params[k])}`).join('')}
          <label>blend</label><select data-blend>${BLENDS.map((b) => `<option ${b === l.blend ? 'selected' : ''}>${b}</option>`).join('')}</select>
          <label>tên</label><input data-name value="${esc(l.name)}">
        </div>
        ${l.type === 'color_light' ? `<div class="cl">
          <div class="slider needs-draft"><span>Hướng đèn</span><input type="range" data-cl="azimuth" min="0" max="360" step="5" value="${l.params.azimuth}"><span class="v">${l.params.azimuth}°</span></div>
          <div class="slider needs-draft"><span>Độ cao đèn</span><input type="range" data-cl="elevation" min="0" max="90" step="5" value="${l.params.elevation}"><span class="v">${l.params.elevation}°</span></div>
          <div class="slider needs-draft"><span>Đậm vùng sáng</span><input type="range" data-cl="light_amount" min="0" max="1" step="0.05" value="${l.params.light_amount}"><span class="v">${l.params.light_amount}</span></div>
          <div class="slider needs-draft"><span>Đậm vùng tối</span><input type="range" data-cl="shadow_amount" min="0" max="1" step="0.05" value="${l.params.shadow_amount}"><span class="v">${l.params.shadow_amount}</span></div>
          <p class="muted small">Chỉnh đến khi ưng, rồi bấm “Chốt thành layer ảnh” để vẽ ánh sáng này thành ảnh tĩnh nhẹ cho game. Bật “line” để có viền nét tay ở ranh sáng tối.</p>
        </div>` : ''}
        ${l.type === 'material_blend' ? `<div class="cl">
          ${pick('a', 'Vật liệu nền', mats)}${pick('b', 'Vật liệu phủ', mats)}
          ${pick('style', 'Kiểu mép', Object.entries(BLEND_STYLE_VN))}
          ${slide('width_a', 'Lan ra nền', 0, 1, 0.01, ' m')}${slide('width_b', 'Lan vào lớp phủ', 0, 0.5, 0.005, ' m')}
          ${slide('ragged', 'Độ xơ', 0, 1, 0.05)}${slide('spots', 'Đốm lẻ quanh mép', 0, 1, 0.05)}${slide('strength', 'Độ mạnh', 0, 1, 0.05)}
          <p class="muted small">Màu lấy từ hai bên mép, nên đổi màu vật liệu thì mép tự đổi theo. Vật liệu phủ là rêu, cỏ, đất…</p>
        </div>` : ''}
        ${l.type === 'crack_lines' ? `<div class="cl">
          <p class="muted small">${(l.params.lines || []).length} vết nứt. Dùng công cụ Vết nứt trên khung 3D để vẽ thêm hoặc xoá.</p>
          <div class="row needs-draft"><span class="small">Cả lớp</span><button class="lv" data-lv="vua">Vừa</button><button class="lv" data-lv="nhat" title="Nhạt hơn 30%, nét mảnh một nửa">Nhạt</button></div>
          ${slide('width_scale', 'Độ dày ×', 0.2, 3, 0.05)}${slide('dark', 'Độ tối', 0, 1, 0.02)}${slide('lip', 'Viền sáng', 0, 1, 0.05)}${slide('wobble', 'Độ gãy', 0, 2, 0.05)}
          ${pick('lip_side', 'Viền sáng ở', [[1, 'phía dưới'], [-1, 'phía trên']])}
        </div>` : ''}
        ${l.type === 'paint' ? `<p class="muted small">${(l.params.strokes || []).length} nét cọ. Dùng công cụ Cọ trên khung 3D để tô thêm.</p>` : ''}
        ${(l.carve || []).length ? `<p class="muted small">${l.carve.length} nét khoét trên lớp này (công cụ Cọ, kiểu “Khoét layer”).</p>` : ''}
        ${l.material_params ? `<p class="muted small">Riêng từng material: ${esc(Object.keys(l.material_params).join(', '))}</p>` : ''}
        ${STD_KNOBS[l.params?.recipe?.gen] ? `<div class="cl">
          ${STD_KNOBS[l.params.recipe.gen].map(([k, label, min, max, step, unit = '']) => Array.isArray(min) ? `<div class="row needs-draft"><span>${label}</span><select data-rp="${k}" data-t="str">${min.map(([v, t]) => `<option value="${v}" ${l.params.recipe[k] === v ? 'selected' : ''}>${t}</option>`).join('')}</select></div>` : `<div class="slider needs-draft"><span>${label}</span><input type="range" data-rp="${k}" data-unit="${unit}" min="${min}" max="${max}" step="${step}" value="${l.params.recipe[k]}"><span class="v">${l.params.recipe[k]}${unit}</span></div>`).join('')}
          ${l.params.kind === 'mask' ? pick('role', 'Màu lấy từ', ROLES.map((r) => [r, ROLE_VN[r]])) + slide('from_below', 'Pha màu bên dưới', 0, 1, 0.05) : ''}
        </div>` : ''}
        ${l.type === 'image' && l.params?.recipe ? `<p class="muted small">Lớp tự sinh (${esc(l.params.recipe.gen)}) từ bake và mesh: sửa recipe rồi Lưu thông số là tính lại; smart material dựng lại lớp này trên model khác.</p>` : ''}
        <div class="row" style="margin-top:8px">
          <button class="primary save needs-draft">Lưu thông số</button>
          <button class="solo">Xem riêng</button>
          ${l.type === 'paint' ? '<button class="clear needs-draft">Xoá hết nét cọ</button>' : ''}
          ${l.type === 'image' && l.params?.recipe ? '<button class="regen needs-draft">Tính lại từ bake</button>' : ''}
          ${l.type === 'color_light' ? '<button class="bake primary needs-draft">Chốt thành layer ảnh</button>' : ''}
          ${(l.carve || []).length ? '<button class="uncarve needs-draft">Bỏ hết chỗ khoét</button>' : ''}
          <span class="grow"></span>
          <button class="danger del needs-draft">Xoá lớp</button>
        </div></div>`);
      const rg = body.querySelector('.regen');
      if (rg) rg.onclick = () => edit(['smart', 'regen'], ['--set', S.set, '--layer', l.id]);
      body.querySelector('.save').onclick = () => {
        const params = {};
        for (const inp of body.querySelectorAll('[data-k]')) {
          const k = inp.dataset.k, t = inp.dataset.t;
          let v;
          if (t === 'bool') v = inp.checked;
          else if (t === 'num') v = parseFloat(inp.value);
          else if (t === 'json') { try { v = JSON.parse(inp.value); } catch { toast(`“${k}” không phải JSON hợp lệ`, true); return; } }
          else if (t === 'nullstr') v = inp.value.trim() || null;
          else v = inp.value;
          if (JSON.stringify(v) !== JSON.stringify(l.params[k])) params[k] = v;
        }
        const args = [l.id, '--set', S.set];
        if (Object.keys(params).length) args.push('--params', JSON.stringify(params));
        const nb = body.querySelector('[data-blend]').value, nn = body.querySelector('[data-name]').value.trim();
        if (nb !== l.blend) args.push('--blend', nb);
        if (nn && nn !== l.name) args.push('--name', nn);
        if (args.length === 3) { toast('Không có gì thay đổi'); return; }
        edit(['layer', 'update'], args);
      };
      body.querySelector('.solo').onclick = () => setChannel(`solo:${l.id}`);
      body.querySelectorAll('[data-cl]').forEach((r) => {
        const unit = r.dataset.cl === 'azimuth' || r.dataset.cl === 'elevation' ? '°' : '';
        r.oninput = () => { r.nextElementSibling.textContent = r.value + unit; };
        r.onchange = () => edit(['layer', 'update'], [l.id, '--set', S.set, '--params', JSON.stringify({ [r.dataset.cl]: parseFloat(r.value) })]);
      });
      body.querySelectorAll('[data-lp]').forEach((r) => {
        const num = typeof l.params[r.dataset.lp] === 'number';
        if (r.type === 'range') r.oninput = () => { r.nextElementSibling.textContent = r.value + r.dataset.unit; };
        r.onchange = () => edit(['layer', 'update'], [l.id, '--set', S.set, '--params', JSON.stringify({ [r.dataset.lp]: num ? parseFloat(r.value) : r.value })]);
      });
      body.querySelectorAll('[data-rp]').forEach((r) => {
        const text = r.dataset.t === 'str';
        if (!text) r.oninput = () => { r.nextElementSibling.textContent = r.value + r.dataset.unit; };
        r.onchange = () => edit(['layer', 'update'], [l.id, '--set', S.set, '--params', JSON.stringify({ recipe: { ...l.params.recipe, [r.dataset.rp]: text ? r.value : parseFloat(r.value) } })]);
      });
      body.querySelectorAll('.lv').forEach((b) => { b.onclick = () => edit(['crack', 'level'], [b.dataset.lv, '--set', S.set, '--layer', l.id]); });
      const bk = body.querySelector('.bake');
      if (bk) bk.onclick = () => edit(['light', 'bake'], [l.id, '--set', S.set]);
      const uc = body.querySelector('.uncarve');
      if (uc) uc.onclick = async () => (await askConfirm('Bỏ hết chỗ đã khoét trên lớp này?')) && edit(['paint'], ['--set', S.set, '--carve', l.id, '--clear']);
      const clr = body.querySelector('.clear');
      if (clr) clr.onclick = async () => (await askConfirm('Xoá hết nét cọ của lớp này?')) && edit(['paint'], ['--set', S.set, '--layer', l.id, '--clear']);
      body.querySelector('.del').onclick = async () => (await askConfirm(`Xoá lớp “${l.name}”? Hoàn tác được.`)) && edit(['layer', 'remove'], [l.id, '--set', S.set]);
      el.append(body);
    }
    P.append(el);
  }
  const add = h(`<div class="row needs-draft" style="margin-top:10px">
    <select>${LAYER_TYPES.map((t) => `<option value="${t}">${TYPE_VN[t]}</option>`).join('')}</select>
    <input placeholder="tên (không bắt buộc)" style="width:130px"><button class="primary">Thêm lớp</button></div>`);
  add.querySelector('button').onclick = () => {
    const t = add.querySelector('select').value, n = add.querySelector('input').value.trim();
    edit(['layer', 'add'], ['--set', S.set, '--type', t, ...(n ? ['--name', n] : [])]);
  };
  P.append(h('<h4>Thêm lớp</h4>'), add);
  const imp = h(`<div class="row needs-draft" style="margin-top:8px">
    <button class="imp">Nhập base color từ ảnh…</button><input type="file" accept="image/*" hidden>
    <span class="muted small">Ảnh texture theo UV của mesh; tự đặt dưới các lớp sáng tối.</span></div>`);
  const fileIn = imp.querySelector('input[type=file]');
  imp.querySelector('.imp').onclick = () => {
    if (!API.importBaseColor) return toast('Bản xem thử không nhập được ảnh.', true);
    fileIn.click();
  };
  fileIn.onchange = async () => {
    const f = fileIn.files[0]; fileIn.value = '';
    if (!f) return;
    setBusy(1);
    try {
      const r = await API.importBaseColor(f, S.set);
      if (!r.ok) return toast(errText(r), true);
      if (r.rev) S.rev = r.rev;
      await refreshData(); await loadTextures();
      toast('Đã nhập base color' + (r.result?.note ? `: ${r.result.note}` : '.'));
    } catch (e) { toast('Không gửi được ảnh: ' + e.message, true); } finally { setBusy(-1); }
  };
  P.append(imp);
  const pbr = h(`<div class="row needs-draft" style="margin-top:8px">
    <button class="imp">Nhập bộ PBR…</button><input type="file" accept="image/*" multiple hidden>
    <label class="small">Độ mạnh <input type="number" class="str" min="0" max="2" step="0.1" value="1" style="width:4em"></label>
    <label class="small"><input type="checkbox" class="kb"> Giữ màu của tool</label>
    <span class="muted small">Chọn cùng lúc albedo, AO, height, normal, roughness, metallic. Tool đoán map theo tên file
    và đổi chúng thành các lớp vẽ tay (bóng khe, sáng mép, mặt sáng tối, điểm bóng). Map chỉ dùng để vẽ, game không cần.</span></div>`);
  const pIn = pbr.querySelector('input[type=file]');
  pbr.querySelector('.imp').onclick = () => {
    if (!API.importPBR) return toast('Bản xem thử không nhập được ảnh.', true);
    pIn.click();
  };
  pIn.onchange = async () => {
    const files = [...pIn.files]; pIn.value = '';
    if (!files.length) return;
    setBusy(1);
    try {
      const r = await API.importPBR(files, { set: S.set, strength: Number(pbr.querySelector('.str').value) || 1,
        keep_base: pbr.querySelector('.kb').checked });
      if (!r.ok) return toast(errText(r), true);
      if (r.rev) S.rev = r.rev;
      await refreshData(); await loadTextures();
      const n = r.result?.layers?.length || 0;
      toast(`Đã đổi bộ PBR thành ${n} lớp vẽ tay` + (r.result?.note ? `: ${r.result.note}` : '.'));
    } catch (e) { toast('Không gửi được bộ PBR: ' + e.message, true); } finally { setBusy(-1); }
  };
  P.append(pbr);
  // tiling texture sets from the asset library, wrapped around the mesh (triplanar)
  const lib = h(`<div class="needs-draft" style="margin-top:10px"><h4>Thư viện texture</h4>
    <div class="texgrid muted small">Đang tải…</div>
    <div class="row" style="margin-top:6px;flex-wrap:wrap;gap:6px">
      <label class="small">Mỗi lần lặp <input type="number" class="tile" min="0.05" step="0.05" value="1" style="width:4.5em"> m</label>
      <label class="small">Chỉ trên vật liệu <select class="mat"><option value="">cả mesh</option>${Object.keys(S.palettes).map((m) => `<option>${esc(m)}</option>`).join('')}</select></label>
      <label class="small"><input type="checkbox" class="kb2"> Giữ màu của tool</label>
    </div>
    <p class="muted small">Bấm một ô để quấn texture quanh khối theo 3 trục rồi đổi thành lớp vẽ tay. Chọn vật liệu để dùng nhiều texture trên một mesh.</p></div>`);
  P.append(lib);
  if (!API.pbrTexture) { lib.querySelector('.texgrid').textContent = 'Bản xem thử không có thư viện.'; return; }
  API.assets().then((r) => {
    const grid = lib.querySelector('.texgrid');
    const rows = r.textures || r.result?.textures || [];
    if (!rows.length) { grid.textContent = 'Thư viện chưa có texture.'; return; }
    grid.textContent = '';
    grid.style.cssText = 'display:grid;grid-template-columns:repeat(auto-fill,minmax(72px,1fr));gap:6px';
    for (const t of rows) {
      const b = h(`<button class="tex" title="${esc((t.description || t.name) + ' · ' + (t.license || ''))}" style="padding:2px;text-align:center">
        <img src="${API.thumbSrc(t.name)}" style="width:100%;aspect-ratio:1;object-fit:cover;display:block" alt="">
        <span class="small">${esc(t.label || t.name)}</span></button>`);
      b.onclick = async () => {
        const mat = lib.querySelector('.mat').value;
        setBusy(1);
        try {
          const res = await API.pbrTexture({ texture: t.name, set: S.set, tile: Number(lib.querySelector('.tile').value) || 1,
            material: mat || undefined, slot: mat ? t.name.replace(/[^a-z0-9_-]/g, '').slice(0, 32) : undefined,
            keep_base: lib.querySelector('.kb2').checked });
          if (!res.ok) return toast(errText(res), true);
          if (res.rev) S.rev = res.rev;
          await refreshData(); await loadTextures();
          toast(`Đã dùng ${t.label || t.name}: ${res.result?.layers?.length || 0} lớp vẽ tay.`);
        } catch (e) { toast('Không dùng được texture: ' + e.message, true); } finally { setBusy(-1); }
      };
      grid.append(b);
    }
  }).catch(() => { lib.querySelector('.texgrid').textContent = 'Không tải được thư viện.'; });
}

function panelColors(P) {
  P.append(h(`<p class="muted small">Palette của từng material. Đổi một ô là cả texture tính lại theo màu mới. Ô “Đổi cả bộ” đổi màu nền và kéo các sắc sáng tối đi theo.</p>`));
  for (const [m, roles] of Object.entries(S.palettes)) {
    const el = h(`<div><h4>${esc(m)} <label class="swatch" title="Đổi cả bộ màu theo một màu nền mới"><input type="color" class="needs-draft tint" value="${esc(roles.base || '#888888')}">Đổi cả bộ</label></h4><div class="swatches">${ROLES.map((r) => `<label class="swatch">
      <input type="color" class="needs-draft" data-m="${esc(m)}" data-r="${r}" value="${esc(roles[r] || '#888888')}">${ROLE_VN[r]}</label>`).join('')}</div></div>`);
    el.querySelectorAll('input[type=color]').forEach((inp) => {
      inp.onchange = () => edit(['palette', 'set'], ['--set', S.set, '--material', inp.dataset.m, '--role', inp.dataset.r, '--color', inp.value]);
    });
    el.querySelector('input.tint').onchange = (e) => edit(['palette', 'tint'], ['--set', S.set, '--material', m, '--color', e.target.value]);
    P.append(el);
  }
  P.append(h(`<p class="muted small" style="margin-top:12px">Lấy palette từ một ảnh mẫu: <code>hp palette extract anh.png --project … --material …</code>, hoặc nhờ agent.</p>`));
}

async function panelRegions(P) {
  const inks = S.layers.filter((l) => l.type === 'lineart');
  P.append(h('<h4>Nét mực</h4>'));
  P.append(h(`<p class="muted small">“ink pattern” là đường vân đá giả kết cấu, “ink form” là viền khối. Chỉnh riêng từng lớp. Viền bao silhouette theo góc camera thuộc shader (bước 8).</p>`));
  for (const l of inks) {
    const el = h(`<div class="layer ${l.enabled ? '' : 'off'}"><div class="body">
      <div class="row"><b>${esc(l.name)}</b><span class="grow"></span>
        <label class="row small"><input type="checkbox" class="needs-draft" ${l.enabled ? 'checked' : ''}> hiện</label></div>
      <div class="slider needs-draft"><span>Độ đậm</span><input type="range" data-o min="0" max="100" value="${Math.round(l.opacity * 100)}"><span class="v">${Math.round(l.opacity * 100)}%</span></div>
      <div class="slider needs-draft"><span>Độ dày (px)</span><input type="range" data-w min="0.5" max="10" step="0.5" value="${l.params.width_px ?? 4.5}"><span class="v">${l.params.width_px ?? 4.5}</span></div>
      ${(l.params.sources || []).includes('pattern') ? `<div class="slider needs-draft"><span>Dày vân (px)</span><input type="range" data-pw min="0.5" max="8" step="0.5" value="${l.params.pattern_width_px ?? 3}"><span class="v">${l.params.pattern_width_px ?? 3}</span></div>` : ''}
    </div></div>`);
    el.querySelector('input[type=checkbox]').onchange = (e) => edit(['layer', 'update'], [l.id, '--set', S.set, '--enabled', e.target.checked ? 'true' : 'false']);
    el.querySelector('[data-o]').onchange = (e) => edit(['layer', 'update'], [l.id, '--set', S.set, '--opacity', String(e.target.value / 100)]);
    el.querySelector('[data-w]').onchange = (e) => edit(['layer', 'update'], [l.id, '--set', S.set, '--params', JSON.stringify({ width_px: parseFloat(e.target.value) })]);
    const pw = el.querySelector('[data-pw]');
    if (pw) pw.onchange = (e) => edit(['layer', 'update'], [l.id, '--set', S.set, '--params', JSON.stringify({ pattern_width_px: parseFloat(e.target.value) })]);
    el.querySelectorAll('input[type=range]').forEach((r) => { r.oninput = () => { r.nextElementSibling.textContent = r.hasAttribute('data-o') ? r.value + '%' : r.value; }; });
    P.append(el);
  }
  P.append(h(`<p class="muted small">Tắt hoặc đổi độ dày từng nét: chọn công cụ <b>Sửa nét</b> rồi bấm gần nét trên khung 3D.</p>`));

  P.append(h('<h4>Vân đá theo material</h4>'));
  for (const [m, pat] of Object.entries(S.patterns)) {
    const el = h(`<div class="layer"><div class="body">
      <div class="row"><b>${esc(m)}</b><span class="grow"></span>
        <select class="needs-draft">${PATTERNS.map((t) => `<option value="${t}" ${t === pat.type ? 'selected' : ''}>${PATTERN_VN[t]}</option>`).join('')}</select></div>
      <div class="kv" style="margin-top:6px"></div>
      <div class="row end" style="margin-top:6px"><button class="primary needs-draft">Áp dụng</button></div></div></div>`);
    const kv = el.querySelector('.kv');
    const sel = el.querySelector('select');
    const typed = {}; // values the user changed here; kept when the type changes
    const fill = () => {
      const t = sel.value;
      const base = t === pat.type ? pat : (S.patternTypes[t] || {});
      const keys = PATTERN_KEYS.filter((k) => k in base);
      kv.innerHTML = keys.map((k) => `<label>${esc(k)}</label><input type="number" data-k="${k}" step="${k === 'seed' ? 1 : 0.01}" value="${k in typed ? typed[k] : base[k]}">`).join('');
      kv.querySelectorAll('[data-k]').forEach((i) => { i.oninput = () => { typed[i.dataset.k] = i.value; }; });
    };
    sel.onchange = fill;
    fill();
    el.querySelector('button').onclick = () => {
      const t = sel.value;
      const params = {};
      kv.querySelectorAll('[data-k]').forEach((i) => { const v = parseFloat(i.value); if (Number.isFinite(v)) params[i.dataset.k] = v; });
      edit(['pattern', 'set'], ['--set', S.set, '--material', m, '--type', t, ...(Object.keys(params).length ? ['--params', JSON.stringify(params)] : [])]);
    };
    P.append(el);
  }

  P.append(h('<h4>Vùng đã sửa màu</h4>'));
  const box = h('<div class="muted small">Đang tải…</div>');
  P.append(box);
  P.append(h(`<p class="muted small">Đổi màu một viên: chọn công cụ <b>Chọn vùng</b> rồi bấm lên viên đó. Giữ Shift để chọn nhiều viên.</p>`));
  if (!S.overrides) {
    try {
      const r = await read(['region', 'list'], ['--set', S.set]);
      S.overrides = (r.regions || []).filter((x) => x.override);
    } catch (e) { box.textContent = e.message; return; }
  }
  if (S.tab !== 'regions') return;
  if (!S.overrides.length) { box.textContent = 'Chưa có vùng nào được sửa.'; return; }
  box.className = '';
  box.innerHTML = S.overrides.map((x) => {
    const o = x.override;
    const what = o.color ? `<span class="chip" style="background:${esc(o.color)}"></span> ${esc(o.color)}` : o.role ? `theo màu ${esc(ROLE_VN[o.role] || o.role)}` : '';
    return `<div class="hist"><span>${esc(x.id)}</span><span class="muted">${esc(x.material)}</span><span>${what}${o.merge_into ? ` gộp vào ${esc(o.merge_into)}` : ''}</span>
      <button class="small t needs-draft" data-id="${esc(x.id)}">Bỏ</button></div>`;
  }).join('') + `<div class="row end" style="margin-top:6px"><button class="needs-draft" id="clearAll">Bỏ hết</button></div>`;
  box.querySelectorAll('button[data-id]').forEach((b) => { b.onclick = () => edit(['region', 'update'], [b.dataset.id, '--set', S.set, '--clear']); });
  $('#clearAll').onclick = async () => (await askConfirm(`Bỏ sửa màu của ${S.overrides.length} vùng?`)) && edit(['region', 'update'], [S.overrides.map((x) => x.id).join(','), '--set', S.set, '--clear']);
}

function panelStyle(P) {
  const st = S.style;
  if (!st) return;
  P.append(h(`<p class="muted small">Năm núm chỉnh cho cả asset. 0,5 là mặc định. Kéo xong thả tay thì texture tính lại.</p>`));
  for (const [k, v] of Object.entries(st.knobs)) {
    const el = h(`<div class="slider needs-draft"><span title="${esc(st.knobs_help?.[k] || '')}">${esc(KNOB_VN[k] || k)}</span>
      <input type="range" min="0" max="1" step="0.05" value="${v}"><span class="v">${Number(v).toFixed(2)}</span></div>`);
    const r = el.querySelector('input');
    r.oninput = () => { el.querySelector('.v').textContent = Number(r.value).toFixed(2); };
    r.onchange = () => edit(['style', 'set'], [`${k}=${r.value}`]);
    P.append(el);
  }
  P.append(h(`<p class="muted small">Độ dày chi tiết đổi cỡ viên đá. Viên nào bạn đã đổi màu thì màu đó chuyển sang viên mới nằm đúng chỗ cũ.</p>`));
  const pre = h(`<div class="row needs-draft" style="margin-top:10px"><span>Kiểu có sẵn</span>
    <select>${(st.presets || []).map((x) => `<option ${x === st.preset ? 'selected' : ''}>${esc(x)}</option>`).join('')}</select>
    <button>Dùng kiểu này</button></div>`);
  pre.querySelector('button').onclick = () => edit(['style', 'set'], ['--preset', pre.querySelector('select').value]);
  P.append(pre);
  panelLooks(P);
}

async function panelLooks(P) {
  const imported = S.layers.some((l) => l.type === 'image' && l.enabled && l.params?.file && !l.params.recipe);
  const box = h(`<div style="margin-top:14px"><h4 style="margin:0 0 4px">Look có sẵn</h4>
    <p class="muted small">Một lần bấm đổi cả núm phong cách, lớp, palette và shader game. Hoàn tác được như mọi sửa khác.</p>
    <label class="small"><input type="checkbox" class="disp" ${imported ? 'checked' : ''}> Chỉ đổi ánh sáng và viền trong game, giữ nguyên texture đã vẽ</label>
    <div class="looks"></div></div>`);
  P.append(box);
  const list = box.querySelector('.looks');
  let r;
  try { r = await read(['look', 'list']); } catch (e) {
    list.innerHTML = '<p class="muted small">Look chỉ áp được trên bản chạy trên máy (hp serve).</p>';
    return;
  }
  const cur = (S.style?.preset || '').startsWith('look:') ? S.style.preset.slice(5) : '';
  for (const lk of r.looks || []) {
    const el = h(`<div class="row needs-draft" style="margin-top:6px;align-items:flex-start">
      <div style="flex:1"><b>${esc(lk.label || lk.name)}</b>${lk.name === cur ? ' <span class="small muted">(đang dùng)</span>' : ''}
      <div class="small muted">${esc(lk.note || '')}</div></div><button>Áp look</button></div>`);
    el.querySelector('button').onclick = () => {
      const disp = box.querySelector('.disp').checked;
      edit(['look', 'apply'], [lk.name, '--only', disp ? 'display' : 'all']).then((r) => {
        if (r.ok && disp && S.light !== 'game') toast('Đã đổi ánh sáng và viền. Bấm “Ánh sáng game” để xem.');
      });
    };
    list.append(el);
  }
}

const celMode = () => S.light === 'game' && (S.shader || {}).light_mode === 'cel';
const CEL_VN = { cel_bands: 'Số bậc sáng tối', cel_softness: 'Độ mềm giữa các bậc', cel_wrap: 'Ánh sáng tràn sang mặt tối', cel_shadow_mix: 'Bóng ngả về màu bóng đổ' };
const SHADER_VN = {
  shadow_tint: 'Màu bóng đổ', shadow_strength: 'Độ đậm bóng đổ', shadow_softness: 'Độ mềm mép bóng',
  outline_color: 'Màu viền bao', outline_width_px: 'Độ dày viền bao (px)', outline_opacity: 'Độ đậm viền bao',
  outline_jitter: 'Độ rung nét viền (vẽ tay)', outline_jitter_scale: 'Cỡ nhịp dày mỏng (m)',
  exposure: 'Độ sáng tổng', ambient_tint: 'Màu ánh sáng chung',
};
const SHADER_RANGE = { shadow_strength: [0, 1, 0.05], shadow_softness: [0, 1, 0.05], outline_width_px: [0, 12, 0.5],
  outline_opacity: [0, 1, 0.05], exposure: [0.2, 3, 0.05], outline_jitter: [0, 1, 0.05], outline_jitter_scale: [0.05, 2, 0.05] };

// live preview while dragging: only uniforms change, no material rebuild
function tweakShader() {
  if (S.light !== 'game' || !meshRoot) return;
  const sh = { ...SHADER_DEFAULTS, ...(S.shader || {}) };
  updateHandpaint(THREE, meshRoot, sh);
  setupShadowLight(THREE, renderer, sun, sh);
  ground.material.color.set(sh.shadow_tint);
  ground.material.opacity = Math.min(1, sh.shadow_strength * 0.8);
}

// try the asset under the light of the game scene; only the picture changes, nothing is saved in the project
let sceneLight = { ...NEUTRAL_LIGHT };
function tweakSceneLight() { if (S.light === 'game' && meshRoot) setGameLight(THREE, meshRoot, sceneLight); }
function sceneLightBox(P) {
  P.append(h('<p class="muted small"><b>Thử đèn như trong Unity</b><br>Nhập màu, cường độ Directional Light và màu môi trường của scene. Chỉ để xem, không lưu vào asset. Chưa mô phỏng đèn phụ.</p>'));
  const color = (label, value, set) => {
    const el = h(`<div class="row"><span>${label}</span><input type="color" value="${value}"></div>`);
    el.querySelector('input').oninput = (e) => { set(e.target.value); tweakSceneLight(); };
    P.append(el);
  };
  color('Màu đèn chính', sceneLight.light_color, (v) => { sceneLight.light_color = v; });
  const el = h(`<div class="slider"><span>Cường độ đèn chính</span><input type="range" min="0" max="3" step="0.05" value="${sceneLight.light_intensity}"><span class="v">${sceneLight.light_intensity.toFixed(2)}</span></div>`);
  const r = el.querySelector('input');
  r.oninput = () => { sceneLight.light_intensity = Number(r.value); el.querySelector('.v').textContent = sceneLight.light_intensity.toFixed(2); tweakSceneLight(); };
  P.append(el);
  color('Màu môi trường', sceneLight.ambient_color || '#80808c', (v) => { sceneLight.ambient_color = v; });
  const back = h('<p class="small"><button class="ghost">Về đèn chuẩn</button></p>');
  back.querySelector('button').onclick = () => { sceneLight = { ...NEUTRAL_LIGHT }; tweakSceneLight(); renderPanelSoon(); };
  P.append(back);
}

function panelShader(P) {
  const sh = { ...SHADER_DEFAULTS, ...(S.shader || {}) };
  P.append(h(`<p class="muted small">Đây là shader game dùng chung cho web và Unity. Bật "Ánh sáng game" để xem.</p>`));
  const mode = h(`<div class="row needs-draft"><span title="${esc(S.shaderHelp?.light_mode || '')}">Kiểu ánh sáng</span><select>
    <option value="baked">Vẽ sẵn trong texture</option><option value="cel">Cel động (theo đèn game)</option></select></div>`);
  const ms = mode.querySelector('select');
  ms.value = sh.light_mode || 'baked';
  ms.onchange = () => edit(['shader', 'set'], [`light_mode=${ms.value}`], { quiet: true });
  P.append(mode);
  P.append(h(`<p class="muted small">${sh.light_mode === 'cel'
    ? 'Cel động: texture chỉ giữ màu vẽ, không có lớp ánh sáng khối. Shader chia ánh sáng thành bậc theo hướng đèn trong game, dùng màu sáng và màu bóng trong palette của từng material. Bóng đổ rơi vào bậc tối.'
    : 'Vẽ sẵn: sáng tối đã vẽ trong texture, shader chỉ thêm bóng đổ ngả màu và viền bao. Không cần tính lại texture.'}</p>`));
  if (sh.light_mode === 'cel') {
    const auto = Object.values(S.cel || {})[0] || {};
    const b = h(`<div class="row needs-draft"><span title="${esc(S.shaderHelp?.cel_bands || '')}">${CEL_VN.cel_bands}</span><select>
      <option value="auto">Theo lớp vẽ (${auto.bands ?? 3})</option><option value="2">2 bậc</option><option value="3">3 bậc</option></select></div>`);
    const bs = b.querySelector('select');
    bs.value = sh.cel_bands == null ? 'auto' : String(sh.cel_bands);
    bs.onchange = () => { S.shader = { ...sh, cel_bands: bs.value === 'auto' ? null : Number(bs.value) }; tweakShader(); edit(['shader', 'set'], [`cel_bands=${bs.value}`], { reloadTex: false, quiet: true }); };
    P.append(b);
    for (const [k, rk] of [['cel_softness', 'softness'], ['cel_wrap', 'wrap'], ['cel_shadow_mix', null]]) {
      const v = sh[k] == null ? (auto[rk] ?? 0) : sh[k];
      const isAuto = rk && sh[k] == null;
      const el = h(`<div class="slider needs-draft"><span title="${esc(S.shaderHelp?.[k] || '')}">${esc(CEL_VN[k])}</span>
        <input type="range" min="0" max="1" step="0.05" value="${v}"><span class="v">${isAuto ? 'tự động' : Number(v).toFixed(2)}</span></div>`);
      const r = el.querySelector('input');
      r.oninput = () => { el.querySelector('.v').textContent = Number(r.value).toFixed(2); S.shader = { ...sh, [k]: Number(r.value) }; tweakShader(); };
      r.onchange = () => edit(['shader', 'set'], [`${k}=${r.value}`], { reloadTex: false, quiet: true });
      P.append(el);
      if (rk && !isAuto) {
        const back = h(`<p class="small"><button class="ghost">Về tự động</button></p>`);
        back.querySelector('button').onclick = () => edit(['shader', 'set'], [`${k}=auto`], { reloadTex: false, quiet: true });
        P.append(back);
      }
    }
  }
  if (S.light !== 'game') {
    const b = h('<p><button>Bật ánh sáng game</button></p>');
    b.querySelector('button').onclick = () => document.querySelector('#lightSeg button[data-light=game]')?.click();
    P.append(b);
  } else sceneLightBox(P);
  for (const k of Object.keys(SHADER_VN)) {
    const v = sh[k];
    const tip = esc(S.shaderHelp?.[k] || '');
    if (typeof v === 'string' || k.endsWith('_tint') || k.endsWith('_color')) {
      const el = h(`<div class="row needs-draft"><span title="${tip}">${esc(SHADER_VN[k])}</span><input type="color" value="${esc(v || '#000000')}"></div>`);
      const c = el.querySelector('input');
      c.oninput = () => { S.shader = { ...sh, [k]: c.value }; tweakShader(); };
      c.onchange = () => edit(['shader', 'set'], [`${k}=${c.value}`], { reloadTex: false, quiet: true });
      P.append(el);
    } else {
      const [mn, mx, stp] = SHADER_RANGE[k] || [0, 1, 0.05];
      const el = h(`<div class="slider needs-draft"><span title="${tip}">${esc(SHADER_VN[k])}</span>
        <input type="range" min="${mn}" max="${mx}" step="${stp}" value="${v}"><span class="v">${Number(v).toFixed(2)}</span></div>`);
      const r = el.querySelector('input');
      r.oninput = () => { el.querySelector('.v').textContent = Number(r.value).toFixed(2); S.shader = { ...sh, [k]: Number(r.value) }; tweakShader(); };
      r.onchange = () => edit(['shader', 'set'], [`${k}=${r.value}`], { reloadTex: false, quiet: true });
      P.append(el);
    }
  }
}

async function panelLibrary(P) {
  const mats = Object.keys(S.palettes);
  if (!S.lib) {
    P.append(h('<p class="muted">Đang tải thư viện…</p>'));
    try { S.lib = (await read(['material', 'list'])).materials || []; } catch (e) { P.innerHTML = esc(e.message); return; }
    if (S.tab !== 'library') return;
    P.innerHTML = '';
  }
  const target = h(`<div class="row needs-draft"><span>Áp vào</span><select>${mats.map((m) => `<option>${esc(m)}</option>`).join('')}${mats.length > 1 ? '<option value="all">tất cả material</option>' : ''}</select></div>`);
  P.append(target);
  P.append(h(`<p class="muted small">Áp một material thay palette, vân và thông số lớp cho material đó. Một lần hoàn tác là bỏ được.</p>`));
  for (const e of S.lib) {
    const el = h(`<div class="libitem"><div class="row"><b>${esc(e.label || e.name)}</b><span class="muted small">${esc(e.name)} · ${esc(e.group || '')}</span>
      <span class="grow"></span><button class="small needs-draft">Áp</button></div>
      <div class="chips">${ROLES.map((r) => `<span class="chip" title="${ROLE_VN[r]} ${esc(e.palette?.[r] || '')}" style="background:${esc(e.palette?.[r] || 'transparent')}"></span>`).join('')}</div>
      <div class="muted small">${esc(e.description || '')}</div></div>`);
    el.querySelector('button').onclick = () => edit(['material', 'apply', e.name], ['--set', S.set, '--material', target.querySelector('select').value]);
    P.append(el);
  }
  const save = h(`<div><h4>Lưu vào thư viện</h4><div class="row needs-draft">
    <select>${mats.map((m) => `<option>${esc(m)}</option>`).join('')}</select>
    <input placeholder="tên, vd. da_sa_thach_am" style="width:150px"><input placeholder="nhãn hiển thị" style="width:110px">
    <button>Lưu</button></div></div>`);
  save.querySelector('button').onclick = async () => {
    const [sel, name, label] = [save.querySelector('select').value, save.querySelectorAll('input')[0].value.trim(), save.querySelectorAll('input')[1].value.trim()];
    if (!/^[a-z0-9_]+$/.test(name)) { toast('Tên chỉ gồm chữ thường không dấu, số và _', true); return; }
    const r = await edit(['material', 'save-from'], ['--set', S.set, '--material', sel, '--as', name, ...(label ? ['--label', label] : [])], { reloadTex: false });
    if (r.ok) { S.lib = null; renderPanel(); }
  };
  P.append(save);
  await panelSmart(P, mats);
}

// the few numbers worth a slider in the layers of the standard library (std_*); the rest stays in the recipe
const LEVEL_VN = [['light', 'Nhẹ'], ['medium', 'Vừa'], ['heavy', 'Nhiều'], ['hard', 'Tương phản mạnh']];
const LIGHT_VN = [['mixed', 'Một hướng, mặt sau không tối'], ['one', 'Một hướng cố định'], ['view4', 'Bốn phía như nhau']];
const PICTURE_VN = [['stamp_gash_01', 'Vết nứt lớn'], ['stamp_break_01', 'Mảng đá vỡ'], ['stamp_rubble_01', 'Đống đá vụn'],
  ['stamp_diagonal_01', 'Vết nứt chéo, chỉ nét nứt'], ['stamp_slab_01', 'Mảng đá nứt 1 (nhẹ)'], ['stamp_slab_02', 'Mảng đá nứt 2 (nhẹ)'],
  ['van_da_mang_lon_xam', 'Vân đá: mảng lớn'], ['van_da_nut_cheo_xam', 'Vân đá: nứt chéo lớn'], ['van_da_mat_vat_canh_xam', 'Vân đá: mặt vát cạnh'],
  ['van_da_mang_nut_xam', 'Vân đá: mảng nứt (phóng lớn, dùng nhẹ)'], ['van_da_nut_day_xam', 'Vân đá: nứt dày (dùng nhẹ)'],
  ['van_da_lop_1_bac_xam', 'Vân đá: lớp 1 bậc (dùng ít)'], ['van_da_lop_nhieu_bac_xam', 'Vân đá: lớp nhiều bậc (dùng ít)']];
const STD_KNOBS = {
  std_form: [['radius', 'Độ rộng khối', 0.01, 0.3, 0.005, ' m'], ['breakup', 'Độ loang', 0, 1, 0.05]],
  std_part_tone: [['value', 'Lệch sáng tối', 0, 0.6, 0.01], ['warm', 'Lệch ấm lạnh', 0, 0.2, 0.005], ['seed', 'Kiểu chia', 1, 99, 1]],
  std_part_gradient: [['amount', 'Độ đậm', 0, 0.5, 0.01]],
  std_rust: [['tile', 'Cỡ vết', 0.3, 4, 0.1, ' m'], ['contrast', 'Tương phản', 0.5, 3, 0.1]],
  std_line: [['width', 'Độ rộng nét', 0.001, 0.03, 0.0005, ' m'], ['threshold', 'Chỉ lấy cạnh gắt', 0.1, 0.9, 0.01], ['break', 'Độ ngắt quãng', 0, 1, 0.05], ['glow', 'Quầng mềm', 0, 1, 0.05]],
  std_grain: [['period', 'Khoảng cách vân', 0.008, 0.12, 0.002, ' m'], ['amount', 'Độ đậm vân', 0, 0.8, 0.02], ['knots', 'Số mắt gỗ', 0, 5, 0.2]],
  std_glaze: [['amount', 'Đậm nhạt', 0, 0.5, 0.01], ['streaks', 'Vệt chảy', 0, 0.3, 0.005]],
  std_strokes: [['size', 'Cỡ mảng cọ', 0.02, 0.5, 0.005, ' m'], ['amount', 'Độ đậm', 0, 0.5, 0.01]],
  std_cover: [['coverage', 'Độ phủ', 0, 0.95, 0.01], ['min_width', 'Chừa mặt hẹp hơn', 0, 1.5, 0.02, ' m'], ['overhang', 'Rủ qua mép', 0, 0.2, 0.005, ' m']],
  chisel_light: [['light', 'Kiểu đèn', LIGHT_VN], ['azimuth', 'Hướng đèn', 0, 360, 5, '°'], ['vary', 'Lệch giữa các mặt', 0, 0.5, 0.02]],
  chisel_facets: [['light', 'Kiểu đèn', LIGHT_VN], ['most', 'Số mảng nhiều nhất mỗi mặt', 1, 9, 1], ['size', 'Cỡ mảng đẽo', 0.05, 1, 0.01, ' m'], ['cracks', 'Tỉ lệ cạnh thành nứt', 0, 1, 0.05], ['tone', 'Lệch sáng giữa mảng', 0, 0.3, 0.01], ['splits', 'Vết nứt thẳng từ mép, mỗi m²', 0, 20, 0.5], ['stamps', 'Vết nứt từ alpha, mỗi m²', 0, 6, 0.1], ['stamp_size', 'Chiều dài vết nứt', 0.05, 1, 0.01, ' m'], ['facet_seed', 'Kiểu chia', 1, 99, 1]],
  chisel_strokes: [['size', 'Cỡ nét cọ', 0.01, 0.15, 0.002, ' m'], ['cover', 'Độ dày nét', 0, 4, 0.05], ['amount', 'Lệch màu', 0, 3, 0.05], ['crisp', 'Mép nét rõ', 0, 1, 0.05], ['turn', 'Độ nghiêng', 0, 45, 1, '°'], ['seed', 'Kiểu rải', 1, 99, 1]],
  chisel_stamp: [['picture', 'Ảnh', PICTURE_VN], ['count', 'Số chỗ', 0, 6, 1], ['size', 'Cỡ', 0.1, 1.5, 0.05, ' m'], ['amount', 'Độ đậm', 0, 1.5, 0.05], ['turn', 'Độ nghiêng', 0, 45, 1, '°'], ['seed', 'Vị trí', 1, 99, 1]],
  chisel_grooves: [['light', 'Kiểu đèn', LIGHT_VN], ['width', 'Độ rộng nét mực', 0.001, 0.03, 0.0005, ' m'], ['shadow', 'Độ rộng bóng', 0, 0.1, 0.002, ' m'], ['crisp', 'Bóng rõ mép', 0, 1, 0.05], ['bevel', 'Độ rộng mép sáng', 0.002, 0.04, 0.001, ' m']],
  chisel_patches: [['light', 'Kiểu đèn', LIGHT_VN], ['amount', 'Độ đậm', 0, 1, 0.05], ['crisp', 'Độ sắc của mép', 0, 1, 0.05], ['size', 'Bề rộng ở góc', 0.02, 0.4, 0.005, ' m'], ['length', 'Chạy dọc cạnh', 0.05, 1.5, 0.01, ' m'], ['side', 'Dải dọc cạnh đứng', 0, 1, 0.05], ['count', 'Số góc mỗi mặt', 0, 6, 1], ['share', 'Tỉ lệ góc có sáng', 0, 1, 0.05], ['seed', 'Kiểu rải', 1, 99, 1]],
  chisel_patches_warm: [['light', 'Kiểu đèn', LIGHT_VN], ['amount', 'Độ đậm', 0, 1, 0.05], ['crisp', 'Độ sắc của mép', 0, 1, 0.05], ['lift', 'Sáng hơn đá', 0, 0.5, 0.01], ['warm', 'Ngả cam', 0, 0.15, 0.005], ['size', 'Bề rộng ở góc', 0.02, 0.4, 0.005, ' m'], ['length', 'Chạy dọc cạnh', 0.05, 1.5, 0.01, ' m'], ['side', 'Dải dọc cạnh đứng', 0, 1, 0.05], ['count', 'Số góc mỗi mặt', 0, 6, 1], ['share', 'Tỉ lệ góc có sáng', 0, 1, 0.05], ['seed', 'Kiểu rải', 1, 99, 1]],
  chisel_strip: [['level', 'Mức mẻ', LEVEL_VN], ['size', 'Bề rộng dải', 0.01, 0.2, 0.005, ' m'], ['amount', 'Độ đậm', 0, 1, 0.05], ['seed', 'Kiểu rải', 1, 99, 1]],
  chisel_edges: [['width', 'Độ rộng', 0.001, 0.03, 0.0005, ' m'], ['uneven', 'Rộng hẹp', 0, 1, 0.05], ['chips', 'Mẻ góc, mỗi m', 0, 10, 0.2], ['chip_size', 'Cỡ mẻ', 0.01, 0.2, 0.005, ' m'], ['seed', 'Kiểu mẻ', 1, 99, 1]],
};

// Smart material: the whole layer stack, saved once, put on another model after import + bake
async function panelSmart(P, mats) {
  P.append(h(`<h4 style="margin-top:14px">Smart material (cả chồng lớp)</h4>
    <p class="muted small">Lưu cả chồng lớp: thứ tự, blend, độ mờ, mask, palette, phong cách và các lớp ảnh tự sinh từ bake.
    Áp lên model mới đã bake là dựng lại cả chồng lớp và tính lại các lớp ảnh theo model đó. Áp sẽ thay chồng lớp hiện tại; một lần hoàn tác là bỏ được.</p>`));
  if (!S.smart) {
    try { S.smart = (await read(['smart', 'list'])).smart_materials || []; } catch (e) { P.append(h(`<p class="muted">${esc(e.message)}</p>`)); return; }
    if (S.tab !== 'library') return;
  }
  if (!S.smart.length) P.append(h('<p class="muted small">Chưa có smart material nào.</p>'));
  for (const e of S.smart) {
    const slots = e.slots || [];
    const el = h(`<div class="libitem"><div class="row"><b>${esc(e.label || e.name)}</b>
      <span class="muted small">${esc(e.name)} · ${e.layers} lớp, ${e.generated_layers} lớp tự sinh</span>
      <span class="grow"></span><button class="small needs-draft">Áp cả chồng</button></div>
      ${slots.map((sl) => `<div class="row small"><span class="chips">${ROLES.map((r) => `<span class="chip" title="${ROLE_VN[r]}" style="background:${esc(e.palettes?.[sl]?.[r] || 'transparent')}"></span>`).join('')}</span>
        <span class="muted">${esc(sl)} →</span><select data-slot="${esc(sl)}">${mats.map((m) => `<option>${esc(m)}</option>`).join('')}</select></div>`).join('')}
      ${slots.length === 1 && mats.length > 1 ? '<label class="small needs-draft"><input type="checkbox" class="one" checked> chỉ thay material đã chọn, giữ lớp của material khác</label>' : ''}
      <div class="row small needs-draft"><span>Cỡ chi tiết</span><select class="scale"><option value="auto">theo cỡ model</option><option value="1">giữ như lúc lưu</option></select></div>
      <div class="muted small">${esc(e.description || '')}</div></div>`);
    const sels = [...el.querySelectorAll('select[data-slot]')];
    sels.forEach((sel, i) => { const same = mats.indexOf(slots[i]); sel.value = mats[same >= 0 ? same : Math.min(i, mats.length - 1)]; });
    el.querySelector('button').onclick = async () => {
      const one = el.querySelector('.one')?.checked;
      const what = one ? `các lớp của material ${sels[0].value}` : `cả chồng lớp của set ${S.set}`;
      if (!(await askConfirm(`Thay ${what} bằng "${e.label || e.name}"?`))) return;
      const map = sels.map((sel) => `${sel.dataset.slot}=${sel.value}`).join(',');
      const r = await edit(['smart', 'apply', e.name], ['--set', S.set, ...(one ? ['--to', sels[0].value] : ['--map', map]), '--scale', el.querySelector('.scale').value]);
      if (r.ok) renderPanel();
    };
    P.append(el);
  }
  const save = h(`<div><div class="row needs-draft">
    <input placeholder="tên, vd. da_co_dia_hinh" style="width:150px"><input placeholder="nhãn hiển thị" style="width:110px">
    <button>Lưu cả chồng lớp</button></div>
    <label class="small muted"><input type="checkbox"> giữ cả ảnh vẽ tay theo UV (chỉ đúng với model cùng UV)</label></div>`);
  save.querySelector('button').onclick = async () => {
    const [name, label] = [...save.querySelectorAll('input')].slice(0, 2).map((x) => x.value.trim());
    if (!/^[a-z0-9_]+$/.test(name)) { toast('Tên chỉ gồm chữ thường không dấu, số và _', true); return; }
    const args = ['--set', S.set, '--as', name, ...(label ? ['--label', label] : [])];
    if (save.querySelector('input[type=checkbox]').checked) args.push('--keep-uv');
    let r = await edit(['smart', 'save-from'], args, { reloadTex: false });
    if (!r.ok && /already exists/.test(r.result?.message || '') && await askConfirm(`Đã có "${name}". Ghi đè?`)) {
      r = await edit(['smart', 'save-from'], [...args, '--force'], { reloadTex: false });
    }
    const res = r.result || {};
    if (r.ok) {
      const dropped = (res.dropped || []).map((d) => d.name).join(', ');
      toast(`Đã lưu ${res.layers} lớp (${(res.generated_layers || []).length} lớp tự sinh)` + (dropped ? `. Không lưu: ${dropped}` : ''));
      S.smart = null; renderPanel();
    }
  };
  P.append(save);
}

function panelHistory(P) {
  const hist = [...S.history].reverse();
  const top = h(`<div class="row needs-draft"><button class="primary" ${hist.length ? '' : 'disabled'}>Hoàn tác thay đổi cuối</button>
    <span class="muted small">${hist.length} thay đổi</span></div>`);
  top.querySelector('button').onclick = () => doUndo(1);
  P.append(top);
  P.append(h('<p class="muted small">Gồm cả sửa lớp, màu, vùng, nét, vân đá, phong cách, việc của agent và lệnh trong terminal.</p>'));
  hist.forEach((x, i) => {
    const el = h(`<div class="hist"><span class="n">${x.n}</span><span>${esc(x.op)}</span><span class="t">${esc(fmtTime(x.time))}</span></div>`);
    if (i > 0) {
      const b = h(`<button class="small needs-draft" title="Hoàn tác ${i + 1} thay đổi, về ngay sau bước này">Về đây</button>`);
      b.onclick = async () => (await askConfirm(`Hoàn tác ${i} thay đổi mới hơn bước ${x.n}?`)) && doUndo(i);
      el.append(b);
    }
    P.append(el);
  });
  const log = S.status?.lock_log || [];
  if (log.length) {
    P.append(h('<h4>Chốt và mở chốt</h4>'));
    for (const x of [...log].reverse()) P.append(h(`<div class="hist"><span>${x.action === 'lock' ? `Chốt bản #${esc(x.n)}` : `Mở chốt bản #${esc(x.n ?? '?')}`}</span><span class="muted">${x.by === 'web' ? 'trên trang này' : 'trong terminal'}</span><span class="t">${esc(fmtTime(x.time))}</span></div>`));
  }
  panelExport(P);
}

async function doExport(target, unityId = null) {
  const label = target === 'web' ? 'web' : (unityId ? `Unity (${unityId})` : 'Unity');
  toast(`Đang xuất cho ${label}…`);
  setBusy(1);
  try {
    const r = await API.read(['export', target], unityId ? ['--target', unityId] : []);
    if (r && r.ok !== false && unityId) {
      const changed = (r.added || []).length + (r.updated || []).length;
      const names = [...(r.added || []), ...(r.updated || [])].map((x) => x.split('/').pop()).join(', ');
      toast(changed ? `Đã cập nhật ${unityId} trong Unity: ${names}. ${(r.unchanged || []).length} file giữ nguyên.`
        : `Không có gì đổi: ${unityId} trong Unity đã giống bản này.`);
      S.lastExport = { target: `unity:${unityId}`, where: r.asset_dir, state: r.state, time: new Date().toISOString() };
      if (S.tab === 'history') renderPanel();
      return;
    }
    if (!r || r.ok === false) { toast(errText(r), true); return; }
    const where = target === 'unity' && r.zip ? r.zip : r.dir;
    const draft = r.state && r.state !== 'locked' ? ' (bản nháp, chưa chốt)' : '';
    toast(`Đã xuất cho ${label}${draft}: ${where}`);
    S.lastExport = { target, where, state: r.state, time: new Date().toISOString() };
    if (S.tab === 'history') renderPanel();
  } catch (e) { toast(e.message, true); } finally { setBusy(-1); }
}

function panelExport(P) {
  P.append(h('<h4>Xuất cho game</h4>'));
  const row = h(`<div class="row"><button class="${S.locked ? 'primary' : ''}">Xuất cho web</button><button>Xuất cho Unity</button></div>`);
  const [bw, bu] = row.querySelectorAll('button');
  bw.onclick = () => doExport('web');
  bu.onclick = () => doExport('unity');
  P.append(row);
  P.append(h(`<p class="muted small">${S.locked ? 'Xuất bản đã chốt' : 'Chưa chốt: xuất bản nháp hiện tại'} vào thư mục <code>export</code> của project. Web: glb, texture và material three.js. Unity: FBX, texture, shader, script nhập và file zip.</p>`));
  if (S.lastExport) P.append(h(`<p class="small">Lần xuất gần nhất: ${esc(S.lastExport.target)} · <code>${esc(S.lastExport.where)}</code></p>`));
  panelUnityTargets(P);
}

// Unity targets: each one ties this project to one Unity project folder and one asset id, so an export
// never goes by whichever project was open last; it updates the files in place and keeps their GUIDs.
async function panelUnityTargets(P) {
  const box = h('<div><h4>Xuất thẳng vào project Unity</h4><p class="muted small">Đang mở: <code></code></p><div class="ut-list small muted">Đang đọc…</div></div>');
  box.querySelector('code').textContent = S.info?.project_path || '';
  P.append(box);
  const list = box.querySelector('.ut-list');
  const r = await API.read(['unity', 'targets']);
  list.textContent = '';
  const targets = (r && r.targets) || [];
  if (!targets.length) list.append(h('<p class="muted small">Chưa liên kết project Unity nào.</p>'));
  for (const t of targets) {
    const row = h('<div class="row"><span class="grow"><b></b> → <code></code></span><button class="primary">Xuất vào Unity</button><button>Bỏ liên kết</button></div>');
    row.querySelector('b').textContent = t.id;
    row.querySelector('code').textContent = t.unity;
    const [bx, bu] = row.querySelectorAll('button');
    bx.onclick = () => doExport('unity', t.id);
    bu.onclick = async () => {
      const u = await API.read(['unity', 'unlink'], ['--id', t.id]);
      if (!u || u.ok === false) toast(errText(u), true); else renderPanel();
    };
    list.append(row);
  }
  const form = h(`<div class="col small"><label>Thư mục project Unity (có Assets và ProjectSettings)<input type="text" placeholder="D:/Unity/MyGame"></label>
    <label>Mã asset (tên thư mục trong Assets/HandPaint/Assets)<input type="text"></label><button>Liên kết</button></div>`);
  const [iu, ii] = form.querySelectorAll('input');
  ii.value = (S.info?.name || '').replace(/[^A-Za-z0-9_-]/g, '_');
  form.querySelector('button').onclick = async () => {
    const args = ['--unity', iu.value.trim(), '--id', ii.value.trim()];
    const u = await API.read(['unity', 'link'], args);
    if (!u || u.ok === false) { toast(errText(u), true); return; }
    toast(`Đã liên kết ${u.id} → ${u.unity}`);
    renderPanel();
  };
  box.append(form);
}

function doUndo(steps) {
  if (S.locked) { toast('Material đã chốt: mở chốt trước khi hoàn tác.', true); return; }
  return edit(['undo'], ['--set', S.set, '--steps', String(steps)]);
}

// ------------------------------------------------------------------ 3D view
const view = $('#view');
const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.shadowMap.enabled = true;
view.append(renderer.domElement);
const scene = new THREE.Scene();
scene.background = new THREE.Color(0x2a2623);
const camera = new THREE.PerspectiveCamera(28, 1, 0.01, 200);
const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = false; // the camera must not drift or bounce
controls.screenSpacePanning = true;
const hemi = new THREE.HemisphereLight(0xfff3dd, 0x5a4c3e, 1.3);
const sun = new THREE.DirectionalLight(0xfff0d6, 2.2);
sun.castShadow = true;
sun.shadow.mapSize.set(2048, 2048);
scene.add(hemi, sun);
const ground = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.ShadowMaterial({ opacity: 0.28 }));
ground.rotation.x = -Math.PI / 2;
ground.receiveShadow = true;
scene.add(ground);
const overlay = new THREE.Group();
scene.add(overlay);

let meshRoot = null;
const meshes = [];
const textures = {}; // set name -> THREE.Texture
let box = new THREE.Box3(), center = new THREE.Vector3(), diag = 1;
const setOfMaterial = {};

function resize() {
  const w = view.clientWidth, hh = view.clientHeight;
  renderer.setSize(w, hh, false);
  renderer.domElement.style.width = w + 'px';
  renderer.domElement.style.height = hh + 'px';
  camera.aspect = w / Math.max(1, hh);
  camera.updateProjectionMatrix();
  if (S.tool === 'crack') crackTool.resized();
}
window.addEventListener('resize', resize);
if (window.ResizeObserver) { let rq = 0; const viewObs = new ResizeObserver(() => { cancelAnimationFrame(rq); rq = requestAnimationFrame(resize); }); viewObs.observe(view); }

function gameCamera() {
  // close to the iso_game camera: 45° around, about 35° down
  const dist = diag * 2.3;
  const az = THREE.MathUtils.degToRad(45), el = THREE.MathUtils.degToRad(35);
  camera.position.set(center.x + dist * Math.cos(el) * Math.sin(az), center.y + dist * Math.sin(el), center.z + dist * Math.cos(el) * Math.cos(az));
  controls.target.copy(center);
  controls.update();
}
$('#resetCam').onclick = () => { if (S.tool === 'crack' && crackTool.state.cam) setTool('orbit'); gameCamera(); };

function applyMaterials() {
  const sh = { ...SHADER_DEFAULTS, ...(S.shader || {}) };
  const game = S.light === 'game';
  for (const m of meshes) {
    const set = setOfMaterial[m.userData.matName] || S.set;
    const map = textures[set] || null;
    // game: the same material the game uses (painted colour + tinted cast shadows + outline)
    const mat = game && map
      ? createPaintedMaterial(THREE, map, sh, (S.cel || {})[m.userData.matName] || Object.values(S.cel || {})[0] || null)
      : new THREE.MeshBasicMaterial({ map, color: map ? 0xffffff : 0x888888 });
    if (m.material) m.material.dispose();
    m.material = mat;
    m.castShadow = m.receiveShadow = game;
    if (!m.userData.hull) m.userData.hull = createOutline(THREE, m, sh);
  }
  if (meshRoot) { updateHandpaint(THREE, meshRoot, sh); setGameLight(THREE, meshRoot, sceneLight); }
  for (const m of meshes) if (m.userData.hull) m.userData.hull.visible = game && sh.outline_opacity > 0 && sh.outline_width_px > 0;
  setupShadowLight(THREE, renderer, sun, sh);
  ground.material.color.set(sh.shadow_tint);
  ground.material.opacity = Math.min(1, sh.shadow_strength * 0.8);
  ground.visible = game;
}

function loadTex(url) {
  return new Promise((res, rej) => new THREE.TextureLoader().load(url, (t) => {
    t.flipY = false; // glTF UVs
    t.colorSpace = THREE.SRGBColorSpace;
    t.anisotropy = 4;
    res(t);
  }, undefined, () => rej(new Error('không tải được texture'))));
}

async function loadTextures() {
  if (!S.set) return;
  setBusy(1);
  try {
    const sets = (S.status?.sets || []).map((x) => x.name);
    const flat = celMode();
    for (const s of sets) {
      let ch = s === S.set ? S.channel : 'final';
      if (flat && ch === 'final') ch = 'flat'; // cel: the shader lights the flat paint
      const t = await loadTex(await API.texSrc(s, ch, S.rev));
      if (textures[s]) textures[s].dispose();
      textures[s] = t;
    }
    S.texFlat = flat;
    S.albedoImg = textures[S.set]?.image || null;
    S.regionImg = null; // reloaded on next pick
    applyMaterials();
    if (S.sel.length) highlightSelection();
  } catch (e) {
    toast(e.message, true);
  } finally { setBusy(-1); }
}

async function loadMesh() {
  const gltf = await new Promise((res, rej) => new GLTFLoader().load(API.meshURL(), res, undefined, rej));
  meshRoot = gltf.scene;
  meshRoot.traverse((o) => { if (o.isMesh) { o.userData.matName = o.material?.name || ''; meshes.push(o); } });
  scene.add(meshRoot);
  meshRoot.updateMatrixWorld(true);
  box = new THREE.Box3().setFromObject(meshRoot);
  box.getCenter(center);
  diag = box.getSize(new THREE.Vector3()).length();
  ground.scale.set(diag * 4, diag * 4, 1);
  ground.position.set(center.x, box.min.y - 0.001, center.z);
  sun.position.set(center.x - diag * 1.6, center.y + diag * 1.9, center.z - diag * 1.6); // behind-left of the iso view, same as hp preview --light game
  sun.target.position.copy(center); scene.add(sun.target);
  const sc = sun.shadow.camera; sc.left = sc.bottom = -diag; sc.right = sc.top = diag; sc.near = 0.01; sc.far = diag * 8; sc.updateProjectionMatrix();
  camera.near = diag / 200; camera.far = diag * 50; camera.updateProjectionMatrix();
  gameCamera();
}

function loop() { renderer.render(scene, camera); requestAnimationFrame(loop); }

// gltf (Y up) <-> Blender object space (Z up): blender = (x, -z, y)
const toBlender = (v) => [v.x, -v.z, v.y];
const fromBlender = (p) => new THREE.Vector3(p[0], p[2], -p[1]);

const ray = new THREE.Raycaster();
function hitAt(ev) {
  const r = renderer.domElement.getBoundingClientRect();
  const ndc = new THREE.Vector2(((ev.clientX - r.left) / r.width) * 2 - 1, -((ev.clientY - r.top) / r.height) * 2 + 1);
  ray.setFromCamera(ndc, camera);
  const hit = ray.intersectObjects(meshes, false)[0];
  if (!hit) return null;
  const local = hit.object.worldToLocal(hit.point.clone());
  return { point: hit.point, local, uv: hit.uv, object: hit.object };
}

// ------------------------------------------------------------------ tools
function setTool(t) {
  S.tool = t;
  crackTool.setActive(false);
  document.querySelectorAll('#tools [data-tool]').forEach((b) => b.classList.toggle('on', b.dataset.tool === t));
  $('#brushBar').hidden = t !== 'brush';
  if (t === 'brush') { if (!BR.loaded) loadBrushes(); onModeChange(); }
  controls.mouseButtons = t === 'brush'
    ? { LEFT: -1, MIDDLE: THREE.MOUSE.DOLLY, RIGHT: THREE.MOUSE.ROTATE }
    : { LEFT: THREE.MOUSE.ROTATE, MIDDLE: THREE.MOUSE.DOLLY, RIGHT: THREE.MOUSE.PAN };
  const hints = {
    orbit: 'Kéo chuột trái để xoay, chuột phải để dời, cuộn để zoom.',
    pick: 'Bấm lên mesh để chọn một vùng. Shift + bấm để chọn thêm. Kéo vẫn xoay được.',
    ink: 'Bấm gần một nét mực (cạnh khối) để chọn nó. Nét đã tắt hiện màu xám.',
    brush: 'Kéo chuột trái để tô, chuột phải để xoay. Mỗi lần thả tay là một nét, hoàn tác được.',
    crack: 'Kéo từ miệng vết nứt vào trong. Chuột phải để xoay. Khớp ảnh mẫu trước nếu muốn tô theo ảnh.',
  };
  $('#hint').textContent = hints[t];
  if (t !== 'pick') { S.sel = []; clearHighlight(); }
  if (t !== 'ink') { S.inkSel = null; }
  if (t === 'ink') loadStrokes(); else drawInkOverlay();
  if (t === 'crack') crackTool.setActive(true); // sets its own mouse buttons
  if (t !== 'pick' && t !== 'ink') $('#inspector').hidden = true;
}
document.querySelectorAll('#tools [data-tool]').forEach((b) => { b.onclick = () => setTool(b.dataset.tool); });

let down = null, painting = null;
renderer.domElement.addEventListener('pointerdown', (ev) => {
  down = { x: ev.clientX, y: ev.clientY, button: ev.button };
  if (S.tool === 'crack') { crackTool.down(ev); return; }
  if (S.tool === 'brush' && ev.button === 0 && S.eyedrop) {
    S.eyedrop = false; $('#brushPick').classList.remove('on');
    const hit = hitAt(ev);
    if (hit) {
      const c = sampleAlbedo([hit.uv.x, 1 - hit.uv.y]);
      $('#brushColor').value = c; $('#brushRole').value = '';
      if ($('#brushMode').value !== 'paint') { $('#brushMode').value = 'paint'; $('#brushMode').onchange?.(); }
      toast('Đã lấy màu ' + c);
    }
    down = null; return;
  }
  if (S.tool === 'brush' && ev.button === 0) {
    if (S.locked) { toast('Material đã chốt: mở chốt trước khi tô.', true); return; }
    renderer.domElement.setPointerCapture(ev.pointerId);
    startStroke(ev);
  }
});
renderer.domElement.addEventListener('pointermove', (ev) => { if (S.tool === 'crack') crackTool.move(ev); else if (painting) addPaintPoint(ev); });
renderer.domElement.addEventListener('pointerup', async (ev) => {
  const moved = down ? Math.hypot(ev.clientX - down.x, ev.clientY - down.y) : 99;
  const btn = down?.button; down = null;
  if (S.tool === 'crack') return crackTool.up(ev, moved);
  if (painting) { const p = painting; painting = null; return finishStroke(p); }
  if (moved > 4 || btn !== 0) return;
  if (S.tool === 'pick') return pickRegion(ev);
  if (S.tool === 'ink') return pickInk(ev);
});

// --- brush
const BR = { presets: {}, tips: {}, loaded: false };
const strokeCanvas = document.createElement('canvas');
strokeCanvas.className = 'strokeCanvas';
view.append(strokeCanvas);
const sctx = strokeCanvas.getContext('2d');
function sizeStrokeCanvas() {
  const r = view.getBoundingClientRect();
  if (strokeCanvas.width !== Math.round(r.width) || strokeCanvas.height !== Math.round(r.height)) {
    strokeCanvas.width = Math.round(r.width); strokeCanvas.height = Math.round(r.height);
  }
}
const crackTool = createCrackTool({ THREE, S, API, $, h, esc, view, camera, controls, renderer, overlay, meshes, hitAt, toBlender, fromBlender,
  edit, toast, setBusy, errText, resize, canvas2d: () => sctx, size2d: () => { sizeStrokeCanvas(); strokeCanvas.style.opacity = '1'; },
  diag: () => diag, startCamera: () => gameCamera() });
if (!API.cameras) $('#tools [data-tool="crack"]').hidden = true; // the demo page has no server to compute cracks
function brushRadius() { return parseFloat($('#brushSize').value) / 100; }
function brushPreset() { return BR.presets[$('#brushPreset').value] || null; }
$('#brushSize').oninput = () => { $('#brushSizeV').textContent = $('#brushSize').value + ' cm'; };

async function loadBrushes(select) {
  if (!API.brushes) { $('#brushPreset').disabled = true; return; }
  try {
    const d = await API.brushes();
    if (!d.ok) return;
    BR.presets = Object.fromEntries(d.brushes.map((b) => [b.name, b]));
    const sel = $('#brushPreset');
    sel.innerHTML = '<option value="">Tròn trơn</option>' + d.brushes.map((b) =>
      `<option value="${esc(b.name)}">${esc(b.label || b.name)}</option>`).join('');
    if (select && BR.presets[select]) sel.value = select;
    BR.loaded = true;
    onPresetChange();
  } catch (e) { /* the page still paints with the round brush */ }
}
function onPresetChange() {
  const b = brushPreset();
  const img = $('#brushTipImg');
  if (b && API.tipSrc) { img.src = API.tipSrc(b.tip); img.hidden = false; } else { img.hidden = true; }
  if (b) {
    $('#brushHard').value = Math.round((b.hardness ?? 0.6) * 100);
    $('#brushFlow').value = Math.round((b.flow ?? 1) * 100);
    $('#brushSpacing').value = Math.round((b.spacing ?? 0.25) * 100);
  } else { $('#brushHard').value = 60; $('#brushFlow').value = 100; $('#brushSpacing').value = 25; }
}
$('#brushPreset').onchange = onPresetChange;
function onModeChange() {
  const m = $('#brushMode').value;
  const carve = m === 'carve' || m === 'restore';
  $('#brushTargetL').hidden = !carve;
  $('#brushColorGroup').style.display = m === 'paint' ? '' : 'none';
  if (carve) {
    const cur = $('#brushTarget').value;
    $('#brushTarget').innerHTML = [...S.layers].reverse().map((l) =>
      `<option value="${esc(l.id)}">${esc(l.name)} (${esc(TYPE_VN[l.type] || l.type)})</option>`).join('');
    if (cur && S.layers.some((l) => l.id === cur)) $('#brushTarget').value = cur;
  }
}
$('#brushMode').onchange = onModeChange;
$('#brushTipImport').onclick = () => { if (!API.importTip) return toast('Bản xem thử không thêm được đầu cọ.', true); $('#brushTipFile').click(); };
$('#brushTipFile').onchange = async () => {
  const f = $('#brushTipFile').files[0];
  $('#brushTipFile').value = '';
  if (!f) return;
  const name = (prompt('Tên đầu cọ mới', f.name.replace(/\.[^.]+$/, '')) || '').trim();
  if (!name) return;
  const r = await API.importTip(f, name);
  if (!r.ok) return toast(errText(r), true);
  toast(`Đã thêm đầu cọ "${name}".`);
  await loadBrushes(r.result?.preset || r.result?.tip || r.preset || r.tip);
};

// live preview: tint the tip and stamp it on a 2D layer over the view while dragging
async function tipMask(name) {
  if (BR.tips[name]) return BR.tips[name];
  const img = await new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = rej; i.src = API.tipSrc(name); });
  const c = document.createElement('canvas'); c.width = img.width; c.height = img.height;
  const x = c.getContext('2d'); x.drawImage(img, 0, 0);
  const d = x.getImageData(0, 0, c.width, c.height);
  for (let k = 0; k < d.data.length; k += 4) { d.data[k + 3] = d.data[k]; d.data[k] = d.data[k + 1] = d.data[k + 2] = 255; }
  x.putImageData(d, 0, 0);
  BR.tips[name] = c;
  return c;
}
function tinted(mask, color) {
  const c = document.createElement('canvas'); c.width = mask.width; c.height = mask.height;
  const x = c.getContext('2d');
  x.fillStyle = color; x.fillRect(0, 0, c.width, c.height);
  x.globalCompositeOperation = 'destination-in'; x.drawImage(mask, 0, 0);
  return c;
}
function previewColor() {
  const m = $('#brushMode').value;
  if (m === 'erase' || m === 'carve') return 'rgba(255,80,80,1)';
  if (m === 'restore') return 'rgba(80,200,255,1)';
  return $('#brushRole').value ? '#f0d890' : $('#brushColor').value;
}
function screenRadius(hit) {
  const r = brushRadius();
  const p0 = hit.point.clone().project(camera);
  const right = new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld, 0).multiplyScalar(r);
  const p1 = hit.point.clone().add(right).project(camera);
  return Math.max(1, Math.hypot(p1.x - p0.x, p1.y - p0.y) * strokeCanvas.width / 2);
}
function stampPreview(hit, ev) {
  const rect = view.getBoundingClientRect();
  const x = ev.clientX - rect.left, y = ev.clientY - rect.top;
  const rad = screenRadius(hit);
  const last = painting.lastPx;
  const stepPx = Math.max(1, rad * 2 * parseFloat($('#brushSpacing').value) / 100);
  const pts = [];
  if (!last) pts.push([x, y]);
  else {
    const d = Math.hypot(x - last[0], y - last[1]);
    if (d < stepPx) return;
    const n = Math.floor(d / stepPx);
    for (let k = 1; k <= n; k++) pts.push([last[0] + (x - last[0]) * k / n, last[1] + (y - last[1]) * k / n]);
  }
  sctx.globalAlpha = Math.min(1, parseFloat($('#brushFlow').value) / 100 * 0.9);
  for (const [px, py] of pts) {
    if (painting.stamp) {
      sctx.save(); sctx.translate(px, py);
      const b = brushPreset();
      const aj = b?.angle_jitter || 0;
      sctx.rotate((b?.angle || 0) * Math.PI / 180 + (Math.random() * 2 - 1) * aj * Math.PI);
      const sj = 1 - (b?.size_jitter || 0) * 0.6 * Math.random();
      if (b?.flip && Math.random() < 0.5) sctx.scale(-1, 1);
      const st = painting.stamps?.length ? painting.stamps[Math.floor(Math.random() * painting.stamps.length)] : painting.stamp;
      sctx.drawImage(st, -rad * sj, -rad * sj, rad * 2 * sj, rad * 2 * sj);
      sctx.restore();
    } else {
      sctx.fillStyle = previewColor();
      sctx.beginPath(); sctx.arc(px, py, rad, 0, Math.PI * 2); sctx.fill();
    }
  }
  painting.lastPx = [x, y];
}

function addPaintPoint(ev) {
  const hit = hitAt(ev);
  if (!hit) return;
  stampPreview(hit, ev);
  const b = toBlender(hit.local);
  const last = painting.pts[painting.pts.length - 1];
  if (last && Math.hypot(b[0] - last[0], b[1] - last[1], b[2] - last[2]) < brushRadius() * 0.35) return;
  painting.pts.push(b.map((x) => +x.toFixed(4)));
  // pen pressure; a mouse reports 0.5 while pressed, which we treat as full
  if (ev.pointerType === 'pen' && ev.pressure > 0) painting.pen = true;
  painting.press.push(+(ev.pointerType === 'pen' ? Math.min(1, Math.max(0.05, ev.pressure || 0)) : 1).toFixed(3));
}
async function startStroke(ev) {
  sizeStrokeCanvas();
  sctx.clearRect(0, 0, strokeCanvas.width, strokeCanvas.height);
  strokeCanvas.style.opacity = String(parseFloat($('#brushOpacity').value) / 100);
  painting = { pts: [], press: [], pen: false, lastPx: null, stamp: null };
  const b = brushPreset();
  if (b && API.tipSrc) {
    const p = painting;
    tipMask(b.tip).then((m) => { p.stamp = tinted(m, previewColor()); }).catch(() => {});
    if (b.tips?.length > 1) Promise.all(b.tips.map(tipMask)).then((ms) => { p.stamps = ms.map((m) => tinted(m, previewColor())); }).catch(() => {});
  }
  addPaintPoint(ev);
}
async function finishStroke(p) {
  const clear = () => sctx.clearRect(0, 0, strokeCanvas.width, strokeCanvas.height);
  if (!p.pts.length) return clear();
  const m = $('#brushMode').value;
  const s = { space: 'pos', points: p.pts, radius: brushRadius(), opacity: parseFloat($('#brushOpacity').value) / 100,
    hardness: parseFloat($('#brushHard').value) / 100 };
  const b = brushPreset();
  if (b) {
    s.brush = b.name;
    s.flow = parseFloat($('#brushFlow').value) / 100;
    s.spacing = Math.max(0.05, parseFloat($('#brushSpacing').value) / 100);
    s.seed = Math.floor(Math.random() * 100000);
    if (p.pen && $('#brushPressure').checked && p.press.length === p.pts.length) s.pressure = p.press;
  }
  if ($('#brushMirror').value) s.mirror = $('#brushMirror').value;
  try {
    if (m === 'carve' || m === 'restore') {
      const target = $('#brushTarget').value;
      if (!target) return toast('Chọn layer cần khoét.', true);
      s[m === 'carve' ? 'erase' : 'restore'] = true;
      await edit(['paint'], ['--set', S.set, '--strokes', JSON.stringify([s]), '--carve', target], { quiet: true });
      return;
    }
    if (m === 'erase') s.erase = true;
    else if ($('#brushRole').value) s.role = $('#brushRole').value;
    else s.color = $('#brushColor').value;
    const paintLayer = [...S.layers].reverse().find((l) => l.type === 'paint');
    await edit(['paint'], ['--set', S.set, '--strokes', JSON.stringify([s]), ...(paintLayer ? ['--layer', paintLayer.id] : ['--name', 'tô tay'])], { quiet: true });
  } finally { clear(); }
}

// --- regions
async function ensureRegionImg() {
  if (S.regionImg) return S.regionImg;
  const src = await API.texSrc(S.set, 'regions', S.rev);
  const img = await new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = rej; i.src = src; });
  const c = document.createElement('canvas'); c.width = img.width; c.height = img.height;
  const ctx = c.getContext('2d', { willReadFrequently: true }); ctx.drawImage(img, 0, 0);
  S.regionImg = { w: img.width, h: img.height, data: ctx.getImageData(0, 0, img.width, img.height).data };
  return S.regionImg;
}

async function pickRegion(ev) {
  const hit = hitAt(ev);
  if (!hit) { S.sel = []; clearHighlight(); $('#inspector').hidden = true; return; }
  const u = hit.uv.x, v = 1 - hit.uv.y;
  let info;
  try { info = await read(['inspect'], ['--set', S.set, '--uv', `${u.toFixed(5)},${v.toFixed(5)}`]); } catch (e) { toast(e.message, true); return; }
  if (!info.inside) return;
  if (S.mergeFrom) {
    const from = S.mergeFrom; S.mergeFrom = null;
    if (from.includes(info.region)) { toast('Chọn một viên khác để gộp vào'); return; }
    await edit(['region', 'update'], [from.join(','), '--set', S.set, '--merge-into', info.region]);
    S.sel = []; clearHighlight(); $('#inspector').hidden = true;
    return;
  }
  const entry = { ...info, uvPix: [hit.uv.x, hit.uv.y] };
  if (ev.shiftKey && S.sel.length) {
    const i = S.sel.findIndex((x) => x.region === info.region);
    if (i >= 0) S.sel.splice(i, 1); else S.sel.push(entry);
  } else S.sel = [entry];
  await highlightSelection();
  showRegionInspector();
}

function sampleAlbedo(uvPix) {
  const img = S.albedoImg;
  if (!img) return '#888888';
  const c = document.createElement('canvas'); c.width = 1; c.height = 1;
  const ctx = c.getContext('2d');
  ctx.drawImage(img, Math.floor(uvPix[0] * img.width), Math.floor(uvPix[1] * img.height), 1, 1, 0, 0, 1, 1);
  const d = ctx.getImageData(0, 0, 1, 1).data;
  return '#' + [d[0], d[1], d[2]].map((x) => x.toString(16).padStart(2, '0')).join('');
}

function showRegionInspector() {
  const I = $('#inspector');
  if (!S.sel.length) { I.hidden = true; return; }
  const a = S.sel[S.sel.length - 1];
  const ids = S.sel.map((x) => x.region);
  const ov = a.override || {};
  const start = ov.color || sampleAlbedo(a.uvPix);
  I.hidden = false;
  I.innerHTML = `<h3>${S.sel.length > 1 ? `${S.sel.length} vùng` : `Vùng ${esc(a.region)}`}</h3>
    <div class="small muted">${esc(a.material)} · khe gần nhất ${a.joint_dist_m ?? '?'} m</div>
    ${ov.color || ov.role || ov.merge_into ? `<div class="small">Đang sửa: ${ov.color ? `<span class="chip" style="background:${esc(ov.color)}"></span> ${esc(ov.color)}` : ''}${ov.role ? ` màu ${esc(ROLE_VN[ov.role])}` : ''}${ov.merge_into ? ` gộp vào ${esc(ov.merge_into)}` : ''}</div>` : ''}
    <div class="row needs-draft" style="margin-top:8px"><input type="color" id="rColor" value="${esc(start)}"><button class="primary" id="rApply">Đổi màu</button></div>
    <div class="row needs-draft" style="margin-top:6px"><span class="small">hoặc theo palette</span>
      <select id="rRole">${ROLES.filter((r) => r !== 'ink').map((r) => `<option value="${r}">${ROLE_VN[r]}</option>`).join('')}</select><button id="rRoleGo">Dùng</button></div>
    <div class="row needs-draft" style="margin-top:6px"><button id="rMerge">Gộp vào viên khác…</button><button id="rClear">Bỏ sửa</button></div>
    <div class="row end" style="margin-top:6px"><button id="rClose" class="small">Đóng</button></div>`;
  $('#rApply').onclick = () => edit(['region', 'update'], [ids.join(','), '--set', S.set, '--color', $('#rColor').value]).then(refreshSel);
  $('#rRoleGo').onclick = () => edit(['region', 'update'], [ids.join(','), '--set', S.set, '--role', $('#rRole').value]).then(refreshSel);
  $('#rClear').onclick = () => edit(['region', 'update'], [ids.join(','), '--set', S.set, '--clear']).then(refreshSel);
  $('#rMerge').onclick = () => { S.mergeFrom = ids; toast('Bấm lên viên muốn gộp vào'); };
  $('#rClose').onclick = () => { S.sel = []; clearHighlight(); I.hidden = true; };
}

async function refreshSel() {
  for (const s of S.sel) {
    try { const r = await read(['inspect'], ['--set', S.set, '--uv', `${s.uv[0]},${s.uv[1]}`]); Object.assign(s, r); } catch { /* keep old */ }
  }
  await highlightSelection();
  showRegionInspector();
}

let hiTex = null;
async function highlightSelection() {
  if (!S.sel.length || !S.albedoImg) return clearHighlight();
  const R = await ensureRegionImg();
  const keys = new Set(S.sel.map((s) => {
    const x = Math.min(R.w - 1, Math.floor(s.uvPix[0] * R.w)), y = Math.min(R.h - 1, Math.floor(s.uvPix[1] * R.h));
    const i = (y * R.w + x) * 4; return (R.data[i] << 16) | (R.data[i + 1] << 8) | R.data[i + 2];
  }));
  const img = S.albedoImg;
  const c = document.createElement('canvas'); c.width = R.w; c.height = R.h;
  const ctx = c.getContext('2d'); ctx.drawImage(img, 0, 0, R.w, R.h);
  const A = ctx.getImageData(0, 0, R.w, R.h);
  const d = A.data, rd = R.data;
  for (let i = 0; i < d.length; i += 4) {
    if (keys.has((rd[i] << 16) | (rd[i + 1] << 8) | rd[i + 2])) {
      d[i] = d[i] * 0.55 + 255 * 0.45; d[i + 1] = d[i + 1] * 0.55 + 216 * 0.45; d[i + 2] = d[i + 2] * 0.55 + 74 * 0.45;
    }
  }
  ctx.putImageData(A, 0, 0);
  if (hiTex) hiTex.dispose();
  hiTex = new THREE.CanvasTexture(c); hiTex.flipY = false; hiTex.colorSpace = THREE.SRGBColorSpace;
  for (const m of meshes) if ((setOfMaterial[m.userData.matName] || S.set) === S.set) { m.material.map = hiTex; m.material.needsUpdate = true; }
}
function clearHighlight() {
  for (const m of meshes) {
    const set = setOfMaterial[m.userData.matName] || S.set;
    if (m.material && textures[set] && m.material.map !== textures[set]) { m.material.map = textures[set]; m.material.needsUpdate = true; }
  }
}

// --- ink lines
function segDist(p, a, b) {
  const ab = [b[0] - a[0], b[1] - a[1], b[2] - a[2]], ap = [p[0] - a[0], p[1] - a[1], p[2] - a[2]];
  const L = ab[0] ** 2 + ab[1] ** 2 + ab[2] ** 2 || 1e-9;
  const t = Math.max(0, Math.min(1, (ap[0] * ab[0] + ap[1] * ab[1] + ap[2] * ab[2]) / L));
  return Math.hypot(ap[0] - t * ab[0], ap[1] - t * ab[1], ap[2] - t * ab[2]);
}
function drawInkOverlay() {
  overlay.clear();
  if (S.tool !== 'ink' || !S.strokes || !meshes.length) return;
  const toW = (p) => meshes[0].localToWorld(fromBlender(p));
  const off = S.strokes.filter((s) => s.enabled === false);
  if (off.length) {
    const g = new THREE.BufferGeometry().setFromPoints(off.flatMap((s) => [toW(s.from), toW(s.to)]));
    const l = new THREE.LineSegments(g, new THREE.LineBasicMaterial({ color: 0x9a9a9a, depthTest: false, transparent: true, opacity: 0.8 }));
    l.renderOrder = 9; overlay.add(l);
  }
  if (S.inkSel) {
    const g = new THREE.BufferGeometry().setFromPoints([toW(S.inkSel.from), toW(S.inkSel.to)]);
    const l = new THREE.Line(g, new THREE.LineBasicMaterial({ color: 0xff5a36, depthTest: false }));
    l.renderOrder = 10; overlay.add(l);
  }
}
async function pickInk(ev) {
  const hit = hitAt(ev);
  if (!hit || !S.strokes) return;
  const p = toBlender(hit.local);
  let best = null, bd = Infinity;
  for (const s of S.strokes) { const d = segDist(p, s.from, s.to); if (d < bd) { bd = d; best = s; } }
  if (!best || bd > Math.max(0.02, diag * 0.025)) { S.inkSel = null; drawInkOverlay(); $('#inspector').hidden = true; toast('Không có nét mực nào gần chỗ bấm'); return; }
  S.inkSel = best; drawInkOverlay(); showInkInspector();
}
function showInkInspector() {
  const s = S.inkSel, I = $('#inspector');
  const KIND = { hard_edge: 'cạnh gãy', material_border: 'giáp material', open_edge: 'mép hở' };
  I.hidden = false;
  I.innerHTML = `<h3>Nét ${esc(s.id)}</h3>
    <div class="small muted">${s.kinds.map((k) => KIND[k] || k).join(', ')} · ${s.convex ? 'cạnh lồi' : 'cạnh lõm'} · dài ${s.length} m</div>
    <div class="small">${s.enabled === false ? 'Đang tắt' : 'Đang hiện'}</div>
    <div class="slider needs-draft"><span>Độ dày ×</span><input type="range" id="iW" min="0.25" max="3" step="0.25" value="${s.width ?? 1}"><span class="v">${s.width ?? 1}</span></div>
    <div class="row needs-draft"><button id="iToggle" class="primary">${s.enabled === false ? 'Bật lại' : 'Tắt nét này'}</button><button id="iWidth">Đổi độ dày</button></div>
    <p class="small muted">Đường vân đá không phải nét riêng. Muốn bỏ một đường vân, dùng Chọn vùng rồi gộp hai viên hai bên.</p>
    <div class="row end"><button id="iClose" class="small">Đóng</button></div>`;
  $('#iW').oninput = (e) => { e.target.nextElementSibling.textContent = e.target.value; };
  $('#iToggle').onclick = async () => { const r = await edit(['lineart', 'edit'], ['--set', S.set, '--stroke', s.id, '--enabled', s.enabled === false ? 'true' : 'false']); if (r.ok) reselectInk(s.id); };
  $('#iWidth').onclick = async () => { const r = await edit(['lineart', 'edit'], ['--set', S.set, '--stroke', s.id, '--width', $('#iW').value]); if (r.ok) reselectInk(s.id); };
  $('#iClose').onclick = () => { S.inkSel = null; drawInkOverlay(); I.hidden = true; };
}
function reselectInk(id) {
  S.inkSel = (S.strokes || []).find((x) => x.id === id) || null;
  drawInkOverlay();
  if (S.inkSel) showInkInspector();
}

// ------------------------------------------------------------------ lock dialog
function openLockDialog(fromRequest) {
  const d = $('#lockDlg');
  const name = S.status?.name || '';
  $('#lockName').textContent = name;
  $('#lockInput').value = ''; $('#lockNote').value = ''; $('#lockErr').textContent = '';
  $('#lockGo').disabled = true;
  if (!S.locked) {
    $('#lockTitle').textContent = 'Chốt material';
    $('#lockGo').textContent = 'Chốt';
    $('#lockNoteWrap').hidden = false;
    const req = fromRequest && S.status.lock_request;
    $('#lockBody').innerHTML = `${req ? `<p>Agent đề nghị chốt${req.note ? `: “${esc(req.note)}”` : ''}. Xem kỹ khung 3D trước khi chốt.</p>` : ''}
      <p>Khi chốt:</p><ul>
      <li>Texture được tính lại lần cuối và lưu thành bản chốt có số, gồm mọi lớp, màu, vùng và nét.</li>
      <li>Texture cuối được chép vào thư mục <code>export</code>.</li>
      <li>Agent, MCP và mọi lệnh sửa bị chặn. Chỉ người mở chốt được, ở đây hoặc bằng <code>hp unlock</code>.</li></ul>`;
  } else {
    $('#lockTitle').textContent = 'Mở chốt';
    $('#lockGo').textContent = 'Mở chốt';
    $('#lockNoteWrap').hidden = true;
    $('#lockBody').innerHTML = `<p>Mở chốt để sửa tiếp. Bản đã chốt #${esc(S.status.lock?.n ?? '?')} vẫn giữ nguyên trong thư mục <code>locks</code>.</p>`;
  }
  d.showModal();
}
$('#lockInput').oninput = () => { $('#lockGo').disabled = $('#lockInput').value.trim() !== (S.status?.name || ''); };
$('#lockForm').addEventListener('submit', async (ev) => {
  if (ev.submitter?.value !== 'ok') return;
  ev.preventDefault();
  const name = $('#lockInput').value.trim();
  $('#lockGo').disabled = true; $('#lockErr').textContent = S.locked ? 'Đang mở chốt…' : 'Đang chốt (tính texture lần cuối)…';
  setBusy(1);
  try {
    const r = S.locked ? await API.unlock(name) : await API.lock(name, $('#lockNote').value.trim());
    if (r.ok === false) { $('#lockErr').textContent = errText(r); $('#lockGo').disabled = false; return; }
    if (r.rev) S.rev = r.rev;
    $('#lockDlg').close();
    toast(r.state === 'locked' ? `Đã chốt bản #${r.lock?.n ?? ''}` : 'Đã mở chốt, sửa tiếp được');
    await refreshData();
    await loadTextures();
  } catch (e) { $('#lockErr').textContent = e.message; $('#lockGo').disabled = false; } finally { setBusy(-1); }
});
$('#lockBtn').onclick = () => openLockDialog(false);

// ------------------------------------------------------------------ open / import dialog
const MESH_RE = /\.(obj|fbx|glb|gltf)$/i;
let impPolling = false;

function impMsg(text, err = false) {
  $('#impStatus').textContent = err ? '' : text;
  $('#impErr').textContent = err ? text : '';
}

async function openImportDialog() {
  const d = $('#importDlg');
  const demo = HP.mode === 'demo';
  $('#impDemo').hidden = !demo;
  for (const el of ['#impLow', '#impHigh', '#impName', '#impSize', '#impGo']) $(el).disabled = demo;
  impMsg('');
  $('#impClose').hidden = !!S.info?.empty && !demo;
  let data = { projects: [], samples: [] };
  try { data = await API.projects(); } catch { /* demo or server away */ }
  const smp = $('#impSamples'); smp.innerHTML = '';
  if (!data.samples?.length) smp.append(h('<div class="sub">Chưa có mesh mẫu.</div>'));
  for (const x of data.samples || []) {
    const it = h(`<div class="item"><span class="nm">${esc(x.name)}</span>
      <span class="sub">${esc(x.low)}${x.high ? ' + ' + esc(x.high) : ''}</span>
      <button type="button">Dùng mẫu này</button></div>`);
    const b = it.querySelector('button');
    b.onclick = () => demo ? API.openProject(x.name)
      : startImport({ sample: x.name, name: x.name, size: +$('#impSize').value });
    smp.append(it);
  }
  const pr = $('#impProjects'); pr.innerHTML = '';
  if (!data.projects?.length) pr.append(h('<div class="sub">Chưa có project nào.</div>'));
  for (const x of data.projects || []) {
    const it = h(`<div class="item ${x.current ? 'cur' : ''}"><span class="nm">${esc(x.name)}</span>
      <span class="sub">${x.example ? 'mẫu · ' : ''}${x.state === 'locked' ? 'đã chốt' : 'đang sửa'}</span>
      <button type="button">${x.current ? 'Đang mở' : 'Mở'}</button></div>`);
    const b = it.querySelector('button');
    b.disabled = x.current;
    b.onclick = async () => {
      const r = await API.openProject(x.path);
      if (!r.ok) return impMsg(r.message || r.error, true);
      location.reload();
    };
    pr.append(it);
  }
  if (!d.open) d.showModal();
  if (!demo) watchJob();
}

async function startImport(body) {
  impMsg('Đang bắt đầu…');
  $('#impGo').disabled = true;
  const r = await API.importMesh(body);
  if (!r.ok) { $('#impGo').disabled = false; return impMsg(r.message || r.error, true); }
  watchJob();
}

async function watchJob() {
  if (impPolling) return;
  impPolling = true;
  try {
    for (;;) {
      const r = await API.job();
      const j = r.job;
      if (!j) break;
      if (j.running) {
        impMsg(`${j.name}: ${j.step} ${Math.round(j.elapsed || 0)} giây`);
        $('#impGo').disabled = true;
        await new Promise((ok) => setTimeout(ok, 1500));
        continue;
      }
      $('#impGo').disabled = false;
      if (j.opened && j.project && j.project !== S.info?.project_path && !j.seen) {
        impMsg(`Xong ${j.name} sau ${Math.round(j.seconds)} giây, đang mở…`);
        location.reload();
      } else if (j.result && !j.result.ok) {
        const m = j.result.error === 'no_uv' ? 'Lowpoly chưa có UV. Hãy cắt UV (UV0 không chồng nhau) rồi nhập lại.'
          : (j.result.message || j.result.error || 'Nhập không thành công');
        impMsg(`${j.name}: ${m}`, true);
      }
      break;
    }
  } finally { impPolling = false; }
}

$('#openBtn').onclick = () => openImportDialog();
$('#impGo').onclick = async () => {
  const files = [...$('#impLow').files];
  const high = $('#impHigh').files[0];
  const low = files.find((f) => MESH_RE.test(f.name));
  if (!low) return impMsg('Chọn file lowpoly (.obj, .fbx, .glb hoặc .gltf). Với OBJ, chọn cùng lúc file .mtl để giữ tên material.', true);
  if (files.filter((f) => MESH_RE.test(f.name)).length > 1) return impMsg('Ô lowpoly chỉ nhận một mesh, cộng file .mtl hoặc .bin đi kèm.', true);
  const batch = 'b' + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
  let lowName = null, highName = null;
  $('#impGo').disabled = true;
  try {
    for (const f of [...files, ...(high ? [high] : [])]) {
      impMsg(`Đang tải lên ${f.name}…`);
      const r = await API.upload(batch, f);
      if (!r.ok) throw new Error(r.message || r.error);
      if (f === low) lowName = r.file;
      if (f === high) highName = r.file;
    }
  } catch (e) { $('#impGo').disabled = false; return impMsg('Tải lên không được: ' + e.message, true); }
  startImport({ batch, low: lowName, high: highName, name: $('#impName').value.trim(), size: +$('#impSize').value });
};

// ------------------------------------------------------------------ wiring
$('#tabs').addEventListener('click', (e) => { const b = e.target.closest('button'); if (b) { S.tab = b.dataset.tab; renderPanel(); } });
$('#setSel').onchange = async (e) => { S.set = e.target.value; S.channel = 'final'; S.sel = []; await refreshData(); await loadTextures(); };
function setChannel(c) { S.channel = c; renderTop(); loadTextures(); }
$('#chanSel').onchange = (e) => setChannel(e.target.value);
const lightKey = () => 'hp.light:' + (window.__hpProject || S.status?.name || '');
function setLight(v) {
  S.light = v;
  document.querySelectorAll('#lightSeg button').forEach((x) => x.classList.toggle('on', x.dataset.light === v));
}
// what this person last chose for this project; without a choice, a cel project opens lit as in the game
function restoreLight() {
  let v = null;
  try { v = localStorage.getItem(lightKey()); } catch { /* storage off */ }
  setLight(v === 'game' || v === 'flat' ? v : ((S.shader || {}).light_mode === 'cel' ? 'game' : 'flat'));
}
document.querySelectorAll('#lightSeg button').forEach((b) => {
  b.onclick = async () => {
    setLight(b.dataset.light);
    try { localStorage.setItem(lightKey(), S.light); } catch { /* storage off */ }
    if (celMode() !== !!S.texFlat) await loadTextures(); else applyMaterials();
    if (S.sel.length) highlightSelection();
    if (S.tab === 'shader') renderPanelSoon();
  };
});
$('#undoBtn').onclick = () => doUndo(1);
function toggleEyedrop(on) {
  S.eyedrop = on ?? !S.eyedrop;
  $('#brushPick').classList.toggle('on', S.eyedrop);
  if (S.eyedrop) toast('Bấm lên model để lấy màu');
}
$('#brushPick').onclick = () => toggleEyedrop();
window.addEventListener('keydown', (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z' && !e.target.closest('input,textarea,select')) { e.preventDefault(); doUndo(1); }
  if (e.key === 'Escape') { S.mergeFrom = null; if (S.eyedrop) toggleEyedrop(false); }
  if (e.key.toLowerCase() === 'p' && S.tool === 'brush' && !e.ctrlKey && !e.metaKey && !e.target.closest('input,textarea,select')) toggleEyedrop();
});

// edits from an agent or a terminal show up here too
async function poll() {
  try {
    const r = await API.rev();
    if (r.rev && r.rev !== S.rev && pending === 0) {
      S.rev = r.rev;
      if (!r.from_ui) toast('Có thay đổi mới từ agent hoặc terminal');
      await refreshData();
      await loadTextures();
    }
  } catch { /* server away: try again later */ }
  setTimeout(poll, 1800);
}

const boot = (t, bad) => window.HP_boot?.msg(t, bad);
const bootDone = () => window.HP_boot?.done();

// demo page: the three samples as buttons over the 3D view, so they are easy to find
async function showSampleStrip() {
  if (HP.mode !== 'demo') return;
  const box = $('#samples');
  let data = null;
  try { data = await API.projects(); } catch { return; }
  const names = { stone_wall_block: 'Tường đá', ruin_pillar: 'Trụ đá', sample_block: 'Khối mẫu' };
  box.innerHTML = '<span class="lab">Mẫu:</span>';
  for (const x of data.projects || []) {
    const b = h(`<button type="button" class="${x.current ? 'on' : ''}">${esc(names[x.name] || x.name)}</button>`);
    b.disabled = !!x.current;
    b.onclick = () => { boot('Đang mở mẫu…'); API.openProject(x.name); };
    box.append(b);
  }
  box.hidden = false;
}

async function main() {
  resize();
  try {
    boot(HP.mode === 'demo' ? 'Đang tải dữ liệu mẫu…' : 'Đang mở project…');
    S.info = await API.info();
    window.__hpProject = S.info && S.info.project_path || '';
    if (S.info.empty) {
      $('#projName').textContent = 'Chưa có project';
      bootDone();
      setTool('orbit'); loop();
      openImportDialog();
      return;
    }
    const r = await API.rev(); S.rev = r.rev;
    await refreshData();
    restoreLight();
    for (const s of S.status.sets) for (const m of s.materials) setOfMaterial[m] = s.name;
    boot('Đang tải mesh…');
    await loadMesh();
    boot('Đang tải texture…');
    await loadTextures();
    if (meshes.length && textures[S.set]) bootDone();
    else boot('Chưa hiện được mẫu: thiếu mesh hoặc texture.', true);
  } catch (e) {
    toast('Không mở được project: ' + e.message, true);
    boot('Không mở được project: ' + e.message, true);
    console.error(e);
  }
  showSampleStrip();
  setTool('orbit');
  loop();
  if (HP.mode !== 'demo') setTimeout(poll, 1800);
}
main();
