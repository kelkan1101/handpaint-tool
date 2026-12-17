// Demo data source for the editor: the same page, run from files with no server.
// Region colours, undo and lock are simulated in the browser; other edits answer that they need `hp serve`.
const DEMO_ONLY = 'Bản xem thử chỉ đổi màu vùng, hoàn tác và chốt. Sửa lớp, palette, nét, vân, phong cách và cọ chạy thật khi mở bằng hp serve.';

// the demo carries three example assets; the page picks one by the address's #name part
export const DEMO_ASSETS = [
  { name: 'stone_wall_block', dir: 'data', low: 'stone_wall_block_low.obj', high: 'stone_wall_block_high.obj' },
  { name: 'ruin_pillar', dir: 'data_ruin_pillar', low: 'ruin_pillar_low.obj', high: null },
  { name: 'sample_block', dir: 'data_sample_block', low: 'sample_block_low.obj', high: null },
];
// the page address may carry only a plain #name, so samples are #ruin-pillar and #sample-block
const hashOf = (name) => name.replace(/_/g, '-');
function currentAsset() {
  const key = (location.hash || '').replace('#', '');
  return DEMO_ASSETS.find((a) => hashOf(a.name) === key) || DEMO_ASSETS[0];
}

export function makeDemoAPI() {
  const asset = currentAsset();
  const base = new URL(`../${asset.dir}/`, import.meta.url);
  let D = null;
  const st = { overrides: {}, shader: {}, hist: [], locked: false, lock: null, log: [], ver: 0, n: 0 };
  const blobs = {};
  let img = null; // {w, h, final: Uint8ClampedArray, reg: Uint8ClampedArray, byKey: Map}
  let finalURL = null, finalVer = -1;

  async function load() {
    if (D) return D;
    D = await (await fetch(new URL('data.json', base))).json();
    st.n = Math.max(0, ...D.history.map((x) => x.n));
    return D;
  }
  async function imageData(file) {
    const b = await (await fetch(new URL(file, base))).blob();
    const bmp = await createImageBitmap(b);
    const c = document.createElement('canvas'); c.width = bmp.width; c.height = bmp.height;
    const ctx = c.getContext('2d', { willReadFrequently: true }); ctx.drawImage(bmp, 0, 0);
    return ctx.getImageData(0, 0, bmp.width, bmp.height);
  }
  async function images() {
    if (img) return img;
    await load();
    const [F, R] = await Promise.all([imageData(D.textures.final), imageData(D.textures.regions)]);
    const byKey = new Map();
    const r = R.data;
    for (let i = 0, p = 0; i < r.length; i += 4, p++) {
      const k = (r[i] << 16) | (r[i + 1] << 8) | r[i + 2];
      let a = byKey.get(k); if (!a) byKey.set(k, (a = [])); a.push(p);
    }
    img = { w: F.width, h: F.height, final: F.data, reg: r, byKey };
    return img;
  }
  const keyOf = (hex) => parseInt(hex.slice(1), 16);
  const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  const regionById = (id) => D.regions.find((x) => x.id === id);

  function meanOf(data, idx) {
    let r = 0, g = 0, b = 0;
    for (const p of idx) { r += data[p * 4]; g += data[p * 4 + 1]; b += data[p * 4 + 2]; }
    const n = Math.max(1, idx.length);
    return [r / n, g / n, b / n];
  }

  async function finalSrc() {
    if (finalURL && finalVer === st.ver) return finalURL;
    const I = await images();
    const out = new Uint8ClampedArray(I.final);
    for (const [id, o] of Object.entries(st.overrides)) {
      const R = regionById(id); if (!R) continue;
      const idx = I.byKey.get(keyOf(R.color)) || []; if (!idx.length) continue;
      let target;
      if (o.color) target = rgb(o.color);
      else if (o.role) target = rgb(D.palettes[R.material]?.[o.role] || '#888888');
      else if (o.merge_into) { const T = regionById(o.merge_into); target = T ? meanOf(out, I.byKey.get(keyOf(T.color)) || []) : null; }
      if (!target) continue;
      const m = meanOf(I.final, idx);
      const ml = (m[0] + m[1] + m[2]) / 3 || 1;
      for (const p of idx) {
        const j = p * 4;
        const lum = (I.final[j] + I.final[j + 1] + I.final[j + 2]) / 3;
        const w = Math.max(0, Math.min(1, (lum / ml - 0.35) / 0.4)); // keep ink and deep cavities dark
        for (let c = 0; c < 3; c++) {
          const v = I.final[j + c];
          out[j + c] = v + (v * (target[c] / Math.max(1, m[c])) - v) * w;
        }
      }
    }
    const c = document.createElement('canvas'); c.width = I.w; c.height = I.h;
    c.getContext('2d').putImageData(new ImageData(out, I.w, I.h), 0, 0);
    const blob = await new Promise((res) => c.toBlob(res, 'image/png'));
    if (finalURL) URL.revokeObjectURL(finalURL);
    finalURL = URL.createObjectURL(blob); finalVer = st.ver;
    return finalURL;
  }

  const arg = (args, name) => { const i = args.indexOf(name); return i >= 0 ? args[i + 1] : undefined; };
  const now = () => new Date().toISOString();
  const fail = (error, message) => ({ ok: false, result: { ok: false, error, message } });

  return {
    async projects() {
      await load();
      return { ok: true,
        projects: DEMO_ASSETS.map((a) => ({ name: a.name, path: a.name, state: 'draft', example: true, current: a === asset })),
        samples: DEMO_ASSETS.map((a) => ({ name: a.name, low: a.low, high: a.high })) };
    },
    async openProject(name) {
      if (!DEMO_ASSETS.some((a) => a.name === name)) return { ok: false, message: 'Không có mẫu này trong bản xem thử' };
      const a = DEMO_ASSETS.find((x) => x.name === name);
      location.hash = a === DEMO_ASSETS[0] ? '' : hashOf(name);
      location.reload();
      return { ok: true };
    },
    async job() { return { ok: true, job: null }; },
    async info() { await load(); return { ok: true, name: D.status.name, mode: 'demo', sets: D.status.sets.map((x) => x.name) }; },
    async rev() { return { rev: `demo-${st.ver}`, from_ui: true }; },
    meshURL() { return new URL(D?.mesh || 'mesh.glb', base).href; },
    async texSrc(set, channel) {
      await load();
      if (channel === 'final') return finalSrc();
      if (!blobs[channel]) {
        const f = D.textures[channel];
        if (!f) throw new Error('bản xem thử không có ảnh này');
        blobs[channel] = URL.createObjectURL(await (await fetch(new URL(f, base))).blob());
      }
      return blobs[channel];
    },
    async read(cmd, args = []) {
      await load();
      const k = cmd.slice(0, 2).join(' ');
      if (k === 'status') {
        const ov = Object.keys(st.overrides).length;
        return { ...D.status, state: st.locked ? 'locked' : 'draft', locked: st.locked, lock: st.lock, lock_log: st.log,
          lock_request: null, sets: D.status.sets.map((x) => ({ ...x, region_overrides: ov })) };
      }
      if (k === 'layer list') return { ok: true, layers: D.layers };
      if (k === 'palette get') return { ok: true, palettes: D.palettes };
      if (k === 'history') return { ok: true, history: [...D.history, ...st.hist.map(({ n, op, time }) => ({ n, op, time }))] };
      if (cmd[0] === 'export') return { ok: false, error: 'demo', message: 'Bản xem thử không xuất file. Cài HandPaint trên máy để xuất cho web hoặc Unity.' };
      if (k === 'style get') return D.style;
      if (k === 'pattern get') return { ok: true, patterns: D.patterns };
      if (k === 'shader get') return { ok: true, shader: { ...(D.shader?.shader || {}), ...st.shader }, help: D.shader?.help || {} };
      if (k === 'material list') return { ok: true, materials: D.library };
      if (k === 'lineart list') return { ok: true, strokes: D.strokes };
      if (k === 'region list') return { ok: true, regions: D.regions.map((r) => ({ ...r, override: st.overrides[r.id] })) };
      if (cmd[0] === 'inspect') {
        const I = await images();
        const [u, v] = arg(args, '--uv').split(',').map(Number);
        const x = Math.min(I.w - 1, Math.floor(u * I.w)), y = Math.min(I.h - 1, Math.floor((1 - v) * I.h));
        const i = (y * I.w + x) * 4;
        const hex = '#' + [I.reg[i], I.reg[i + 1], I.reg[i + 2]].map((c) => c.toString(16).padStart(2, '0')).join('');
        const R = D.regions.find((r) => r.color === hex);
        if (!R) return { ok: true, inside: false };
        return { ok: true, inside: true, uv: [u, v], region: R.id, material: R.material, joint_dist_m: null, override: st.overrides[R.id] };
      }
      return { ok: false, error: 'demo', message: DEMO_ONLY };
    },
    async run(cmd, args = []) {
      await load();
      const k = cmd.slice(0, 2).join(' ');
      if (st.locked && k !== 'status') return fail('locked', 'material is locked');
      if (k === 'region update') {
        const ids = args[0].split(',');
        const before = JSON.parse(JSON.stringify(st.overrides));
        const color = arg(args, '--color'), role = arg(args, '--role'), into = arg(args, '--merge-into');
        for (const id of ids) {
          if (args.includes('--clear')) { delete st.overrides[id]; continue; }
          const o = (st.overrides[id] ||= {});
          if (color) { o.color = color; delete o.role; }
          if (role) { o.role = role; delete o.color; }
          if (into) o.merge_into = into;
        }
        st.n += 1;
        st.hist.push({ n: st.n, op: `region ${ids.join(',').slice(0, 60)} ${args.includes('--clear') ? 'clear' : color || (role ? 'role ' + role : '') || 'merge into ' + into}`, time: now(), before });
        st.ver += 1;
        return { ok: true, result: { ok: true }, seconds: 0.1, rev: `demo-${st.ver}` };
      }
      if (k === 'shader set') {
        const before = { ...st.shader };
        for (const kv of args) { const [key, val] = kv.split('='); st.shader[key] = /^#/.test(val) ? val : Number(val); }
        st.n += 1;
        st.hist.push({ n: st.n, op: `shader ${args.join(' ')}`, time: now(), shaderBefore: before });
        st.ver += 1;
        return { ok: true, result: { ok: true }, seconds: 0, rev: `demo-${st.ver}` };
      }
      if (cmd[0] === 'undo') {
        const steps = parseInt(arg(args, '--steps') || '1', 10);
        if (!st.hist.length) return fail('nothing_to_undo', 'Bản xem thử chỉ hoàn tác được các thay đổi làm trong bản xem thử.');
        for (let i = 0; i < steps && st.hist.length; i++) { const h = st.hist.pop(); if (h.shaderBefore) st.shader = h.shaderBefore; else st.overrides = h.before; }
        st.ver += 1;
        return { ok: true, result: { ok: true }, seconds: 0.1, rev: `demo-${st.ver}` };
      }
      return fail('demo', DEMO_ONLY);
    },
    async lock(name, note) {
      await load();
      if (name !== D.status.name) return { ok: false, error: 'not_confirmed', message: 'Tên project không khớp, chưa chốt.' };
      const n = st.log.filter((x) => x.action === 'lock').length + 1;
      st.locked = true; st.lock = { n, time: now(), by: 'web', note };
      st.log.push({ action: 'lock', n, time: st.lock.time, by: 'web' });
      st.ver += 1;
      return { ok: true, state: 'locked', lock: st.lock, rev: `demo-${st.ver}` };
    },
    async unlock(name) {
      if (name !== D.status.name) return { ok: false, error: 'not_confirmed', message: 'Tên project không khớp.' };
      st.log.push({ action: 'unlock', n: st.lock?.n, time: now(), by: 'web' });
      st.locked = false; st.lock = null; st.ver += 1;
      return { ok: true, state: 'draft', rev: `demo-${st.ver}` };
    },
    async dismiss() { return { ok: true }; },
  };
}
