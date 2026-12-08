# Renderer feature index — "where is feature Y" (2026-12-09)

The decompile is symbol-free: it answers *what does address X do*, not *where is feature Y*. This file closes that gap for the renderer by joining two greppable sides on **names**:

- **Larp side** — `CNF-larp/shaders/replace/<hash>.<stage>.hlsl` headers name each console program and describe what it reads/writes (larp's public tree).
- **Title side** — the renderer is a string-named feature registry: `FUN_141adcc20("<name>")` (146 features) and `FUN_1415f2230("<name>")` (draw passes). Every literal hit names the function — file name = address — that references it.

**The join is token overlap between larp program names and title feature strings: `inferred`, not observed.** The 16-hex console shader hashes do NOT appear anywhere in the decompile (full-corpus grep, zero hits), so there is no direct hash bridge.

Machine-readable: [`feature-index-larp.tsv`](feature-index-larp.tsv) and [`feature-index-title.tsv`](feature-index-title.tsv). Regenerate with `python3 tools/feature_index.py [larp-checkout] [decomp-corpus]`.

## Replacement shaders -> title features (the bridge)

| larp program | stage | matched title feature(s) `inferred` | title address(es) |
|---|---|---|---|
| `CS_TraceShadowRays_Half` | compute | — | — |
| `ComputeClosestDepth` | compute | — | — |
| `CS_TraceShadowRays_Full` | compute | — | — |
| `(unnamed)` | compute | — | — |
| `(unnamed)` | compute | — | — |
| `(unnamed)` | compute | — | — |
| `CS_TraceShadowRays_Quarter` | compute | — | — |
| `ScreenProbes_TraceRays_BVH_Shared_ShaderBinning` | compute | `shader_binning_utils` | `0x140cc5160` |
| `(unnamed)` | compute | — | — |
| `RTShadowTrace32TemporalHQ_Tiled` | compute | — | — |
| `CS_GatherDensityAreaForReadBack` | compute | — | — |
| `CS_RTDistantShadowTraceTemporalUpsample4X32_Tiled` | compute | — | — |
| `CS_ShadowRenderTiledCascades_9945271c_Wrapped` | compute | `cascadeshadows_classify`, `cascadeshadows_processing`, `cascadeshadows_rendering` | `0x140cc1f50`, `0x145a8c1f0` |
| `(unnamed)` | compute | — | — |
| `CS_ProjDecalReduceClassification_Scalarized` | compute | `vfx_proj_decal_hit_detection`, `vfx_proj_decal_trail`, `vfx_proj_decal_vbuffer` | `0x14041bb90` |
| `RTShadowTrace32TemporalHQ_OneOver8RPP_TiledFarOnly` | compute | — | — |
| `RTShadowTrace32TemporalHQ_OneOver4RPP_TiledFarOnly` | compute | — | — |
| `(unnamed)` | compute | — | — |
| `ScreenProbes_TraceRays_RayBinning_BVH_Shared_ShaderBinning_WithFar` | compute | `shader_binning_utils` | `0x140cc5160` |
| `LaserLightShadowRaytracing` | compute | — | — |
| `Primary_GatherVBuffer_WithFar` | compute | — | — |
| `GatherAlphaVBuffer_WithFar` | compute | `vfxvbufferalphaclip_draw` | `0x145779a10`, `0x145bcf0f0` |
| `(unnamed)` | compute | — | — |
| `ScreenProbes_TraceRays_RayBinning_BVH_Shared_ShaderBinning` | compute | `shader_binning_utils` | `0x140cc5160` |
| `GatherAlphaVBuffer` | compute | `vfxvbufferalphaclip_draw` | `0x145779a10`, `0x145bcf0f0` |
| `(unnamed)` | compute | — | — |
| `RTShadowTrace32TemporalHQ` | compute | — | — |
| `DeferredGather_Shared_Wave32` | compute | `deferred2gbuff2pass_draw`, `deferred2gbuff_draw`, `deferred2gbufffire2pass_draw`, `deferred2gbufffire_draw`, `deferred_cube` | `0x1456fdc70`, `0x1457045d0`, `0x1457097e0`, `0x145bcf040`, `0x145d5cfa0` |
| `(unnamed)` | compute | — | — |
| `RaytraceShadows_Shared` | compute | — | — |
| `RTShadowTrace32HQ_TiledFarOnly` | compute | — | — |
| `(unnamed)` | compute | — | — |
| `IrradianceCache_ShadowTrace` | compute | — | — |
| `DeferredGather_Mixed_Wave32` | compute | `deferred2gbuff2pass_draw`, `deferred2gbuff_draw`, `deferred2gbufffire2pass_draw`, `deferred2gbufffire_draw`, `deferred_cube` | `0x1456fdc70`, `0x1457045d0`, `0x1457097e0`, `0x145bcf040`, `0x145d5cfa0` |
| `(unnamed)` | compute | — | — |
| `RTShadowTrace32TemporalHQ_OneOver4RPP_Tiled` | compute | — | — |
| `(unnamed)` | compute | — | — |
| `(unnamed)` | compute | — | — |
| `(unnamed)` | pixel | — | — |
| `RTShadowTrace32TemporalHQ_OneOver8RPP_Tiled` | compute | — | — |
| `RTShadowTrace32TemporalHQ_TiledFarOnly` | compute | — | — |
| `RTShadowTrace32HQFarOnly` | compute | — | — |
| `(unnamed)` | compute | — | — |
| `(unnamed)` | compute | — | — |
| `CS_TraceShadowRays_Eighth` | compute | — | — |
| `RTShadowTrace32TemporalHQ_OneOver4RPPFarOnly` | compute | — | — |
| `ScreenProbes_TraceRays_RayBinning_BVH_Mixed_ShaderBinning` | compute | `shader_binning_utils` | `0x140cc5160` |
| `RTShadowTrace32TemporalHQ_OneOver4RPP` | compute | — | — |
| `(unnamed)` | compute | — | — |
| `(unnamed)` | compute | — | — |
| `(unnamed)` | compute | — | — |
| `RTShadowTrace32TemporalHQ_OneOver2RPP_TiledFarOnly` | compute | — | — |
| `IrradianceCache_GatherVBuffer` | compute | — | — |
| `RTShadowTrace32TemporalHQ_OneOver2RPPFarOnly` | compute | — | — |
| `Primary_GatherVBuffer` | compute | — | — |
| `(unnamed)` | compute | — | — |
| `RTDistantLODLightShadow` | compute | — | — |
| `RTShadowTrace32TemporalHQFarOnly` | compute | — | — |
| `(unnamed)` | compute | — | — |
| `IrradianceCache_GatherVBuffer_WithFar` | compute | — | — |
| `CS_WriteRasterClassificationResults_71bbdf9d_Wrapped` | compute | — | — |
| `CS_ProjDecalReduceClassification_Vectorized` | compute | `vfx_proj_decal_hit_detection`, `vfx_proj_decal_trail`, `vfx_proj_decal_vbuffer` | `0x14041bb90` |
| `(unnamed)` | compute | — | — |
| `PPR_Raytrace` | compute | — | — |
| `(unnamed)` | compute | — | — |
| `RTShadowTrace32TemporalHQ_OneOver2RPP` | compute | — | — |
| `(unnamed)` | pixel | — | — |
| `CS_ProjDecalResolve_Vectorized` | compute | `vfx_proj_decal_hit_detection`, `vfx_proj_decal_trail`, `vfx_proj_decal_vbuffer` | `0x14041bb90` |
| `(unnamed)` | compute | — | — |
| `ScreenProbes_TraceRays_BVH_Shared_ShaderBinning_WithFar` | compute | `shader_binning_utils` | `0x140cc5160` |
| `(unnamed)` | compute | — | — |
| `(unnamed)` | compute | — | — |
| `RTShadowTrace32TemporalHQ_OneOver8RPP` | compute | — | — |
| `ScreenProbes_TraceRays_BVH_Mixed_ShaderBinning_WithFar` | compute | `shader_binning_utils` | `0x140cc5160` |
| `(unnamed)` | compute | — | — |
| `TraceShadowRays_FullAdaptive` | compute | — | — |
| `CS_ProjDecalResolve_Scalarized` | compute | `vfx_proj_decal_hit_detection`, `vfx_proj_decal_trail`, `vfx_proj_decal_vbuffer` | `0x14041bb90` |
| `(unnamed)` | compute | — | — |
| `RTShadowTrace32HQ` | compute | — | — |
| `(unnamed)` | compute | — | — |
| `ScreenProbes_TraceRays_RayBinning_BVH_Mixed_ShaderBinning_WithFar` | compute | `shader_binning_utils` | `0x140cc5160` |
| `IrradianceCache_ShadowTrace_WithFar` | compute | — | — |
| `RTShadowTrace32TemporalHQ_OneOver8RPPFarOnly` | compute | — | — |
| `ScreenProbes_TraceRays_BVH_Mixed_ShaderBinning` | compute | `shader_binning_utils` | `0x140cc5160` |
| `RTShadowTrace32HQ_Tiled` | compute | — | — |
| `RTShadowTrace32TemporalHQ_OneOver2RPP_Tiled` | compute | — | — |

## Title feature registry -> addresses (the lookup)

Every string-named render feature/draw-pass and the function(s) that reference it. `lookup` = `FUN_141adcc20`, `pass` = `FUN_1415f2230`. Addresses are file names in `work/decomp_full/` (image base `0x140000000`).

| feature | registry | #addrs | address(es) |
|---|---|---:|---|
| `AnimImgFilter` | lookup | 1 | `0x141d5c4e0` |
| `BilateralGrid` | lookup | 2 | `0x145a58870`, `0x145a58970` |
| `Bloom` | lookup | 1 | `0x141df8210` |
| `BlurFilters` | lookup | 1 | `0x141cb65a0` |
| `BlurredEdges` | lookup | 2 | `0x141505dd0`, `0x145765c70` |
| `ColorPicker` | lookup | 1 | `0x140cbc0f0` |
| `ContourMode` | lookup | 1 | `0x1415dd770` |
| `Coronas` | lookup | 1 | `0x145c41940` |
| `DistantObjects` | lookup | 1 | `0x145bc00e0` |
| `EntityCoarseVoxelization` | lookup | 1 | `0x140cbd670` |
| `EntityMask` | lookup | 2 | `0x140cc0550`, `0x141fb3f90` |
| `FSRCreateMasks` | lookup | 1 | `0x1428ef1d0` |
| `FoamTrails` | lookup | 1 | `0x1415e4ee0` |
| `FocusModeTrail` | lookup | 1 | `0x1415e0000` |
| `FreezeFrame` | lookup | 1 | `0x141d17140` |
| `GpuParticleCollision` | lookup | 1 | `0x141af3ba0` |
| `GpuParticleEmit` | lookup | 1 | `0x141af3ba0` |
| `GpuParticleSort` | lookup | 1 | `0x141af3ba0` |
| `GpuParticleUpdate` | lookup | 1 | `0x141af3ba0` |
| `HeatHaze` | lookup | 1 | `0x141505f10` |
| `InstanceCulling` | lookup | 1 | `0x145700770` |
| `LocalExposure` | lookup | 1 | `0x145a588f0` |
| `Mosaic` | lookup | 2 | `0x141505be0`, `0x145765c80` |
| `OceanWaveSim` | lookup | 1 | `0x141fe2d90` |
| `PlaneTrails` | lookup | 1 | `0x1415e6da0` |
| `ScreenTrail` | lookup | 2 | `0x141505cd0`, `0x145765c90` |
| `TelescopicSight` | lookup | 1 | `0x1415065a0` |
| `TemporalAA` | lookup | 1 | `0x142902a30` |
| `TrailIntersect` | lookup | 2 | `0x141e09be0`, `0x1429085c0` |
| `TurbulentDisplace` | lookup | 1 | `0x141e0e830` |
| `VRSImage` | lookup | 1 | `0x145787800` |
| `WindNew` | lookup | 1 | `0x14236dd60` |
| `alphaOit_draw` | pass | 2 | `0x1456fdc70`, `0x1457097e0` |
| `alphaOit_fire_draw` | pass | 3 | `0x1456fdc70`, `0x1457097e0`, `0x145bcf040` |
| `alphaPrepassSpatter_draw` | pass | 3 | `0x1415e2a60`, `0x1456fdc70`, `0x1457097e0` |
| `alphaPrepassSpatter_vehicleglass_backface_draw` | pass | 3 | `0x140cc69e0`, `0x1456fdc70`, `0x1457097e0` |
| `alphaPrepassSpatterdecal_draw` | pass | 1 | `0x1415e2a60` |
| `alphaPrepassSpatterfire_draw` | pass | 2 | `0x1456fdc70`, `0x1457097e0` |
| `alphaPrepassSpatterfire_vehicleglass_backface_draw` | pass | 2 | `0x1456fdc70`, `0x1457097e0` |
| `alphaPrepass_draw` | pass | 3 | `0x1415e2a60`, `0x1456fdc70`, `0x1457097e0` |
| `alphaPrepass_vehicleglass_backface_draw` | pass | 3 | `0x140cc69e0`, `0x1456fdc70`, `0x1457097e0` |
| `alphaPrepassdecal_draw` | pass | 1 | `0x1415e2a60` |
| `alphaPrepassfire_draw` | pass | 3 | `0x1456fdc70`, `0x1457097e0`, `0x145bcf0f0` |
| `alphaPrepassfire_vehicleglass_backface_draw` | pass | 2 | `0x1456fdc70`, `0x1457097e0` |
| `alphaResolve` | lookup | 1 | `0x140cc69e0` |
| `alphaTransmissionSpatter_draw` | pass | 3 | `0x1415e2a60`, `0x1456fdc70`, `0x1457097e0` |
| `alphaTransmissionSpatter_vehicleglass_backface_draw` | pass | 3 | `0x140cc69e0`, `0x1456fdc70`, `0x1457097e0` |
| `alphaTransmissionSpatterdecal_draw` | pass | 1 | `0x1415e2a60` |
| `alphaTransmissionSpatterfire_draw` | pass | 2 | `0x1456fdc70`, `0x1457097e0` |
| `alphaTransmissionSpatterfire_vehicleglass_backface_draw` | pass | 2 | `0x1456fdc70`, `0x1457097e0` |
| `alphaTransmission_draw` | pass | 3 | `0x1415e2a60`, `0x1456fdc70`, `0x1457097e0` |
| `alphaTransmission_vehicleglass_backface_draw` | pass | 3 | `0x140cc69e0`, `0x1456fdc70`, `0x1457097e0` |
| `alphaTransmissiondecal_draw` | pass | 1 | `0x1415e2a60` |
| `alphaTransmissionfire_draw` | pass | 3 | `0x1456fdc70`, `0x1457097e0`, `0x145bcf0f0` |
| `alphaTransmissionfire_vehicleglass_backface_draw` | pass | 2 | `0x1456fdc70`, `0x1457097e0` |
| `ambient_map` | lookup | 1 | `0x1415dfb80` |
| `avgLuminanceCompute` | lookup | 1 | `0x141dc9460` |
| `billboard_nobump` | lookup | 1 | `0x140cc89c0` |
| `bink_script_utils` | lookup | 1 | `0x14577fad0` |
| `bvh_skinning` | lookup | 1 | `0x140cc5160` |
| `bvh_skinning_smh` | lookup | 1 | `0x140cc5160` |
| `cable` | lookup | 3 | `0x141ee1200`, `0x14570a160`, `0x145a9b5b0` |
| `cascadeshadows_classify` | lookup | 1 | `0x145a8c1f0` |
| `cascadeshadows_processing` | lookup | 1 | `0x140cc1f50` |
| `cascadeshadows_rendering` | lookup | 1 | `0x140cc1f50` |
| `compute_graph_ops` | lookup | 1 | `0x14570c130` |
| `deadEyeTargets` | lookup | 1 | `0x141d85a70` |
| `decal_draw` | pass | 1 | `0x1415e2a60` |
| `decoration` | lookup | 1 | `0x145bb7b40` |
| `decoration_blend` | lookup | 1 | `0x141dbd870` |
| `deepsurface_grassflatten_uav_draw` | pass | 1 | `0x140ccb860` |
| `deepsurface_pxm_uav_draw` | pass | 1 | `0x140ccb860` |
| `deepsurface_uav_draw` | pass | 1 | `0x140ccb860` |
| `deferred2gbuff2pass_draw` | pass | 3 | `0x1456fdc70`, `0x1457097e0`, `0x145d5cfa0` |
| `deferred2gbuff_draw` | pass | 3 | `0x1456fdc70`, `0x1457097e0`, `0x145d5cfa0` |
| `deferred2gbufffire2pass_draw` | pass | 3 | `0x1456fdc70`, `0x1457097e0`, `0x145bcf040` |
| `deferred2gbufffire_draw` | pass | 3 | `0x1456fdc70`, `0x1457097e0`, `0x145bcf040` |
| `deferred_cube` | lookup | 1 | `0x1457045d0` |
| `deferred_draw` | pass | 1 | `0x145a2bfd0` |
| `deferred_lighting` | lookup | 2 | `0x14036b6e0`, `0x140cbd110` |
| `deferred_mirror` | lookup | 1 | `0x145b68c50` |
| `deferred_studio_shot` | lookup | 1 | `0x1456ff000` |
| `deferred_tiled` | lookup | 1 | `0x140cc32e0` |
| `deferred_to_gbuffer_fill` | lookup | 1 | `0x145d5cfa0` |
| `deferred_volume` | lookup | 1 | `0x140cbd110` |
| `deferredalphaclipfire_draw` | pass | 1 | `0x145bcf040` |
| `deferredcustom_draw` | pass | 1 | `0x145a2bfd0` |
| `deferredpacked_draw` | pass | 1 | `0x145a2bfd0` |
| `deferreduvspace_draw` | pass | 1 | `0x141dbd870` |
| `depth_draw` | pass | 3 | `0x141b1b710`, `0x14247af60`, `0x145cdf040` |
| `depth_pyramid` | lookup | 1 | `0x1456ffe70` |
| `depthonly_draw` | pass | 1 | `0x145c0c5f0` |
| `draw` | pass | 5 | `0x1415e2a60`, `0x14247af60`, `0x1456fdc70`, `0x1457097e0`, `0x145b665e0` |
| `fireVolumes` | lookup | 1 | `0x145bc8970` |
| `fire_backface_draw` | pass | 1 | `0x145bcf0f0` |
| `fire_draw` | pass | 4 | `0x1456fdc70`, `0x1457097e0`, `0x145bcf040`, `0x145bcf0f0` |
| `fire_vehicleglass_backface_draw` | pass | 2 | `0x1456fdc70`, `0x1457097e0` |
| `firevbuffer` | lookup | 1 | `0x1415e2480` |
| `firevbuffer_emissive` | lookup | 1 | `0x1415e2480` |
| `hair_resolve` | lookup | 2 | `0x1457021d0`, `0x145708100` |
| `height_buffer_offset` | lookup | 1 | `0x140cbd110` |
| `im` | lookup | 15 | `0x140cc01c0`, `0x140cc0550`, `0x140cc6200`, `0x1415e1470`, `0x141760d20`, `0x1433a5fa0`, … (+9) |
| `indirect_diffuse_lighting` | lookup | 1 | `0x140cc4b00` |
| `indirect_light_probes` | lookup | 1 | `0x145708f50` |
| `instance_rotation_fixup` | lookup | 1 | `0x140cc5160` |
| `ld_draw` | pass | 3 | `0x1456fdc70`, `0x1457097e0`, `0x14570a160` |
| `ldfire_draw` | pass | 3 | `0x1456fdc70`, `0x1457097e0`, `0x145bcf040` |
| `lens_flares` | lookup | 2 | `0x141c542f0`, `0x1428f5dd0` |
| `lod_lights` | lookup | 1 | `0x141dc58a0` |
| `meshlet_culling` | lookup | 1 | `0x145b03cb0` |
| `minimap` | lookup | 1 | `0x141b1b710` |
| `minimap_hd_buildings` | lookup | 1 | `0x145b3e600` |
| `minimap_interior` | lookup | 1 | `0x141b1b710` |
| `octaslod_draw` | pass | 2 | `0x1456fdc70`, `0x1457097e0` |
| `octaslodfire_draw` | pass | 3 | `0x1456fdc70`, `0x1457097e0`, `0x145bcf040` |
| `octaslodrez_draw` | pass | 2 | `0x1456fdc70`, `0x1457097e0` |
| `octaslodrezfire_draw` | pass | 3 | `0x1456fdc70`, `0x1457097e0`, `0x145bcf040` |
| `octaslodwind_draw` | pass | 2 | `0x1456fdc70`, `0x1457097e0` |
| `octaslodwindfire_draw` | pass | 3 | `0x1456fdc70`, `0x1457097e0`, `0x145bcf040` |
| `octaslodwindrez_draw` | pass | 2 | `0x1456fdc70`, `0x1457097e0` |
| `octaslodwindrezfire_draw` | pass | 3 | `0x1456fdc70`, `0x1457097e0`, `0x145bcf040` |
| `ped_skin_processing` | lookup | 1 | `0x1427cc700` |
| `ped_skinning_cs` | lookup | 1 | `0x1427c0400` |
| `ped_standard_head_cs` | lookup | 2 | `0x1456fdc90`, `0x145703c70` |
| `postfx` | lookup | 1 | `0x1415060c0` |
| `postfx_aces` | lookup | 2 | `0x145b06a90`, `0x145b06aa0` |
| `postfx_footage` | lookup | 1 | `0x1412b8cf0` |
| `postfx_lut` | lookup | 1 | `0x141f8dce0` |
| `postfx_splines` | lookup | 1 | `0x145aeaf00` |
| `prefilter_env_map` | lookup | 1 | `0x1457042b0` |
| `ptx_prerender` | lookup | 2 | `0x1457855d0`, `0x145789e60` |
| `puddleDetectCS` | lookup | 1 | `0x1457010f0` |
| `qr_code` | lookup | 1 | `0x141c99740` |
| `radar` | lookup | 3 | `0x1415ddb40`, `0x1415e1470`, `0x1415e1aa0` |
| `rope_standard` | lookup | 3 | `0x141ee1200`, `0x14570a160`, `0x145766d30` |
| `rtdirectionalshadows` | lookup | 1 | `0x145c068c0` |
| `scattering_transmittance_system` | lookup | 1 | `0x14200ae70` |
| `shader_binning_utils` | lookup | 1 | `0x140cc5160` |
| `shadowmask` | lookup | 1 | `0x140cbd110` |
| `shadtexture_ld_draw` | pass | 2 | `0x1456fdc70`, `0x1457097e0` |
| `shadtexture_ldfire_draw` | pass | 3 | `0x1456fdc70`, `0x1457097e0`, `0x145bcf040` |
| `shadtexture_wdcascade_draw` | pass | 2 | `0x1456fdc70`, `0x1457097e0` |
| `shadtexture_wdcascadefire_draw` | pass | 3 | `0x1456fdc70`, `0x1457097e0`, `0x145bcf040` |
| `silhouettelayer` | lookup | 1 | `0x1425e53b0` |
| `sky_dome` | lookup | 1 | `0x1415e95c0` |
| `sky_scattering` | lookup | 1 | `0x145d53b30` |
| `sky_system` | lookup | 1 | `0x1415e95c0` |
| `smh_accessory` | lookup | 1 | `0x1456ff290` |
| `smh_modify` | lookup | 1 | `0x14570b840` |
| `sr_denoising` | lookup | 1 | `0x140ccc430` |
| `sr_tracing` | lookup | 1 | `0x140ccc430` |
| `standard_emissive_lightmap` | lookup | 1 | `0x145b665e0` |
| `standard_emissive_lightmap_v2` | lookup | 1 | `0x145b665e0` |
| `standard_rdp_base` | lookup | 1 | `0x141eb9fd0` |
| `standard_vehicle_2lyr_compute` | lookup | 2 | `0x140cc3e90`, `0x1456fdc50` |
| `standard_vehicle_glass_crack` | lookup | 1 | `0x1432b5e50` |
| `subsurfacescatter` | lookup | 1 | `0x145704e30` |
| `taa_utilities` | lookup | 1 | `0x140febd50` |
| `terrain_geometry` | lookup | 1 | `0x145d43460` |
| `terrain_indirection_texture` | lookup | 1 | `0x145d43620` |
| `terrain_virtual_texture` | lookup | 1 | `0x1432860d0` |
| `tess_draw` | pass | 1 | `0x14247af60` |
| `tiled_lighting` | lookup | 1 | `0x140cbd110` |
| `tiled_lighting_global_glints` | lookup | 1 | `0x140cbd110` |
| `tiled_lighting_standard` | lookup | 1 | `0x140cbd110` |
| `tiled_lighting_underwater` | lookup | 1 | `0x140cbd110` |
| `tiled_lighting_wetness` | lookup | 1 | `0x140cbd110` |
| `uiMap` | lookup | 3 | `0x141b1b710`, `0x14226c250`, `0x145b6a9a0` |
| `uimap` | lookup | 1 | `0x145846f20` |
| `unlit_draw` | pass | 4 | `0x14247af60`, `0x14570a160`, `0x145766d30`, `0x145c6ce50` |
| `vehicle_deform` | lookup | 2 | `0x140cbf1f0`, `0x1456fdc40` |
| `vehicleglass_backface_draw` | pass | 3 | `0x140cc69e0`, `0x1456fdc70`, `0x1457097e0` |
| `vfx_decal_standard_new` | lookup | 1 | `0x1415e82b0` |
| `vfx_lightningStrike` | lookup | 1 | `0x1457838d0` |
| `vfx_proj_decal_hit_detection` | lookup | 1 | `0x14041bb90` |
| `vfx_proj_decal_trail` | lookup | 1 | `0x14041bb90` |
| `vfx_proj_decal_vbuffer` | lookup | 1 | `0x14041bb90` |
| `vfx_trail` | lookup | 1 | `0x14577b6d0` |
| `vfx_triangleClip` | lookup | 1 | `0x1415e91e0` |
| `vfx_vegetation` | lookup | 1 | `0x1415dd5d0` |
| `vfx_volumeNodensity` | lookup | 1 | `0x145d53aa0` |
| `vfxvbuffer_draw` | pass | 2 | `0x145779a10`, `0x145bcf0f0` |
| `vfxvbufferalphaclip_draw` | pass | 2 | `0x145779a10`, `0x145bcf0f0` |
| `visibility_buffer` | lookup | 1 | `0x141dfeba0` |
| `volume_atlas_utils` | lookup | 1 | `0x14045ef10` |
| `water` | lookup | 1 | `0x1426205c0` |
| `waterTex` | lookup | 1 | `0x1426205c0` |
| `water_bucket` | lookup | 2 | `0x141d206f0`, `0x141d20ea0` |
| `water_clip_fx` | lookup | 1 | `0x142913dd0` |
| `water_combined_reflections` | lookup | 2 | `0x145bf97a0`, `0x145bf97b0` |
| `water_compressed_simulation_rendertarget` | lookup | 1 | `0x141e490f0` |
| `water_draw` | pass | 2 | `0x141b1b710`, `0x145cdf040` |
| `water_hierarchical_transmittance_occluders` | lookup | 1 | `0x145a29fd0` |
| `water_interaction_foam` | lookup | 1 | `0x141df6f90` |
| `water_micro_geom` | lookup | 2 | `0x141b78930`, `0x141d206f0` |
| `water_micro_geom_distance_texture` | lookup | 1 | `0x145cd74f0` |
| `water_micro_geom_renderer` | lookup | 2 | `0x145c408a0`, `0x145cd69b0` |
| `water_pool` | lookup | 2 | `0x141d206f0`, `0x141d20ea0` |
| `water_river_flow_tile_cache` | lookup | 1 | `0x145c396d0` |
| `water_shading` | lookup | 1 | `0x145874dd0` |
| `water_shading_surface_detail` | lookup | 1 | `0x141b78930` |
| `water_tessellation_surface_primitives` | lookup | 1 | `0x141fb6180` |
| `water_underwater_mask` | lookup | 1 | `0x1429141e0` |
| `water_underwater_mask_mesh_helper` | lookup | 1 | `0x145cd6f20` |
| `water_vehicle_related` | lookup | 1 | `0x141d4f270` |
| `wdcascade_draw` | pass | 2 | `0x1456fdc70`, `0x1457097e0` |
| `wdcascadefire_draw` | pass | 3 | `0x1456fdc70`, `0x1457097e0`, `0x145bcf040` |
| `weathering` | lookup | 2 | `0x140cc7900`, `0x145d5d3d0` |
| `weatherparticle` | lookup | 1 | `0x1415ee090` |

## Caveats

- Matches are `inferred` (token overlap); verify against the HLSL prose before patching.
- A feature with zero addresses here is referenced only through pointer tables (no inline literal) — those need a data-section trace, not a string grep.
- The 146/97 counts match [rendering.md](subsystems/focus-analysis/rendering.md); this file adds the *addresses* that doc only implied.
