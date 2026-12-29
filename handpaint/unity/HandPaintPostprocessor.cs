// HandPaint import for Unity (written for Unity 6, URP 17). Put this file in any Editor folder.
//
// Everything under Assets/HandPaint/ that `hp export unity` wrote is set up on import:
//  - textures: sRGB, no alpha, mipmaps; the wrap mode comes from the export (Repeat for a texture that tiles),
//    and a wrap mode you set by hand is kept;
//  - normal maps you add there (named ..._normal, or with Texture Type set to Normal map) stay normal maps;
//  - models: scale 1, no cameras or lights, and smoothed normals in UV channel 3 for the outline;
//  - <name>.handpaint.json: makes one material per texture set (per source material in cel mode)
//    with the HandPaint/Painted shader,
//    remaps the model's materials to them and makes a prefab next to the model.
// Menu: Tools > HandPaint > Set Up All Assets runs the last part again for every asset.
//
// Exporting again is safe: `hp export unity` keeps every file name (so every GUID), the materials and the
// prefab are made once and then only updated, and a material value you changed by hand in Unity is kept
// (the console lists them; Tools > HandPaint > Reset Selected Materials To Export drops them).
// Tools > HandPaint > View > Unlit shows the albedo only, to check colours before the shading.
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
            // a normal map you put next to an asset for the material's "Use normal map" switch: not a colour picture
            if (HandPaintNormalMap.Is(assetPath, ti)) { ti.textureType = TextureImporterType.NormalMap; return; }
            ti.textureType = TextureImporterType.Default;
            ti.sRGBTexture = true;
            ti.alphaSource = TextureImporterAlphaSource.None;
            ti.mipmapEnabled = true;
            // only a first value, for a new export: HandPaintWrap sets the exported one. Setting it on every import would
            // undo a wrap mode chosen in the Inspector.
            if (ti.importSettingsMissing && assetPath.EndsWith("_albedo.png")) ti.wrapMode = TextureWrapMode.Clamp;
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

    /// <summary>Colour check: Unlit shows every HandPaint material's albedo as it is (no light, shadow, fog or
    /// outline), so a wrong colour there comes from the texture import; Shaded turns the shading and outline
    /// back on. Editor only: a player build always draws Shaded.</summary>
    [InitializeOnLoad]
    public static class HandPaintView
    {
        const string Key = "HandPaint.View";
        const string MenuUnlit = "Tools/HandPaint/View/Unlit (colour check)";
        const string MenuShaded = "Tools/HandPaint/View/Shaded (cel + outline)";

        static HandPaintView() { EditorApplication.delayCall += () => Apply(EditorPrefs.GetInt(Key, 0)); }

        static void Apply(int mode)
        {
            EditorPrefs.SetInt(Key, mode);
            Shader.SetGlobalFloat("_HandPaintView", mode);
            UnityEditorInternal.InternalEditorUtility.RepaintAllViews();
        }

        [MenuItem(MenuUnlit, false, 0)] static void Unlit() { Apply(1); Debug.Log("HandPaint view: Unlit (albedo only)"); }
        [MenuItem(MenuUnlit, true)] static bool UnlitCheck() { Menu.SetChecked(MenuUnlit, EditorPrefs.GetInt(Key, 0) == 1); return true; }
        [MenuItem(MenuShaded, false, 1)] static void Shaded() { Apply(0); Debug.Log("HandPaint view: Shaded (cel + outline)"); }
        [MenuItem(MenuShaded, true)] static bool ShadedCheck() { Menu.SetChecked(MenuShaded, EditorPrefs.GetInt(Key, 0) == 0); return true; }

        [MenuItem("Tools/HandPaint/Check Colour Setup")]
        public static void CheckColour()
        {
            int problems = 0;
            if (PlayerSettings.colorSpace != ColorSpace.Linear)
            { problems++; Debug.LogWarning("HandPaint: Project Settings > Player > Color Space is Gamma; set it to Linear or colours look washed out"); }
            foreach (var guid in AssetDatabase.FindAssets("t:Texture2D", new[] { HandPaintPostprocessor.Root.TrimEnd('/') }))
            {
                var path = AssetDatabase.GUIDToAssetPath(guid);
                var ti = AssetImporter.GetAtPath(path) as TextureImporter;
                if (ti == null || HandPaintNormalMap.Is(path, ti)) continue;
                ti.GetSourceTextureWidthAndHeight(out int w, out int h);
                if (!ti.sRGBTexture) { problems++; Debug.LogWarning($"HandPaint: {path} has sRGB off; colours will be too light"); }
                if (Mathf.Max(w, h) > ti.maxTextureSize) { problems++; Debug.LogWarning($"HandPaint: {path} is {w}x{h} but Max Size is {ti.maxTextureSize}; it is scaled down"); }
                if (ti.textureCompression != TextureImporterCompression.Uncompressed)
                    Debug.Log($"HandPaint: {path} is compressed ({ti.textureCompression}); for an exact colour check set Compression to None for a moment");
            }
            Debug.Log(problems == 0 ? "HandPaint: colour setup looks right" : $"HandPaint: {problems} colour setup problem(s), see above");
        }
    }

    /// <summary>Which textures under Assets/HandPaint are normal maps: the ones whose Texture Type you set to Normal map,
    /// and the ones named like it (rock_normal.png, rock_NormalGL.png, rock_nrm.png, rock_N.png).</summary>
    public static class HandPaintNormalMap
    {
        public static bool Is(string path, TextureImporter ti)
        {
            if (path.EndsWith("_albedo.png")) return false;     // written by the export
            if (ti.textureType == TextureImporterType.NormalMap) return true;
            string n = Path.GetFileNameWithoutExtension(path);
            return n.EndsWith("_N") || System.Text.RegularExpressions.Regex.IsMatch(n, "_(normal|normalgl|nrm|nor)$",
                System.Text.RegularExpressions.RegexOptions.IgnoreCase);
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

    /// <summary>Wrap mode of an exported albedo, per axis. What HandPaint last wrote is kept in the texture's .meta
    /// (importer userData), so a wrap mode changed by hand afterwards is noticed and kept.</summary>
    public static class HandPaintWrap
    {
        const string Mark = "HandPaint.wrap=";
        // versions before 0.1.12 set Clamp on every import, so with no record Clamp is theirs and anything else is yours
        const string Before = "Clamp,Clamp";

        static string Step(string current, string last, string wanted, bool reset)
        {
            if (current == wanted) return "same";
            if (current != last && !reset) return "kept";
            return "write";
        }

        /// <summary>Returns true when a wrap mode set by hand was kept.</summary>
        public static bool Apply(string path, string u, string v, bool reset)
        {
            if (string.IsNullOrEmpty(u) || string.IsNullOrEmpty(v)) return false;   // exported before 0.1.12
            var ti = AssetImporter.GetAtPath(path) as TextureImporter;
            if (ti == null) return false;
            var modeU = u == "repeat" ? TextureWrapMode.Repeat : TextureWrapMode.Clamp;
            var modeV = v == "repeat" ? TextureWrapMode.Repeat : TextureWrapMode.Clamp;
            string data = ti.userData ?? "";
            bool marked = data.StartsWith(Mark);
            string wanted = $"{modeU},{modeV}";
            string step = Step($"{ti.wrapModeU},{ti.wrapModeV}", marked ? data.Substring(Mark.Length) : Before, wanted, reset);
            if (step == "kept") return true;
            if (step == "same" && (data == Mark + wanted || (data != "" && !marked))) return false;
            ti.wrapModeU = modeU;
            ti.wrapModeV = modeV;
            if (marked || data == "") ti.userData = Mark + wanted;   // never over another tool's note
            ti.SaveAndReimport();
            return false;
        }
    }

    [System.Serializable]
    public class HandPaintSet
    {
        public string name;
        public string albedo;
        public string wrap_u;   // "repeat" or "clamp"; empty in exports before 0.1.12
        public string wrap_v;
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
        public string id;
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

        // ---- what HandPaint last wrote into each material, kept in the material's .meta (importer userData),
        // so a value changed by hand afterwards is noticed and kept
        [System.Serializable]
        class Written { public List<string> keys = new List<string>(); public List<string> values = new List<string>(); }

        static Written ReadWritten(string path)
        {
            var imp = AssetImporter.GetAtPath(path);
            if (imp == null || string.IsNullOrEmpty(imp.userData) || !imp.userData.StartsWith("{\"keys\"")) return new Written();
            try { return JsonUtility.FromJson<Written>(imp.userData) ?? new Written(); } catch { return new Written(); }
        }

        static void SaveWritten(string path, Written w)
        {
            var imp = AssetImporter.GetAtPath(path);
            if (imp == null) return;
            var json = JsonUtility.ToJson(w);
            if (imp.userData == json) return;
            imp.userData = json;
            EditorUtility.SetDirty(imp);
            AssetDatabase.WriteImportSettingsIfDirty(path);
        }

        static string F(float f) => f.ToString("R", System.Globalization.CultureInfo.InvariantCulture);

        class MatWriter
        {
            readonly Material mat; public readonly Written w; public readonly List<string> kept = new List<string>(); readonly bool fresh;
            public MatWriter(Material m, Written written, bool isNew) { mat = m; w = written; fresh = isNew; }
            string Last(string k) { int i = w.keys.IndexOf(k); return i < 0 ? null : w.values[i]; }
            void Remember(string k, string v) { int i = w.keys.IndexOf(k); if (i < 0) { w.keys.Add(k); w.values.Add(v); } else w.values[i] = v; }
            bool Mine(string k, string cur) { var last = Last(k); if (fresh || last == null || last == cur) return true; kept.Add(k); return false; }

            public void SetShader(Shader sh)
            {
                string cur = mat.shader != null ? mat.shader.name : "";
                if (!Mine("shader", cur)) return;
                if (mat.shader != sh) mat.shader = sh;
                Remember("shader", mat.shader.name);
            }
            public void Tex(string p, Texture t)
            {
                if (t == null || !mat.HasProperty(p)) return;   // a missing texture never blanks the material
                string cur = AssetDatabase.GetAssetPath(mat.GetTexture(p));
                if (!Mine(p, cur)) return;
                mat.SetTexture(p, t);
                Remember(p, AssetDatabase.GetAssetPath(mat.GetTexture(p)));
            }
            public void Float(string p, float v)
            {
                if (!mat.HasProperty(p)) return;
                if (!Mine(p, F(mat.GetFloat(p)))) return;
                mat.SetFloat(p, v);
                Remember(p, F(mat.GetFloat(p)));
            }
            public void Col(string p, Color c)
            {
                if (!mat.HasProperty(p)) return;
                if (!Mine(p, ColorUtility.ToHtmlStringRGBA(mat.GetColor(p)))) return;
                mat.SetColor(p, c);
                Remember(p, ColorUtility.ToHtmlStringRGBA(mat.GetColor(p)));
            }
            public void Vec(string p, Vector4 v)
            {
                if (!mat.HasProperty(p)) return;
                var c = mat.GetVector(p);
                if (!Mine(p, $"{F(c.x)},{F(c.y)},{F(c.z)},{F(c.w)}")) return;
                mat.SetVector(p, v);
                c = mat.GetVector(p);
                Remember(p, $"{F(c.x)},{F(c.y)},{F(c.z)},{F(c.w)}");
            }
        }

        static readonly HashSet<string> resetWrap = new HashSet<string>();   // textures whose wrap mode goes back to the export

        [MenuItem("Tools/HandPaint/Reset Selected Materials To Export")]
        public static void ResetSelected()
        {
            int n = 0;
            foreach (var o in Selection.objects)
            {
                if (!(o is Material)) continue;
                var path = AssetDatabase.GetAssetPath(o);
                if (!path.StartsWith(HandPaintPostprocessor.Root)) continue;
                SaveWritten(path, new Written());   // forget the record: the next set-up writes every value again
                var m = (Material)o;
                var tex = m.HasProperty("_BaseMap") ? m.GetTexture("_BaseMap") : null;
                if (tex != null) resetWrap.Add(AssetDatabase.GetAssetPath(tex));
                n++;
            }
            if (n == 0) { Debug.LogWarning("HandPaint: select one or more HandPaint materials first"); return; }
            try { SetUpAll(); } finally { resetWrap.Clear(); }
            Debug.Log($"HandPaint: {n} material(s) set back to the exported values");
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
            int made = 0, updated = 0;
            foreach (var set in info.sets)
            {
                string texPath = $"{dir}/{set.albedo}";
                if (HandPaintWrap.Apply(texPath, set.wrap_u, set.wrap_v, resetWrap.Contains(texPath)))
                    Debug.Log($"HandPaint: kept the wrap mode you set on {set.albedo}; the export asks for U {set.wrap_u}, V {set.wrap_v}");
                var tex = AssetDatabase.LoadAssetAtPath<Texture2D>(texPath);
                if (tex == null) Debug.LogWarning($"HandPaint: albedo {dir}/{set.albedo} not found; the material keeps its old texture");
                // one material per source material in every light mode, so switching modes never makes new ones
                var groups = new List<(string path, string[] sources, HandPaintCel celData)>();
                if (set.materials != null && set.materials.Length > 0)
                    foreach (var src in set.materials)
                        groups.Add(($"{dir}/{info.name}_{src}.mat", new[] { src }, celBy.TryGetValue(src, out var cd) ? cd : null));
                else
                    groups.Add(($"{dir}/{info.name}_{set.name}.mat", new string[0], null));

                foreach (var g in groups)
                {
                    var mat = AssetDatabase.LoadAssetAtPath<Material>(g.path);
                    bool isNew = mat == null;
                    if (isNew)
                    {
                        mat = new Material(shader);
                        AssetDatabase.CreateAsset(mat, g.path);
                        made++;
                    }
                    else updated++;
                    var w = new MatWriter(mat, isNew ? new Written() : ReadWritten(g.path), isNew);
                    w.SetShader(shader);
                    w.Tex("_BaseMap", tex);
                    w.Col("_ShadowTint", Hex(s.shadow_tint, new Color(0.416f, 0.345f, 0.471f)));
                    w.Float("_ShadowStrength", s.shadow_strength);
                    w.Float("_Exposure", s.exposure);
                    w.Col("_AmbientTint", Hex(s.ambient_tint, Color.white));
                    w.Col("_OutlineColor", Hex(s.outline_color, new Color(0.17f, 0.1f, 0.06f)));
                    w.Float("_OutlineWidth", s.outline_width_px);
                    w.Float("_OutlineOpacity", s.outline_opacity);
                    w.Float("_OutlineJitter", s.outline_jitter);
                    w.Float("_OutlineJitterScale", s.outline_jitter_scale);
                    w.Float("_CelOn", cel ? 1f : 0f);
                    if (cel && g.celData == null) Debug.LogWarning($"HandPaint: no cel data for {string.Join(",", g.sources)}; using defaults");
                    if (g.celData != null)
                    {
                        var c = g.celData;
                        w.Float("_CelBands", c.bands);
                        w.Float("_CelSoftness", c.softness);
                        w.Float("_CelWrap", c.wrap);
                        if (c.shadow_ratio != null && c.shadow_ratio.Length == 3) w.Vec("_CelShadowRatio", new Vector4(c.shadow_ratio[0], c.shadow_ratio[1], c.shadow_ratio[2], 0));
                        if (c.light_ratio != null && c.light_ratio.Length == 3) w.Vec("_CelLightRatio", new Vector4(c.light_ratio[0], c.light_ratio[1], c.light_ratio[2], 0));
                        w.Float("_CelShadowAmount", c.shadow_amount);
                        w.Float("_CelLightAmount", c.light_amount);
                    }
                    EditorUtility.SetDirty(mat);
                    AssetDatabase.SaveAssetIfDirty(mat);
                    SaveWritten(g.path, w.w);
                    if (w.kept.Count > 0)
                        Debug.Log($"HandPaint: kept your changes on {Path.GetFileName(g.path)}: {string.Join(", ", w.kept)} " +
                                  "(Tools > HandPaint > Reset Selected Materials To Export drops them)");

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

            // the prefab is made once; after that the model, materials and texture update under it
            var model = AssetDatabase.LoadAssetAtPath<GameObject>(modelPath);
            string prefabPath = $"{dir}/{info.name}.prefab";
            bool prefabNew = false;
            if (model != null && AssetDatabase.LoadAssetAtPath<GameObject>(prefabPath) == null)
            {
                var inst = (GameObject)PrefabUtility.InstantiatePrefab(model);
                PrefabUtility.SaveAsPrefabAsset(inst, prefabPath);
                Object.DestroyImmediate(inst);
                prefabNew = true;
            }
            string state = info.state == "locked" ? $"locked #{info.lock_n}" : "draft (not locked)";
            Debug.Log($"HandPaint: set up {info.name} ({state}) in {dir}: {made} new material(s), {updated} updated" +
                      (prefabNew ? ", prefab made" : ", prefab kept"));
        }

    }
}
