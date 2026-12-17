// HandPaint game shader for URP (written for Unity 6 / URP 17).
// Light and shade are painted into the albedo, so this shader shows the albedo as it is and adds only:
//  - shadows cast by other objects, tinted (not black) and only on faces turned to the light,
//  - an outline around the silhouette with the same pixel width at any distance (inverted hull).
// Tools > HandPaint > View > Unlit shows the albedo only, to check colours before the shading.
// The outline reads smoothed normals from UV channel 3, written by HandPaintPostprocessor on import.
// Shadow softness is the URP asset's soft shadow setting, not a material property.
// Cel mode (_CelOn = 1): the albedo is the flat paint (no form light) and this shader splits the main
// light into 2 or 3 steps itself, using the palette's shadow and light colours as ratios to the base
// colour. Cast shadows fall into the dark step. Same maths as hpCelRatio in hp_material.js.
Shader "HandPaint/Painted"
{
    Properties
    {
        [MainTexture] _BaseMap ("Albedo (painted)", 2D) = "white" {}
        _ShadowTint ("Shadow tint", Color) = (0.416, 0.345, 0.471, 1)
        _ShadowStrength ("Shadow strength", Range(0, 1)) = 0.55
        _Exposure ("Exposure", Range(0.2, 3)) = 1
        _AmbientTint ("Ambient tint", Color) = (1, 1, 1, 1)
        _OutlineColor ("Outline color", Color) = (0.17, 0.1, 0.06, 1)
        _OutlineWidth ("Outline width (px at 1080p)", Range(0, 12)) = 2
        _OutlineOpacity ("Outline opacity", Range(0, 1)) = 1
        _OutlineJitter ("Outline hand-drawn thick-thin", Range(0, 1)) = 0
        _OutlineJitterScale ("Outline swell length (m)", Range(0.02, 5)) = 0.3
        [Toggle] _CelOn ("Cel mode (light steps follow the light)", Float) = 0
        _CelBands ("Cel steps", Range(2, 3)) = 3
        _CelSoftness ("Cel step softness", Range(0, 1)) = 0.1
        _CelWrap ("Cel light wrap", Range(0, 1)) = 0.25
        _CelShadowRatio ("Cel shadow / base colour", Vector) = (0.6, 0.6, 0.6, 0)
        _CelLightRatio ("Cel light / base colour", Vector) = (1.2, 1.2, 1.2, 0)
        _CelShadowAmount ("Cel shadow amount", Range(0, 1)) = 1
        _CelLightAmount ("Cel light amount", Range(0, 1)) = 1
    }

    SubShader
    {
        Tags { "RenderType" = "Opaque" "RenderPipeline" = "UniversalPipeline" "Queue" = "Geometry" }
        LOD 100

        HLSLINCLUDE
        #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"

        CBUFFER_START(UnityPerMaterial)
        float4 _BaseMap_ST;
        half4 _ShadowTint;
        half _ShadowStrength;
        half _Exposure;
        half4 _AmbientTint;
        half4 _OutlineColor;
        float _OutlineWidth;
        half _OutlineOpacity;
        float _OutlineJitter;
        float _OutlineJitterScale;
        half _CelOn;
        half _CelBands;
        half _CelSoftness;
        half _CelWrap;
        half4 _CelShadowRatio;
        half4 _CelLightRatio;
        half _CelShadowAmount;
        half _CelLightAmount;
        CBUFFER_END

        TEXTURE2D(_BaseMap);
        SAMPLER(sampler_BaseMap);
        // colour check (Tools > HandPaint > View): 0 = normal shading and outline, 1 = the albedo as it is,
        // no light, no shadow, no fog, no outline. A global, so one switch covers every HandPaint material.
        float _HandPaintView;
        // same noise as hp_material.js (HP_NOISE_GLSL)
        float HpHash(float3 p) { p = frac(p * 0.3183099 + 0.1); p *= 17.0; return frac(p.x * p.y * p.z * (p.x + p.y + p.z)); }
        float HpNoise(float3 x)
        {
            float3 i = floor(x); float3 f = frac(x); f = f * f * (3.0 - 2.0 * f);
            return lerp(lerp(lerp(HpHash(i), HpHash(i + float3(1, 0, 0)), f.x), lerp(HpHash(i + float3(0, 1, 0)), HpHash(i + float3(1, 1, 0)), f.x), f.y),
                        lerp(lerp(HpHash(i + float3(0, 0, 1)), HpHash(i + float3(1, 0, 1)), f.x), lerp(HpHash(i + float3(0, 1, 1)), HpHash(i + float3(1, 1, 1)), f.x), f.y), f.z);
        }
        float HpOutlineFactor(float3 p, float jitter, float scale)
        {
            if (jitter <= 0.0) return 1.0;
            float3 q = p / max(scale, 0.001);
            float n = 0.65 * HpNoise(q) + 0.35 * HpNoise(q * 2.7 + float3(13.1, 7.7, 3.3));
            n = clamp((n * 2.0 - 1.0) * 1.6, -1.0, 1.0);
            return max(0.08, 1.0 + jitter * 0.92 * n);
        }
        // brightness ratio to the flat paint for one pixel, in linear space
        half3 HpCelRatio(half lam, half shadowMask)
        {
            half s = saturate((lam + _CelWrap) / (1.0 + _CelWrap));
            s = min(s, shadowMask);
            half k = max(_CelBands, 2.0);
            half f = s * (k - 1.0);
            half i = floor(f);
            s = saturate((i + smoothstep(0.5 - _CelSoftness * 0.5, 0.5 + _CelSoftness * 0.5 + 1e-4, f - i)) / (k - 1.0));
            half darkT = smoothstep(0.0, 0.5, s);
            half litT = smoothstep(0.5, 1.0, s);
            half3 dark = _CelShadowRatio.rgb + (1.0 - _CelShadowRatio.rgb) * (1.0 - _CelShadowAmount * (1.0 - darkT));
            half3 lit = 1.0 + (_CelLightRatio.rgb - 1.0) * litT * _CelLightAmount;
            return pow(max(s < 0.5 ? dark : lit, 0.0), 2.2);
        }
        ENDHLSL

        Pass
        {
            Name "ForwardLit"
            Tags { "LightMode" = "UniversalForward" }
            Cull Back
            ZWrite On

            HLSLPROGRAM
            #pragma target 3.0
            #pragma vertex Vert
            #pragma fragment Frag
            #pragma multi_compile _ _MAIN_LIGHT_SHADOWS _MAIN_LIGHT_SHADOWS_CASCADE _MAIN_LIGHT_SHADOWS_SCREEN
            #pragma multi_compile_fragment _ _SHADOWS_SOFT _SHADOWS_SOFT_LOW _SHADOWS_SOFT_MEDIUM _SHADOWS_SOFT_HIGH
            #pragma multi_compile_fog
            #pragma multi_compile_instancing
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Lighting.hlsl"

            struct Attributes
            {
                float4 positionOS : POSITION;
                float3 normalOS   : NORMAL;
                float2 uv         : TEXCOORD0;
                UNITY_VERTEX_INPUT_INSTANCE_ID
            };

            struct Varyings
            {
                float4 positionCS : SV_POSITION;
                float3 positionWS : TEXCOORD0;
                float3 normalWS   : TEXCOORD1;
                float2 uv         : TEXCOORD2;
                float  fogFactor  : TEXCOORD3;
                float4 screenPos  : TEXCOORD4; // for screen-space shadows (URP "screen space shadows" feature)
                UNITY_VERTEX_INPUT_INSTANCE_ID
                UNITY_VERTEX_OUTPUT_STEREO
            };

            Varyings Vert(Attributes input)
            {
                Varyings o = (Varyings)0;
                UNITY_SETUP_INSTANCE_ID(input);
                UNITY_TRANSFER_INSTANCE_ID(input, o);
                UNITY_INITIALIZE_VERTEX_OUTPUT_STEREO(o);
                o.positionWS = TransformObjectToWorld(input.positionOS.xyz);
                o.positionCS = TransformWorldToHClip(o.positionWS);
                o.screenPos = ComputeScreenPos(o.positionCS);
                o.normalWS = TransformObjectToWorldNormal(input.normalOS);
                o.uv = TRANSFORM_TEX(input.uv, _BaseMap);
                o.fogFactor = ComputeFogFactor(o.positionCS.z);
                return o;
            }

            half4 Frag(Varyings input) : SV_Target
            {
                UNITY_SETUP_INSTANCE_ID(input);
                UNITY_SETUP_STEREO_EYE_INDEX_POST_VERTEX(input);
                half3 albedo = SAMPLE_TEXTURE2D(_BaseMap, sampler_BaseMap, input.uv).rgb;
                if (_HandPaintView > 0.5) return half4(albedo, 1.0);

            #if defined(_MAIN_LIGHT_SHADOWS_SCREEN)
                // the clip-space position from the vertex stage, not SV_POSITION (pixel units here)
                float4 shadowCoord = input.screenPos;
            #else
                float4 shadowCoord = TransformWorldToShadowCoord(input.positionWS);
            #endif
                Light mainLight = GetMainLight(shadowCoord);
                if (_CelOn > 0.5)
                {
                    half lam = dot(normalize(input.normalWS), mainLight.direction);
                    half3 cel = min(albedo * _Exposure * _AmbientTint.rgb * HpCelRatio(lam, mainLight.shadowAttenuation), 1.0);
                    return half4(MixFog(cel, input.fogFactor), 1.0);
                }
                // faces turned away from the light are already painted dark: no cast shadow on top
                half facing = smoothstep(0.0, 0.2, dot(normalize(input.normalWS), mainLight.direction));
                half lit = lerp(1.0, mainLight.shadowAttenuation, facing);

                half3 color = albedo * _Exposure * _AmbientTint.rgb
                    * lerp(half3(1.0, 1.0, 1.0), _ShadowTint.rgb, (1.0 - lit) * _ShadowStrength);
                color = MixFog(color, input.fogFactor);
                return half4(color, 1.0);
            }
            ENDHLSL
        }

        Pass
        {
            Name "Outline"
            Tags { "LightMode" = "SRPDefaultUnlit" }
            Cull Front
            ZWrite On
            Blend SrcAlpha OneMinusSrcAlpha

            HLSLPROGRAM
            #pragma target 3.0
            #pragma vertex Vert
            #pragma fragment Frag
            #pragma multi_compile_fog
            #pragma multi_compile_instancing

            struct Attributes
            {
                float4 positionOS : POSITION;
                float3 normalOS   : NORMAL;
                float3 smoothOS   : TEXCOORD3; // smoothed normal from HandPaintPostprocessor
                UNITY_VERTEX_INPUT_INSTANCE_ID
            };

            struct Varyings
            {
                float4 positionCS : SV_POSITION;
                float  fogFactor  : TEXCOORD0;
                UNITY_VERTEX_INPUT_INSTANCE_ID
                UNITY_VERTEX_OUTPUT_STEREO
            };

            Varyings Vert(Attributes input)
            {
                Varyings o = (Varyings)0;
                UNITY_SETUP_INSTANCE_ID(input);
                UNITY_TRANSFER_INSTANCE_ID(input, o);
                UNITY_INITIALIZE_VERTEX_OUTPUT_STEREO(o);
                float3 n = dot(input.smoothOS, input.smoothOS) > 0.25 ? input.smoothOS : input.normalOS;
                float4 clip = TransformObjectToHClip(input.positionOS.xyz);
                float3 nVS = TransformWorldToViewDir(TransformObjectToWorldNormal(n), true);
                float2 nc = mul((float2x3)UNITY_MATRIX_P, nVS);
                float l = length(nc);
                nc = l > 1e-5 ? nc / l : float2(0.0, 0.0);
                // the swell follows mesh vertices here; long edges with no vertices in between only taper
                float px = _OutlineWidth * _ScreenParams.y / 1080.0 * HpOutlineFactor(input.positionOS.xyz, _OutlineJitter, _OutlineJitterScale);
                clip.xy += nc * px * 2.0 / _ScreenParams.xy * clip.w;
                // nothing to draw: put the hull outside the screen
                o.positionCS = (_OutlineWidth <= 0.001 || _OutlineOpacity <= 0.001 || _HandPaintView > 0.5) ? float4(2.0, 2.0, 2.0, 1.0) : clip;
                o.fogFactor = ComputeFogFactor(o.positionCS.z);
                return o;
            }

            half4 Frag(Varyings input) : SV_Target
            {
                UNITY_SETUP_INSTANCE_ID(input);
                UNITY_SETUP_STEREO_EYE_INDEX_POST_VERTEX(input);
                half3 color = MixFog(_OutlineColor.rgb, input.fogFactor);
                return half4(color, _OutlineOpacity);
            }
            ENDHLSL
        }

        Pass
        {
            Name "ShadowCaster"
            Tags { "LightMode" = "ShadowCaster" }
            ZWrite On
            ZTest LEqual
            ColorMask 0
            Cull Back

            HLSLPROGRAM
            #pragma target 3.0
            #pragma vertex Vert
            #pragma fragment Frag
            #pragma multi_compile_vertex _ _CASTING_PUNCTUAL_LIGHT_SHADOW
            #pragma multi_compile_instancing
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Shadows.hlsl"

            float3 _LightDirection;
            float3 _LightPosition;

            struct Attributes
            {
                float4 positionOS : POSITION;
                float3 normalOS   : NORMAL;
                UNITY_VERTEX_INPUT_INSTANCE_ID
            };

            struct Varyings
            {
                float4 positionCS : SV_POSITION;
                UNITY_VERTEX_INPUT_INSTANCE_ID
            };

            Varyings Vert(Attributes input)
            {
                Varyings o = (Varyings)0;
                UNITY_SETUP_INSTANCE_ID(input);
                UNITY_TRANSFER_INSTANCE_ID(input, o);
                float3 positionWS = TransformObjectToWorld(input.positionOS.xyz);
                float3 normalWS = TransformObjectToWorldNormal(input.normalOS);
            #if defined(_CASTING_PUNCTUAL_LIGHT_SHADOW)
                float3 lightDirectionWS = normalize(_LightPosition - positionWS);
            #else
                float3 lightDirectionWS = _LightDirection;
            #endif
                float4 positionCS = TransformWorldToHClip(ApplyShadowBias(positionWS, normalWS, lightDirectionWS));
            #if UNITY_REVERSED_Z
                positionCS.z = min(positionCS.z, UNITY_NEAR_CLIP_VALUE);
            #else
                positionCS.z = max(positionCS.z, UNITY_NEAR_CLIP_VALUE);
            #endif
                o.positionCS = positionCS;
                return o;
            }

            half4 Frag(Varyings input) : SV_Target
            {
                UNITY_SETUP_INSTANCE_ID(input);
                return 0;
            }
            ENDHLSL
        }

        Pass
        {
            Name "DepthOnly"
            Tags { "LightMode" = "DepthOnly" }
            ZWrite On
            ColorMask R
            Cull Back

            HLSLPROGRAM
            #pragma target 3.0
            #pragma vertex Vert
            #pragma fragment Frag
            #pragma multi_compile_instancing

            struct Attributes
            {
                float4 positionOS : POSITION;
                UNITY_VERTEX_INPUT_INSTANCE_ID
            };

            struct Varyings
            {
                float4 positionCS : SV_POSITION;
                UNITY_VERTEX_INPUT_INSTANCE_ID
                UNITY_VERTEX_OUTPUT_STEREO
            };

            Varyings Vert(Attributes input)
            {
                Varyings o = (Varyings)0;
                UNITY_SETUP_INSTANCE_ID(input);
                UNITY_TRANSFER_INSTANCE_ID(input, o);
                UNITY_INITIALIZE_VERTEX_OUTPUT_STEREO(o);
                o.positionCS = TransformObjectToHClip(input.positionOS.xyz);
                return o;
            }

            half Frag(Varyings input) : SV_Target
            {
                UNITY_SETUP_STEREO_EYE_INDEX_POST_VERTEX(input);
                return input.positionCS.z;
            }
            ENDHLSL
        }

        Pass
        {
            Name "DepthNormals"
            Tags { "LightMode" = "DepthNormals" }
            ZWrite On
            Cull Back

            HLSLPROGRAM
            #pragma target 3.0
            #pragma vertex Vert
            #pragma fragment Frag
            #pragma multi_compile_fragment _ _GBUFFER_NORMALS_OCT
            #pragma multi_compile_instancing

            struct Attributes
            {
                float4 positionOS : POSITION;
                float3 normalOS   : NORMAL;
                UNITY_VERTEX_INPUT_INSTANCE_ID
            };

            struct Varyings
            {
                float4 positionCS : SV_POSITION;
                float3 normalWS   : TEXCOORD0;
                UNITY_VERTEX_INPUT_INSTANCE_ID
                UNITY_VERTEX_OUTPUT_STEREO
            };

            Varyings Vert(Attributes input)
            {
                Varyings o = (Varyings)0;
                UNITY_SETUP_INSTANCE_ID(input);
                UNITY_TRANSFER_INSTANCE_ID(input, o);
                UNITY_INITIALIZE_VERTEX_OUTPUT_STEREO(o);
                o.positionCS = TransformObjectToHClip(input.positionOS.xyz);
                o.normalWS = TransformObjectToWorldNormal(input.normalOS);
                return o;
            }

            half4 Frag(Varyings input) : SV_Target
            {
                UNITY_SETUP_STEREO_EYE_INDEX_POST_VERTEX(input);
            #if defined(_GBUFFER_NORMALS_OCT)
                float3 n = normalize(input.normalWS);
                float2 oct = PackNormalOctQuadEncode(n);
                return half4(PackFloat2To888(saturate(oct * 0.5 + 0.5)), 0.0);
            #else
                return half4(NormalizeNormalPerPixel(input.normalWS), 0.0);
            #endif
            }
            ENDHLSL
        }
    }
    FallBack Off
}
