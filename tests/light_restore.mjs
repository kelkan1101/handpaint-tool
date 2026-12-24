// Runs the light switch code of web/app.js against a fake page: does a reload keep the chosen light?
import fs from 'node:fs';
const src = fs.readFileSync(process.argv[2], 'utf8');
const cut = (a, b) => { const i = src.indexOf(a); if (i < 0) return ''; return src.slice(i, src.indexOf(b, i) + b.length); };
const init = src.match(/light: '(\w+)'/)[1];
const code = [src.match(/const celMode = .*/)[0], cut('const lightKey', "'flat'));\n}"),
  cut("document.querySelectorAll('#lightSeg button').forEach((b) => {\n  b.onclick", '\n});'),
  src.includes('    restoreLight();') ? 'restoreLight();' : ''].join('\n');
const store = {};
function page(light_mode, project = '/p/A') {
  const bs = ['flat', 'game'].map((light) => ({ dataset: { light }, classList: { toggle() {} } }));
  const env = { S: { light: init, shader: { light_mode }, sel: [], tab: 'layers', texFlat: false }, bs,
    document: { querySelectorAll: () => bs }, window: { __hpProject: project },
    localStorage: { getItem: (k) => store[k] ?? null, setItem: (k, v) => { store[k] = v; } } };
  const stubs = 'const loadTextures=async()=>{},applyMaterials=()=>{},highlightSelection=()=>{},renderPanelSoon=()=>{};';
  return { S: new Function(...Object.keys(env), `${stubs}${code}\nreturn S`)(...Object.values(env)), bs };
}
const out = { first_cel: page('cel').S.light, first_baked: page('baked').S.light };
await page('baked').bs[1].onclick();
out.game_after_reload = page('baked').S.light;
out.other_project = page('baked', '/p/B').S.light;
await page('cel').bs[0].onclick();
out.flat_after_reload = page('cel').S.light;
console.log(JSON.stringify(out));
