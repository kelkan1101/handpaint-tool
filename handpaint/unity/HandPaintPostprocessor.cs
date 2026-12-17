// HandPaint import for Unity (written for Unity 6, URP 17). Put this file in any Editor folder.
//
// Everything under Assets/HandPaint/ that `hp export unity` wrote is set up on import:
//  - textures: sRGB, no alpha, mipmaps, clamp;
//  - models: scale 1, no cameras or lights, and smoothed normals in UV channel 3 for the outline;
//  - <name>.handpaint.json: makes one material per texture set (per source material in cel mode)
//    with the HandPaint/Painted shader,
//    remaps the model's materials to them and makes a prefab next to the model.
// Menu: Tools > HandPaint > Set Up All Assets runs the last part again for every asset.
using System.Collections.Generic;
using System.IO;
using UnityEditor;
using UnityEngine;

namespace HandPaint.EditorTools
{
    public class HandPaintPostprocessor : AssetPostprocessor
    {
        public const string Root = "Assets/HandPaint/";

        bool InRoot => assetPath.Replace('\\', '/').StartsWith(Root);

        public override uint GetVersion() => 1;

        void OnPreprocessTexture()
        {
            if (!InRoot) return;
            var ti = assetImporter as TextureImporter;
            if (ti == null) return;
            ti.textureType = TextureImporterType.Default;
            ti.sRGBTexture = true;
            ti.alphaSource = TextureImporterAlphaSource.None;
            ti.mipmapEnabled = true;
            ti.wrapMode = TextureWrapMode.Clamp;
            ti.filterMode = FilterMode.Bilinear;
            ti.anisoLevel = 4;
            ti.textureCompression = TextureImporterCompression.CompressedHQ;
        }

        void OnPreprocessModel()
        {
            if (!InRoot) return;
            var mi = assetImporter as ModelImporter;
            if (mi == null) return;
            mi.globalScale = 1f;
            mi.useFileScale = true;
            mi.bakeAxisConversion = true;
            mi.importCameras = false;
            mi.importLights = false;
            mi.importVisibility = false;
            mi.importBlendShapes = false;
            mi.importAnimation = false;
            mi.animationType = ModelImporterAnimationType.None;
            mi.importNormals = ModelImporterNormals.Import;
            mi.generateSecondaryUV = false;
            mi.meshCompression = ModelImporterMeshCompression.Off;
            mi.materialImportMode = ModelImporterMaterialImportMode.ImportViaMaterialDescription;
        }

        void OnPostprocessModel(GameObject root)
        {
            if (!InRoot) return;
            var done = new HashSet<Mesh>();
            foreach (var filter in root.GetComponentsInChildren<MeshFilter>(true))
            {
                var mesh = filter.sharedMesh;
                if (mesh == null || !done.Add(mesh)) continue;
                HandPaintSmoothNormals.Bake(mesh);
            }
        }

        static void OnPostprocessAllAssets(string[] imported, string[] deleted, string[] moved, string[] movedFrom)
        {
            var manifests = new List<string>();
            foreach (var p in imported)
            {
                var q = p.Replace('\\', '/');
                if (q.StartsWith(Root) && q.EndsWith(".handpaint.json")) manifests.Add(q);
            }
            if (manifests.Count == 0) return;
            // after the import finishes, so the model and textures are there too
            EditorApplication.delayCall += () => { foreach (var m in manifests) HandPaintSetup.SetUp(m); };
        }
    }

    public static class HandPaintSmoothNormals
    {
        /// <summary>Per vertex, the average of the distinct face directions that meet at its position
        /// (so a box corner points straight out of the corner), in UV channel 3.</summary>
        public static void Bake(Mesh mesh)
        {
            var v = mesh.vertices;
            int count = v.Length;
            if (count == 0) return;
            var dirs = new Dictionary<Vector3Int, List<Vector3>>(count);
            Vector3Int Key(Vector3 p) => new Vector3Int(Mathf.RoundToInt(p.x * 10000f), Mathf.RoundToInt(p.y * 10000f), Mathf.RoundToInt(p.z * 10000f));
            for (int s = 0; s < mesh.subMeshCount; s++)
            {
                if (mesh.GetTopology(s) != MeshTopology.Triangles) continue;
                var tris = mesh.GetTriangles(s);
                for (int t = 0; t + 2 < tris.Length; t += 3)
                {
                    Vector3 a = v[tris[t]], b = v[tris[t + 1]], c = v[tris[t + 2]];
                    var n = Vector3.Cross(b - a, c - a);
                    if (n.sqrMagnitude < 1e-20f) continue;
                    n.Normalize();
                    for (int k = 0; k < 3; k++)
                    {
                        var key = Key(v[tris[t + k]]);
                        if (!dirs.TryGetValue(key, out var list)) dirs[key] = list = new List<Vector3>(4);
                        bool seen = false;
                        foreach (var d in list) if (Vector3.Dot(d, n) > 0.999f) { seen = true; break; }
                        if (!seen) list.Add(n);
                    }
                }
            }
            var outNormals = new List<Vector3>(count);
            for (int i = 0; i < count; i++)
            {
                var sum = Vector3.zero;
                if (dirs.TryGetValue(Key(v[i]), out var list)) foreach (var d in list) sum += d;
                outNormals.Add(sum.sqrMagnitude > 1e-12f ? sum.normalized : Vector3.up);
            }
            mesh.SetUVs(3, outNormals);
        }
    }

    [System.Serializable]
    public class HandPaintSet
    {
        public string name;
        public string albedo;
        public string[] materials;
    }

    [System.Serializable]
    public class HandPaintShaderSettings
    {
        public string shadow_tint = "#6a5878";
        public float shadow_strength = 0.55f;
        public float shadow_softness = 0.35f;
        public string outline_color = "#2b1a10";
        public float outline_width_px = 2f;
        public float outline_opacity = 1f;
        public float outline_jitter = 0f;
        public float outline_jitter_scale = 0.3f;
        public float exposure = 1f;
        public string ambient_tint = "#ffffff";
        public string light_mode = "baked";
    }

    [System.Serializable]
    public class HandPaintCel
    {
        // one source material, already resolved with the shader settings (see shader.cel_resolve)
        public string material;
        public float bands = 3f;
        public float softness = 0.1f;
        public float wrap = 0.25f;
        public float[] shadow_ratio;
        public float[] light_ratio;
        public float shadow_amount = 1f;
        public float light_amount = 1f;
    }

    [System.Serializable]
    public class HandPaintManifest
    {
        public string format;
        public int version;
        public string name;
        public string model;
        public string state;
        public int lock_n;
        public HandPaintSet[] sets;
        public HandPaintShaderSettings shader;
        public string light_mode;
        public HandPaintCel[] cel_resolved;
    }

    public static class HandPaintSetup
    {
        public const string ShaderName = "HandPaint/Painted";

        [MenuItem("Tools/HandPaint/Check Shader")]
        public static void CheckShader()
        {
            var shader = Shader.Find(ShaderName);
            if (shader == null) { Debug.LogError($"HandPaint: shader '{ShaderName}' not found; is HandPaintPainted.shader in the project?"); return; }
            var msgs = ShaderUtil.GetShaderMessages(shader);
            int errors = 0;
            foreach (var m in msgs)
            {
                if (m.severity == UnityEditor.Rendering.ShaderCompilerMessageSeverity.Error) { errors++; Debug.LogError($"HandPaint shader: {m.message} (line {m.line}, {m.platform})"); }
                else Debug.LogWarning($"HandPaint shader: {m.message} (line {m.line})");
            }
            if (errors == 0 && !ShaderUtil.ShaderHasError(shader))
                Debug.Log($"HandPaint: shader '{ShaderName}' compiled with no errors ({shader.passCount} passes)");
        }

        [MenuItem("Tools/HandPaint/Set Up All Assets")]
        public static void SetUpAll()
        {
            foreach (var guid in AssetDatabase.FindAssets("t:TextAsset", new[] { HandPaintPostprocessor.Root.TrimEnd('/') }))
            {
                var p = AssetDatabase.GUIDToAssetPath(guid);
                if (p.EndsWith(".handpaint.json")) SetUp(p);
            }
        }

        static Color Hex(string hex, Color fallback)
        {
            return !string.IsNullOrEmpty(hex) && ColorUtility.TryParseHtmlString(hex, out var c) ? c : fallback;
        }

        public static void SetUp(string manifestPath)
        {
            var info = JsonUtility.FromJson<HandPaintManifest>(File.ReadAllText(manifestPath));
            if (info == null || info.sets == null) { Debug.LogError($"HandPaint: cannot read {manifestPath}"); return; }
            var shader = Shader.Find(ShaderName);
            if (shader == null) { Debug.LogError($"HandPaint: shader '{ShaderName}' not found; import HandPaintPainted.shader first"); return; }
            var s = info.shader ?? new HandPaintShaderSettings();
            string dir = Path.GetDirectoryName(manifestPath).Replace('\\', '/');
            string modelPath = $"{dir}/{info.model}";
            var importer = AssetImporter.GetAtPath(modelPath) as ModelImporter;
            if (importer == null) Debug.LogWarning($"HandPaint: model {modelPath} not imported yet; run Tools > HandPaint > Set Up All Assets after the import");

            bool cel = (info.light_mode ?? s.light_mode) == "cel";
            var celBy = new Dictionary<string, HandPaintCel>();
            if (info.cel_resolved != null) foreach (var c in info.cel_resolved) if (c != null && c.material != null) celBy[c.material] = c;
            bool remapped = false;
            foreach (var set in info.sets)
            {
                var tex = AssetDatabase.LoadAssetAtPath<Texture2D>($"{dir}/{set.albedo}");
                if (tex == null) Debug.LogWarning($"HandPaint: albedo {dir}/{set.albedo} not found");
                // baked: one material per texture set; cel: one per source material, each with its palette ratios
                var groups = new List<(string path, string[] sources, HandPaintCel celData)>();
                if (cel && set.materials != null && set.materials.Length > 0)
                    foreach (var src in set.materials)
                        groups.Add(($"{dir}/{info.name}_{src}.mat", new[] { src }, celBy.TryGetValue(src, out var cd) ? cd : null));
                else
                    groups.Add(($"{dir}/{info.name}_{set.name}.mat", set.materials ?? new string[0], null));

                foreach (var g in groups)
                {
                    var mat = AssetDatabase.LoadAssetAtPath<Material>(g.path);
                    if (mat == null)
                    {
                        mat = new Material(shader);
                        AssetDatabase.CreateAsset(mat, g.path);
                    }
                    mat.shader = shader;
                    mat.SetTexture("_BaseMap", tex);
                    mat.SetColor("_ShadowTint", Hex(s.shadow_tint, new Color(0.416f, 0.345f, 0.471f)));
                    mat.SetFloat("_ShadowStrength", s.shadow_strength);
                    mat.SetFloat("_Exposure", s.exposure);
                    mat.SetColor("_AmbientTint", Hex(s.ambient_tint, Color.white));
                    mat.SetColor("_OutlineColor", Hex(s.outline_color, new Color(0.17f, 0.1f, 0.06f)));
                    mat.SetFloat("_OutlineWidth", s.outline_width_px);
                    mat.SetFloat("_OutlineOpacity", s.outline_opacity);
                    mat.SetFloat("_OutlineJitter", s.outline_jitter);
                    mat.SetFloat("_OutlineJitterScale", s.outline_jitter_scale);
                    mat.SetFloat("_CelOn", cel ? 1f : 0f);
                    if (cel && g.celData == null) Debug.LogWarning($"HandPaint: no cel data for {string.Join(",", g.sources)}; using defaults");
                    if (g.celData != null)
                    {
                        var c = g.celData;
                        mat.SetFloat("_CelBands", c.bands);
                        mat.SetFloat("_CelSoftness", c.softness);
                        mat.SetFloat("_CelWrap", c.wrap);
                        if (c.shadow_ratio != null && c.shadow_ratio.Length == 3) mat.SetVector("_CelShadowRatio", new Vector4(c.shadow_ratio[0], c.shadow_ratio[1], c.shadow_ratio[2], 0));
                        if (c.light_ratio != null && c.light_ratio.Length == 3) mat.SetVector("_CelLightRatio", new Vector4(c.light_ratio[0], c.light_ratio[1], c.light_ratio[2], 0));
                        mat.SetFloat("_CelShadowAmount", c.shadow_amount);
                        mat.SetFloat("_CelLightAmount", c.light_amount);
                    }
                    EditorUtility.SetDirty(mat);

                    if (importer != null)
                    {
                        var map = importer.GetExternalObjectMap();
                        foreach (var src in g.sources)
                        {
                            var id = new AssetImporter.SourceAssetIdentifier(typeof(Material), src);
                            if (map.TryGetValue(id, out var cur) && cur == mat) continue;
                            importer.AddRemap(id, mat);
                            remapped = true;
                        }
                    }
                }
            }
            AssetDatabase.SaveAssets();
            if (remapped) importer.SaveAndReimport();

            var model = AssetDatabase.LoadAssetAtPath<GameObject>(modelPath);
            string prefabPath = $"{dir}/{info.name}.prefab";
            if (model != null && AssetDatabase.LoadAssetAtPath<GameObject>(prefabPath) == null)
            {
                var inst = (GameObject)PrefabUtility.InstantiatePrefab(model);
                PrefabUtility.SaveAsPrefabAsset(inst, prefabPath);
                Object.DestroyImmediate(inst);
            }
            string state = info.state == "locked" ? $"locked #{info.lock_n}" : "draft (not locked)";
            Debug.Log($"HandPaint: set up {info.name} ({state}) in {dir}");
        }
    }
}
