// HandPaint game material for three.js (tested against three r170).
//
// light_mode "baked" (default): light and shade are painted into the albedo, so this material shows
// the albedo as it is and adds only two things: shadows cast by other objects (tinted, not black) and
// an outline around the silhouette that keeps the same pixel width from any distance or angle.
// light_mode "cel": the albedo is the flat paint (no form light), and the material splits the real
// light into 2 or 3 steps with each material's palette shadow and light colours (cel data from
// `hp shader get` → cel, or the .handpaint.json → cel). Cast shadows fall into the shadow step.
//
// Usage in a game:
//   import * as THREE from 'three';
//   import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
//   import { loadHandpaintAsset, setupShadowLight } from './hp_material.js';
//   const asset = await loadHandpaintAsset(THREE, GLTFLoader, 'stone_wall_block.handpaint.json');
//   scene.add(asset.scene);
//   setupShadowLight(THREE, renderer, sunLight, asset.settings);
//
// Settings (from `hp shader get` or the .handpaint.json file written by `hp export web`):
//   shadow_tint, shadow_strength, shadow_softness, outline_color, outline_width_px, outline_opacity,
//   outline_jitter, outline_jitter_scale, exposure, ambient_tint,
//   light_mode, cel_bands, cel_softness, cel_wrap, cel_shadow_mix

export const DEFAULTS = {
  shadow_tint: '#6a5878', shadow_strength: 0.55, shadow_softness: 0.35,
  outline_color: '#2b1a10', outline_width_px: 2.0, outline_opacity: 1.0,
  outline_jitter: 0.0, outline_jitter_scale: 0.3,
  exposure: 1.0, ambient_tint: '#ffffff',
  light_mode: 'baked', cel_bands: null, cel_softness: null, cel_wrap: null, cel_shadow_mix: 0.0,
};

// The light the game asset stands in, as in the Unity shader (LIGHT RESPONSE there). These defaults leave the
// picture as painted: a white main light of intensity 1 and the ambient colour in AMBIENT_REFERENCE.
// light_color and ambient_color are '#rrggbb' as in Unity's colour picker; ambient_color null = the reference.
// Extra lights (point, spot) are not simulated here; the Unity shader does take them.
export const AMBIENT_REFERENCE = [0.5, 0.5, 0.55];
export const NEUTRAL_LIGHT = { light_color: '#ffffff', light_intensity: 1.0, ambient_color: null, light_response: 1.0, ambient_response: 1.0 };

// cel data for a material when none was given: a plain grey palette
const CEL_FALLBACK = { base: [0.66, 0.66, 0.66], shadow: [0.42, 0.42, 0.42], light: [0.85, 0.85, 0.85],
  shadow_amount: 0.85, light_amount: 0.7, wrap: 0.35, bands: 3, softness: 0.12 };

const hexRGB = (h) => { const n = parseInt(String(h || '#6a5878').replace('#', ''), 16); return [(n >> 16 & 255) / 255, (n >> 8 & 255) / 255, (n & 255) / 255]; };

/** What the cel shader needs for one material, from its raw cel data and the settings.
 *  Mirrors cel_resolve in handpaint/shader.py. */
export function resolveCel(raw, settings = {}) {
  const r = { ...CEL_FALLBACK, ...(raw || {}) };
  const s = { ...DEFAULTS, ...settings };
  const mix = Number(s.cel_shadow_mix || 0), tint = hexRGB(s.shadow_tint);
  const base = r.base.map((c) => Math.max(c, 0.02));
  const shadow = r.shadow.map((c, i) => c + (tint[i] - c) * mix);
  return {
    bands: s.cel_bands == null ? r.bands : Number(s.cel_bands),
    softness: s.cel_softness == null ? r.softness : Number(s.cel_softness),
    wrap: s.cel_wrap == null ? r.wrap : Number(s.cel_wrap),
    shadow_ratio: shadow.map((c, i) => c / base[i]),
    light_ratio: r.light.map((c, i) => c / base[i]),
    shadow_amount: r.shadow_amount, light_amount: r.light_amount,
  };
}

function setCelUniforms(u, raw, settings) {
  const c = resolveCel(raw, settings);
  u.uCelOn.value = settings.light_mode === 'cel' ? 1 : 0;
  u.uCelBands.value = c.bands; u.uCelSoft.value = c.softness; u.uCelWrap.value = c.wrap;
  u.uCelShadowRatio.value.set(...c.shadow_ratio); u.uCelLightRatio.value.set(...c.light_ratio);
  u.uCelShadowAmount.value = c.shadow_amount; u.uCelLightAmount.value = c.light_amount;
}

function setLightUniforms(THREE, u, light) {
  const l = { ...NEUTRAL_LIGHT, ...light };
  u.uSun.value.set(l.light_color).multiplyScalar(Number(l.light_intensity));
  if (l.ambient_color) u.uAmbient.value.set(l.ambient_color); else u.uAmbient.value.copy(u.uAmbientReference.value);
  u.uLightResponse.value = Number(l.light_response); u.uAmbientResponse.value = Number(l.ambient_response);
}

/** Show everything `applyHandpaint` set up under this light, e.g. the one of your Unity scene:
 *  setGameLight(THREE, root, { light_color: '#ff9a4d', light_intensity: 1.2, ambient_color: '#404a70' }).
 *  The three.js light still gives the direction and the shadows; its own colour and intensity are not read. */
export function setGameLight(THREE, root, light = {}) {
  root.traverse((o) => {
    const u = o.material && o.material.userData && o.material.userData.hpUniforms;
    if (u && u.uSun) setLightUniforms(THREE, u, light);
  });
}

// What the material reads from the mesh besides the paint, as the MESH DATA switches of the Unity shader. All off by
// default. vertex_color: 'off', 'on' (sRGB values, as in an FBX from Blender) or 'linear'; keep it off when the vertex
// colours hold masks. normal_map: a tangent space normal map texture (OpenGL, Y up), normal_scale its strength.
export const MESH_DATA = { vertex_color: 'off', normal_map: null, normal_scale: 1.0 };

/** Painted material. baked: albedo × (cast shadow tint). cel: flat albedo × palette light steps from
 *  the first directional light, with cast shadows in the shadow step. `cel` is this material's raw cel
 *  data (from `hp shader get` → cel[materialName]); only used in cel mode. `mesh`: see MESH_DATA. */
export function createPaintedMaterial(THREE, map, settings = {}, cel = null, mesh = {}) {
  const s = { ...DEFAULTS, ...settings };
  const d = { ...MESH_DATA, ...mesh };
  const mat = new THREE.MeshLambertMaterial({ map, vertexColors: d.vertex_color !== 'off' });
  if (d.normal_map) { mat.normalMap = d.normal_map; mat.normalScale.set(d.normal_scale, d.normal_scale); }
  const u = {
    uShadowTint: { value: new THREE.Color(s.shadow_tint) },
    uShadowStrength: { value: s.shadow_strength },
    uExposure: { value: s.exposure },
    uAmbientTint: { value: new THREE.Color(s.ambient_tint) },
    uCelOn: { value: 0 }, uCelBands: { value: 3 }, uCelSoft: { value: 0.1 }, uCelWrap: { value: 0.3 },
    uCelShadowRatio: { value: new THREE.Vector3(0.6, 0.6, 0.6) }, uCelLightRatio: { value: new THREE.Vector3(1.2, 1.2, 1.2) },
    uCelShadowAmount: { value: 0.85 }, uCelLightAmount: { value: 0.7 },
    uSun: { value: new THREE.Color(1, 1, 1) }, uAmbient: { value: new THREE.Color() },
    uAmbientReference: { value: new THREE.Color().setRGB(...AMBIENT_REFERENCE, THREE.SRGBColorSpace) },
    uLightResponse: { value: 1 }, uAmbientResponse: { value: 1 },
    uVertexSrgb: { value: d.vertex_color === 'on' ? 1 : 0 },
  };
  setCelUniforms(u, cel, s);
  setLightUniforms(THREE, u, NEUTRAL_LIGHT);
  mat.userData.hpUniforms = u;
  mat.userData.hpCel = cel;
  mat.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, u);
    shader.fragmentShader = shader.fragmentShader
      .replace('#include <shadowmap_pars_fragment>', `#include <shadowmap_pars_fragment>
#include <shadowmask_pars_fragment>
uniform vec3 uShadowTint;
uniform float uShadowStrength;
uniform float uExposure;
uniform vec3 uAmbientTint;
uniform float uCelOn;
uniform float uCelBands;
uniform float uCelSoft;
uniform float uCelWrap;
uniform vec3 uCelShadowRatio;
uniform vec3 uCelLightRatio;
uniform float uCelShadowAmount;
uniform float uCelLightAmount;
uniform vec3 uSun;
uniform vec3 uAmbient;
uniform vec3 uAmbientReference;
uniform float uLightResponse;
uniform float uAmbientResponse;
uniform float uVertexSrgb;
// same steps and palette ratios as the form light layer (handpaint/evaluate.py), in sRGB, then to linear
vec3 hpCelRatio(float lam, float shadowMask) {
  float s = clamp((lam + uCelWrap) / (1.0 + uCelWrap), 0.0, 1.0);
  s = min(s, shadowMask);
  float k = max(uCelBands, 2.0);
  float f = s * (k - 1.0);
  float i = floor(f);
  s = clamp((i + smoothstep(0.5 - uCelSoft * 0.5, 0.5 + uCelSoft * 0.5 + 1e-4, f - i)) / (k - 1.0), 0.0, 1.0);
  float darkT = smoothstep(0.0, 0.5, s), litT = smoothstep(0.5, 1.0, s);
  vec3 dark = uCelShadowRatio + (1.0 - uCelShadowRatio) * (1.0 - uCelShadowAmount * (1.0 - darkT));
  vec3 lit = 1.0 + (uCelLightRatio - 1.0) * litT * uCelLightAmount;
  return pow(max(s < 0.5 ? dark : lit, vec3(0.0)), vec3(2.2));
}
// hpRatio, hpDark and hpLight: same maths as HpRatio, HpDark and HpLight in HandPaintPainted.shader
vec3 hpRatio(float ndl, float shadowMask) {
  // faces turned away from the light are already painted dark: no cast shadow on top of that
  float lit = mix(1.0, shadowMask, smoothstep(0.0, 0.2, ndl));
  vec3 ratio = mix(vec3(1.0), uShadowTint, (1.0 - lit) * uShadowStrength);
  if (uCelOn > 0.5) ratio = hpCelRatio(ndl, shadowMask);
  return ratio;
}
vec3 hpDark() {
  return uCelOn > 0.5 ? hpCelRatio(-1.0, 0.0) : mix(vec3(1.0), uShadowTint, uShadowStrength);
}
vec3 hpLight(vec3 ratio, vec3 dark, vec3 ambient, vec3 sun) {
  return min(ratio, dark) * ambient + max(ratio - dark, vec3(0.0)) * sun;
}
// normal map in baked mode: same maths as HpRelief in HandPaintPainted.shader
vec3 hpRelief(vec3 ratio, vec3 dark, float ndlMap, float ndlFace, float shadowMask) {
  float more = (clamp(ndlMap, 0.0, 1.0) - clamp(ndlFace, 0.0, 1.0)) * shadowMask;
  return max(ratio * (1.0 + more), min(ratio, dark));
}`)
      .replace('#include <color_fragment>', `#ifdef USE_COLOR
  { vec3 c = vColor.rgb;
  if (uVertexSrgb > 0.5) c = mix(pow((c + 0.055) / 1.055, vec3(2.4)), c / 12.92, step(c, vec3(0.04045)));
  diffuseColor.rgb *= c; }
#endif`)
      .replace('#include <opaque_fragment>', `{
  float hpNdl = 1.0, hpFace = 1.0, hpMask = 1.0;
  #if NUM_DIR_LIGHTS > 0
    hpNdl = dot(normal, directionalLights[0].direction);
    hpFace = dot(nonPerturbedNormal, directionalLights[0].direction);
    hpMask = getShadowMask();
  #endif
  vec3 hpAmbient = mix(vec3(1.0), uAmbient / max(uAmbientReference, vec3(0.001)), uAmbientResponse);
  vec3 hpSun = mix(vec3(1.0), uSun, uLightResponse);
  vec3 hpR = hpRatio(uCelOn > 0.5 ? hpNdl : hpFace, hpMask);
  #ifdef USE_NORMALMAP
    if (uCelOn <= 0.5) hpR = hpRelief(hpR, hpDark(), hpNdl, hpFace, hpMask);
  #endif
  outgoingLight = diffuseColor.rgb * uExposure * uAmbientTint * hpLight(hpR, hpDark(), hpAmbient, hpSun);
  if (uCelOn > 0.5) outgoingLight = min(outgoingLight, vec3(1.0));
}
#include <opaque_fragment>`);
  };
  mat.customProgramCacheKey = () => 'hp-painted-4';
  return mat;
}

/** Normal per vertex: the average of the distinct face directions that meet at the position,
 *  so a box corner points straight out of the corner and the outline hull has no gaps. */
export function smoothNormals(THREE, geometry) {
  const pos = geometry.attributes.position;
  const idx = geometry.index ? geometry.index.array : null;
  const triCount = idx ? idx.length / 3 : pos.count / 3;
  const key = (i) => `${Math.round(pos.getX(i) * 1e4)},${Math.round(pos.getY(i) * 1e4)},${Math.round(pos.getZ(i) * 1e4)}`;
  const dirs = new Map(); // position → list of distinct unit face normals
  const a = new THREE.Vector3(), b = new THREE.Vector3(), c = new THREE.Vector3(), n = new THREE.Vector3();
  for (let t = 0; t < triCount; t++) {
    const i0 = idx ? idx[t * 3] : t * 3, i1 = idx ? idx[t * 3 + 1] : t * 3 + 1, i2 = idx ? idx[t * 3 + 2] : t * 3 + 2;
    a.fromBufferAttribute(pos, i0); b.fromBufferAttribute(pos, i1); c.fromBufferAttribute(pos, i2);
    n.subVectors(c, b).cross(a.clone().sub(b));
    if (n.lengthSq() < 1e-20) continue;
    n.normalize();
    for (const i of [i0, i1, i2]) {
      const k = key(i);
      const list = dirs.get(k) || [];
      if (!list.some((d) => d.x * n.x + d.y * n.y + d.z * n.z > 0.999)) list.push(n.clone());
      dirs.set(k, list);
    }
  }
  const out = new Float32Array(pos.count * 3);
  for (let i = 0; i < pos.count; i++) {
    const s = new THREE.Vector3();
    for (const d of dirs.get(key(i)) || []) s.add(d);
    if (s.lengthSq() < 1e-12) s.set(0, 1, 0);
    s.normalize();
    out[i * 3] = s.x; out[i * 3 + 1] = s.y; out[i * 3 + 2] = s.z;
  }
  geometry.setAttribute('hpSmoothNormal', new THREE.BufferAttribute(out, 3));
  return geometry;
}

/** Copy of the geometry with long edges split, so the hand-drawn outline can swell and thin
 *  along a long straight edge instead of only between corners. Keeps position and hpSmoothNormal. */
function outlineGeometry(THREE, geometry) {
  const pos0 = geometry.attributes.position, nrm0 = geometry.attributes.hpSmoothNormal;
  let P = Array.from(pos0.array), N = Array.from(nrm0.array);
  let I = geometry.index ? Array.from(geometry.index.array) : [...Array(pos0.count).keys()];
  geometry.computeBoundingBox();
  const size = geometry.boundingBox.getSize(new THREE.Vector3()).length();
  const maxEdge = size / 40, maxTris = 150000;
  const len = (a, b) => Math.hypot(P[a * 3] - P[b * 3], P[a * 3 + 1] - P[b * 3 + 1], P[a * 3 + 2] - P[b * 3 + 2]);
  for (let pass = 0; pass < 6; pass++) {
    let longest = 0;
    for (let t = 0; t < I.length; t += 3) longest = Math.max(longest, len(I[t], I[t + 1]), len(I[t + 1], I[t + 2]), len(I[t + 2], I[t]));
    if (longest <= maxEdge || I.length * 4 / 3 > maxTris) break;
    const cache = new Map(), out = [];
    const mid = (a, b) => {
      const k = a < b ? a + ',' + b : b + ',' + a;
      let m = cache.get(k);
      if (m === undefined) {
        m = P.length / 3;
        for (let c = 0; c < 3; c++) P.push((P[a * 3 + c] + P[b * 3 + c]) / 2);
        const n = [0, 1, 2].map((c) => N[a * 3 + c] + N[b * 3 + c]);
        const l = Math.hypot(...n) || 1;
        N.push(n[0] / l, n[1] / l, n[2] / l);
        cache.set(k, m);
      }
      return m;
    };
    for (let t = 0; t < I.length; t += 3) {
      const a = I[t], b = I[t + 1], c = I[t + 2], ab = mid(a, b), bc = mid(b, c), ca = mid(c, a);
      out.push(a, ab, ca, ab, b, bc, ca, bc, c, ab, bc, ca);
    }
    I = out;
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(P, 3));
  g.setAttribute('hpSmoothNormal', new THREE.Float32BufferAttribute(N, 3));
  g.setIndex(I);
  return g;
}

// Smooth 3D value noise; the same function is in the Unity shader and the Blender review picture.
export const HP_NOISE_GLSL = `
float hpHash(vec3 p) { p = fract(p * 0.3183099 + 0.1); p *= 17.0; return fract(p.x * p.y * p.z * (p.x + p.y + p.z)); }
float hpNoise(vec3 x) {
  vec3 i = floor(x); vec3 f = fract(x); f = f * f * (3.0 - 2.0 * f);
  return mix(mix(mix(hpHash(i), hpHash(i + vec3(1, 0, 0)), f.x), mix(hpHash(i + vec3(0, 1, 0)), hpHash(i + vec3(1, 1, 0)), f.x), f.y),
             mix(mix(hpHash(i + vec3(0, 0, 1)), hpHash(i + vec3(1, 0, 1)), f.x), mix(hpHash(i + vec3(0, 1, 1)), hpHash(i + vec3(1, 1, 1)), f.x), f.y), f.z);
}
// width multiplier for a hand-drawn outline: 1 when jitter is 0, between about 0.08 and 1.9 at jitter 1
float hpOutlineFactor(vec3 p, float jitter, float scale) {
  if (jitter <= 0.0) return 1.0;
  vec3 q = p / max(scale, 0.001);
  float n = 0.65 * hpNoise(q) + 0.35 * hpNoise(q * 2.7 + vec3(13.1, 7.7, 3.3));
  n = clamp((n * 2.0 - 1.0) * 1.6, -1.0, 1.0);
  return max(0.08, 1.0 + jitter * 0.92 * n);
}`;

/** Inverted-hull outline as a child of `mesh`. Width is in pixels at 1080 lines and scales with screen height.
 *  outline_jitter makes it look drawn by hand: the width swells and thins along the line, fixed to the
 *  object so it does not crawl when the camera moves. */
export function createOutline(THREE, mesh, settings = {}) {
  const s = { ...DEFAULTS, ...settings };
  if (!mesh.geometry.attributes.hpSmoothNormal) smoothNormals(THREE, mesh.geometry);
  const u = {
    uColor: { value: new THREE.Color(s.outline_color) },
    uOpacity: { value: s.outline_opacity },
    uWidth: { value: s.outline_width_px },
    uJitter: { value: s.outline_jitter },
    uJitterScale: { value: s.outline_jitter_scale },
    uResolution: { value: new THREE.Vector2(1920, 1080) },
  };
  const mat = new THREE.ShaderMaterial({
    uniforms: u,
    side: THREE.BackSide,
    transparent: s.outline_opacity < 1,
    depthWrite: s.outline_opacity >= 1,
    vertexShader: `
attribute vec3 hpSmoothNormal;
uniform float uWidth;
uniform float uJitter;
uniform float uJitterScale;
uniform vec2 uResolution;
${HP_NOISE_GLSL}
void main() {
  vec4 clip = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  vec3 nv = normalize(normalMatrix * hpSmoothNormal);
  vec2 nc = (projectionMatrix * vec4(nv, 0.0)).xy;
  float l = length(nc);
  nc = l > 1e-5 ? nc / l : vec2(0.0);
  float px = uWidth * uResolution.y / 1080.0 * hpOutlineFactor(position, uJitter, uJitterScale);
  clip.xy += nc * px * 2.0 / uResolution * clip.w;
  gl_Position = clip;
}`,
    fragmentShader: `
uniform vec3 uColor;
uniform float uOpacity;
void main() {
  gl_FragColor = vec4(uColor, uOpacity);
  #include <colorspace_fragment>
}`,
  });
  const hull = new THREE.Mesh(outlineGeometry(THREE, mesh.geometry), mat);
  hull.name = 'hp_outline';
  hull.castShadow = false;
  hull.receiveShadow = false;
  hull.visible = s.outline_opacity > 0 && s.outline_width_px > 0;
  hull.userData.hpUniforms = u;
  hull.raycast = () => {}; // picking goes to the mesh itself
  const size = new THREE.Vector2();
  hull.onBeforeRender = (renderer) => { renderer.getDrawingBufferSize(size); u.uResolution.value.copy(size); };
  mesh.add(hull);
  return hull;
}

/** Put the painted material and the outline on every mesh under `root`.
 *  `albedo` is one texture, or an object { materialName: texture } when the asset has several texture sets.
 *  `cel` is { materialName: raw cel data }, needed for light_mode "cel".
 *  `meshData` is { materialName: { vertex_color, normal_map, normal_scale } }, see MESH_DATA. */
export function applyHandpaint(THREE, root, albedo, settings = {}, cel = {}, meshData = {}) {
  const meshes = [];
  root.traverse((o) => { if (o.isMesh && o.name !== 'hp_outline') meshes.push(o); });
  const pick = (m) => {
    if (!albedo || albedo.isTexture) return albedo;
    const name = (Array.isArray(m.material) ? m.material[0] : m.material)?.name;
    return albedo[name] || Object.values(albedo)[0];
  };
  const celOf = (m) => {
    const name = (Array.isArray(m.material) ? m.material[0] : m.material)?.name;
    return (cel || {})[name] || Object.values(cel || {})[0] || null;
  };
  for (const m of meshes) {
    const extra = { ...meshData[(Array.isArray(m.material) ? m.material[0] : m.material)?.name] };
    if (!m.geometry.attributes.color) extra.vertex_color = 'off';   // no colours: three.js would draw it black
    m.material = createPaintedMaterial(THREE, pick(m), settings, celOf(m), extra);
    m.castShadow = true;
    m.receiveShadow = true;
    createOutline(THREE, m, settings);
  }
  return meshes;
}

/** Change settings live on everything `applyHandpaint` set up. */
export function updateHandpaint(THREE, root, settings = {}) {
  const s = { ...DEFAULTS, ...settings };
  root.traverse((o) => {
    const u = o.material && o.material.userData && o.material.userData.hpUniforms;
    if (u) {
      u.uShadowTint.value.set(s.shadow_tint); u.uShadowStrength.value = s.shadow_strength;
      u.uExposure.value = s.exposure; u.uAmbientTint.value.set(s.ambient_tint);
      if (u.uCelOn) setCelUniforms(u, o.material.userData.hpCel, s);
    }
    const h = o.userData && o.userData.hpUniforms;
    if (h) {
      h.uColor.value.set(s.outline_color); h.uOpacity.value = s.outline_opacity; h.uWidth.value = s.outline_width_px;
      h.uJitter.value = s.outline_jitter; h.uJitterScale.value = s.outline_jitter_scale;
      o.visible = s.outline_opacity > 0 && s.outline_width_px > 0;
      o.material.transparent = s.outline_opacity < 1; o.material.depthWrite = s.outline_opacity >= 1;
    }
  });
}

/** Shadow map settings that match `shadow_softness`. */
export function setupShadowLight(THREE, renderer, light, settings = {}) {
  const s = { ...DEFAULTS, ...settings };
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap; // radius works with PCF
  light.castShadow = true;
  light.shadow.mapSize.set(2048, 2048);
  light.shadow.radius = 1 + s.shadow_softness * 8;
  light.shadow.bias = -0.0005;
  light.shadow.normalBias = 0.02;
}

/** Load what `hp export web` wrote: the .handpaint.json next to its .glb and albedo .png files. */
export async function loadHandpaintAsset(THREE, GLTFLoader, manifestUrl) {
  const base = new URL(manifestUrl, location.href);
  const info = await (await fetch(base)).json();
  const loader = new THREE.TextureLoader();
  const files = info.materials || { '': info.albedo };
  const unique = [...new Set(Object.values(files))];
  const [gltf, ...texs] = await Promise.all([
    new GLTFLoader().loadAsync(new URL(info.mesh, base).href),
    ...unique.map((f) => loader.loadAsync(new URL(f, base).href)),
  ]);
  for (const t of texs) { t.flipY = false; t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4; }
  const byFile = Object.fromEntries(unique.map((f, i) => [f, texs[i]]));
  const albedo = Object.fromEntries(Object.entries(files).map(([m, f]) => [m, byFile[f]]));
  applyHandpaint(THREE, gltf.scene, albedo, info.shader, info.cel || {});
  return { scene: gltf.scene, settings: { ...DEFAULTS, ...info.shader }, info };
}
