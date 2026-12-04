# GTA VI (Scarlett) — Rendering Pipeline Architecture (string + symbol analysis)

**Method.** `strings` extraction from `game_scarlett_master.exe` (120 MB), filtered for rendering,
HAL, compute, and game-loop patterns. C++ mangled names demangled where obvious. No decompiled
source used — this is a static string/symbol survey.

**DMCA note.** API names, pass names, and structural observations only. No code, no assets.

---

## 1. Hardware Abstraction Layer (HAL)

The game uses a mid-level **HAL** between game logic and the D3D12 backend. All render operations
go through `HAL::*` functions:

### Frame structure
| Function | Role |
|----------|------|
| `HAL::BeginFrame` | Frame start — begins a new frame's work |
| `HAL::BeginScene` | Scene start — begins scene rendering within a frame |
| `HAL::beginDisplay` | Display/present — end of frame, submit to display |

### Render target / state management
| Function | Role |
|----------|------|
| `HAL::PushRenderTarget` | Set current render target (RTV/DSV) |
| `HAL::PushBlendMode` | Set blend state |
| `HAL::PushFilters` | Push post-process filter chain |
| `HAL::ClearSolidRectangle` | Scissored clear |

### Drawable operations (render passes)
| Function | Role |
|----------|------|
| `HAL::DrawProcessedComplexMeshes` | Draw batched complex mesh geometry |
| `HAL::DrawProcessedPrimitive` | Draw individual primitive |
| `HAL::DrawableCompare` | Depth/stencil compare operation |
| `HAL::DrawableCopyback` | GPU→CPU readback |
| `HAL::DrawableCopyPixels` | Pixel copy between render targets |
| `HAL::DrawableCxform` | Color transform (tone map, LUT, grade) |
| `HAL::DrawableMerge` | Merge two drawables (composite) |
| `HAL::DrawablePaletteMap` | Palette remap operation |

### Mask operations
| Function | Role |
|----------|------|
| `HAL::PushMask_BeginSubmit` | Begin mask submission (stencil/alpha mask) |
| `HAL::drawGradientMaskCopyRectangles` | Gradient mask fill |
| `HAL::drawMaskClearRectangles` | Mask region clear |

> **Significance for optimization:** The HAL is the interception point. Leonida sees D3D12 calls;
> the HAL is what *generates* those calls. Understanding the HAL→D3D12 mapping tells us which
> command-list operations are essential vs. optimizable.

---

## 2. Render passes (by name)

Extracted from string constants — these are the named passes in the frame graph:

### Transparency / Alpha
| Pass name | Purpose |
|-----------|---------|
| `alphaPrepass` | First alpha pass (opacity threshold) |
| `alphaPrepass_backface` | Back-face culling variant |
| `alphaPrepass_vehicleglass_backface` | Vehicle glass specific |
| `alphaPrepass_vehicleLodGlass` | LOD-based vehicle glass |
| `alphaPrepassdecal` / `alphaPrepassSpatter` | Decal/spatter alpha |
| `alphaOit_draw` / `alphaOit_fire_draw` | **Order Independent Transparency** (OIT) |
| `alphaTransmission_draw` | Refraction/transmission |
| `alphaTransmissionfire_draw` | Fire transmission |
| `alphaTransmissionSpatter_draw` | Spatter with transmission |
| `alphaResolve` | OIT resolution pass |

### Shadows
| Pass name | Purpose |
|-----------|---------|
| `cascadeshadows_classify` | CSM: classify lights into cascades |
| `cascadeshadows_processing` | CSM: process shadow maps |
| `cascadeshadows_rendering` | CSM: render shadow-cast geometry |
| `Compute Shadow Reveal: %s Tiles` | Tile-based shadow reveal computation |

### Deferred / GBuffer
| Pass name | Purpose |
|-----------|---------|
| `deferred2gbuff2pass_draw` | **Deferred rendering, 2G buffer, 2-pass** |
| `deferred2gbufffire2pass_draw` | Deferred fire variant |

### Post-process / Composite
| Pass name | Purpose |
|-----------|---------|
| `COMPOSITE` | Final composite pass |
| `avgLuminanceCompute` | Average luminance (auto-exposure) |
| `crFrameFilters` | Frame filter chain |
| `hair_resolve` | Hair rendering resolution |

### Special geometry
| Pass name | Purpose |
|-----------|---------|
| `deepsurface_grassflatten_uav_draw` | Grass/deep-surface UAV render |
| `bvh_skinning` / `bvh_skinning_smh` | BVH-based skeletal skinning |
| `ped_standard_blendshape` | Character blendshape rendering |
| `ped_standard_muv_alpha_blendshape` | MUV (multi-UV) alpha variant |

---

## 3. Ray Tracing / BVH system

| Symbol | Purpose |
|--------|---------|
| `XboxBvhBuilder` (class) | RT acceleration structure builder |
| `BuildRaytracingAccelerationStructureBatched2X` | Batched AS build (2× throughput mode) |
| `CopyRaytracingAccelerationStructure` | AS copy between devices/contexts |
| `GetRaytracingAccelerationStructurePrebuildInfo` | Pre-build sizing (takes `D3D12XBOX_XDXR_STREAM_DESC` — **streaming BVH**!) |
| `BvhDrawableStore` | Drawable data for BVH |
| `BvhDwdStore` | DWD (Draw-While-Dynamic?) store |
| `BvhFragmentStore` | Fragment data store |

> The `XDXR_STREAM_DESC` parameter in the prebuild call confirms the BVH supports **dynamic
> streaming** — geometry is added/removed at runtime without full rebuild. This is relevant to
> world streaming performance.

---

## 4. Compute system

| Symbol | Purpose |
|--------|---------|
| `compute_graph_ops` | Compute graph operation list |
| `ComputeGraphConstantsStore` | Per-graph constant buffers |
| `ComputeGraphStore` | Graph storage |
| `ComputeSchemeStore` | Compute scheme (dispatch config) storage |
| `CpuReadBackShaderResourceBuffer` | GPU→CPU SRB readback |

> The game uses a **structured compute graph** — not ad-hoc dispatches. This means compute work is
> planned ahead (likely 1-2 frames) and submitted as a batch. Relevant for understanding CPU
> overhead in the compute path.

---

## 5. Engine / driver settings (string constants)

| Setting | Purpose |
|---------|---------|
| `driverSettings_NumFrameBuffers_Gen9` | Frame buffer count (Gen9 = DX12-class GPU) |
| `engineSettings_MaxNumIrLoadRequests` | Max concurrent IR load requests |
| `engineSettings_MaxIRsPerTypeToSubmit` | Max IRs per type to submit per frame |
| `engineSettings_NumBuckets` / `NumSoundsPerBucket` | Audio spatialization buckets |
| `AvgFps` | Average FPS tracking |

> "IR" in the audio context = **Impulse Response** (reverb). The `MaxNumIrLoadRequests` and
> `MaxIRsPerTypeToSubmit` are audio streaming limits, not rendering.

---

## 6. Game logic / scripting

| Symbol | Purpose |
|--------|---------|
| `addFrameScript` | Register a per-frame script callback |
| `ACTIONSCRIPT2` / `ACTIONSCRIPT3` | Action scripting system (v2/v3) |
| `AnimScriptDataStore` | Animation script data |
| `AMBIENT_SCRIPT_SLOT_%d` | Ambient audio/script slots |
| `bink_script_utils` | Bink video playback scripting |
| `ExplosionUpdateST_%d` | Explosion state update |
| `AchievementUpdate` | Achievement system tick |

---

## 7. Level / world data paths

| Path | Purpose |
|------|---------|
| `common:/data/levels/americas/fallback_heightmap.dat` | Heightmap (Vice City / Americas) |
| `common:/data/levels/%s/dlclist.xml` | DLC level manifest |
| `common:/data/garages` | Garage data |

> The RPF files confirm the world structure: `levels.rpf` (76 GB!), `navmeshes.rpf` (6.7 GB),
> `packs.rpf` (4.8 GB), `anim.rpf` (4.4 GB). The level data is enormous — streaming performance
> is critical.

---

## 8. Implications for discrete-memory optimization

1. **HAL is the abstraction boundary.** Leonida intercepts D3D12 calls *below* the HAL. The HAL
   decides what to draw; leonida decides how to get it to the GPU. The subtag/protect policy
   (see `01-xmem-architecture.md` §5) operates at the memory layer *below* both.

2. **Deferred rendering + OIT + CSM** = multiple full-screen passes with large GBuffer targets.
   These are the biggest VRAM consumers. The `vram-once` policy for GPU-read-only regions
   (protect=0x1004/0x1404) directly helps here: GBuffer targets are written once per pass, read
   by the composite — they don't need per-frame shadow-compare.

3. **Streaming BVH** means geometry data is continuously updated. The `shared` policy regions
   (protect=0x2004/0x2404) likely include the streaming geometry buffers. These genuinely need
   tracking — but the *rate* of change may be much lower than a full shadow-compare assumes.

4. **Compute graph** is planned ahead. If leonida can batch its copy operations to align with
   the compute graph's submission boundaries (rather than per-draw-call), it reduces API overhead.

5. **RT-off lever** (`LEONIDA_SKIP_PIPELINES`) skips 1034 shaders. The BVH builder is constructed
   at init (`devinit`), so RT-off prevents the AS from ever being built — saving both VRAM and
   CPU. This is already active and confirmed working.
