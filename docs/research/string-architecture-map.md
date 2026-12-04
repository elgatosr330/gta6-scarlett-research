# GTA VI (Scarlett) — String Architecture Map

**Date:** 2026-12-04  
**Method:** .rdata string extraction (8,196 strings, 8.6 MB section) + pattern classification

## Rendering Pipeline: Meshlet-Based

The game uses a **meshlet-based geometry pipeline** with four meshlet variants:

| String | Meaning |
|--------|---------|
| `skinnedrigidmeshlets` | Skinned (animated) rigid meshlets |
| `skinnedtessellatedrigidmeshlets` | Skinned + tessellated rigid meshlets |
| `preskinnedmeshlets` | Pre-skinned (baked animation) meshlets |
| `preskinnedtessellatedmeshlets` | Pre-skinned + tessellated meshlets |

**Batching & Culling:**
- `Entity batch culled meshlets` — GPU-side culling of meshlet batches per entity
- `Entity batch meshlet alloced` — Allocation tracking for entity meshlet batches
- `meshlet_culling` — Culling pass identifier
- `disableBatching` / `isBatchingDisabled` — Batching toggle

**Implication for PC port:** The meshlet pipeline is GPU-heavy (compute culling + batched draw). On a discrete GPU this should actually work BETTER than on Xbox's unified memory since the culling compute and geometry data can live in VRAM without page faults.

## Spatial Streaming System

| String | Meaning |
|--------|---------|
| `RTM[%d]-Spatial Streamer` | Runtime Mesh spatial streamer (indexed) |
| `RawStreamer` | Raw data streaming (textures, audio, etc.) |
| `LoaderContext` | Asset loading context |
| `platform:/levels/%s/navmeshes/navmeshes_swaps.zmt` | NavMesh swap files per level |
| `navmeshes_manifest%i` | NavMesh manifest files (indexed) |

The world is divided into spatial cells streamed on-demand. The "RTM" prefix suggests a Runtime Mesh system that handles geometry streaming independently of the navmesh.

**Implication for PC port:** Streaming rate is critical. On Xbox, unified memory means streamed data is immediately available to both CPU and GPU. On PC, there's a PCIe transfer step. Leonida's `LEONIDA_UPLOAD_AHEAD=1` helps, but the streaming budget may need tuning.

## Ray Tracing / BVH System

| String (mangled C++) | Demangled |
|----------------------|-----------|
| `?BuildRaytracingAccelerationStructureBatched2X@XboxBvhBuilder@@...` | `XboxBvhBuilder::BuildRaytracingAccelerationStructureBatched2X(ID3D12GraphicsCommandList6*, ...)` |
| `?RehydrateRaytracingAccelerationStructureBatched2X@XboxBvhBuilder@@...` | `XboxBvhBuilder::RehydrateRaytracingAccelerationStructureBatched2X(ID3D12GraphicsCommandList8*, ...)` |

Uses Xbox's dedicated BVH builder DLL for batched SAS (Scene Acceleration Structure) construction. The "Rehydrate" function suggests BVH data can be serialized and restored (for level loading).

**Implication for PC port:** Leonida implements `XboxBvhBuilder` emulation. The BVH build is a one-time cost per level; the per-frame cost is ray tracing dispatch (if RT is enabled) or the BVH is used for software occlusion culling.

## Quality Settings System

Tiered settings (Low/Medium/High) control:
- `voiceBudget` — Audio voice channel budget
- `ambisonicBudget` — Ambisonic audio channels
- `environmentGroups` — Number of environment audio groups
- `environmentMetrics` — Environment measurement complexity

Engine settings (runtime tunable):
- `MaxNumIrLoadRequests` — Max impulse response loads
- `MaxIRsPerTypeToSubmit` — Max IRs per type
- `NumSoundsPerBucket` / `NumBuckets` — Audio bucketing
- `MaxRelativeVelocityForDoppler` — Doppler effect velocity cap
- `PositionBasedModulationGridScale{Small,Medium,Large}` — Spatial audio grid
- `SpeedOfSound` — Audio propagation speed
- `MaxTailIRsToAssign` — Reverb tail limit

## Vehicle-Specific Systems

Construction vehicles have dedicated batched LOD systems:
- `bulldozer_batchlod`, `digger_batchlod`, `dump_batchlod`, `crane_batchlod`

Plus: `Horse Collision Response` (yes, horses), `GpuParticleCollision`, `ptxu_Collision`, `raincollision`

## XMem API Surface (confirmed in .rdata)

```
XMemAlloc, XMemAllocDefault, XMemAllocatePhysicalPages,
XMemFree, XMemFreeDefault, XMemFreePhysicalPages,
XMemGetWorkingSetStatistics, XMemIsToolsMemAvailable,
XMemMapPhysicalPages, XMemMapPhysicalPagesScatter,
XMemTransferMemory, XMemVirtualAlloc
```

Plus: `__XMemAllocationHooks__` (hook system for allocation tracking)

## UI / Persistent Assets

- `persistent_assets/fps_counter` — FPS display overlay
- `persistent_assets/busy_spinner` — Loading spinner
- `Movie resource: "{0}" {1} found, requires faux` — Video cutscene system with fallback

## Network / Multiplayer

- `MultiplayerManager`, `MultiplayerActivity`
- Xbox Live integration strings (privacy, sessions, voice)
- `wss://rta.xboxlive.com/connect` — Real-time activity websocket

## Key Takeaways for PC Port Optimization

1. **Meshlet culling is compute-heavy** — ensure the GPU has headroom for culling compute alongside rendering
2. **Spatial streaming needs PCIe bandwidth** — texture upload ahead + large VRAM budget (already configured)
3. **BVH build is one-time** — not a per-frame concern after level load
4. **Quality settings are runtime-tunable** — could potentially lower environmentMetrics/voiceBudget to free CPU for game logic
5. **The "faux" movie fallback** suggests cutscenes can degrade gracefully — relevant to the black cutscene issue we saw earlier
