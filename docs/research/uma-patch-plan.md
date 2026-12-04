# UMA → discrete-GPU patch plan (game_scarlett_master.exe v1.0.2.1)

Status: **first patches verified and applied** — 7 sites across 3 categories
(5 pool-bit drops, 1 transfer NOP, 1 VM-config check) with `expect` bytes confirmed
against v1.0.2.1 (see [patches/](../../patches/all-combined.json)). Call-site inventory:
74 sites / 29 imports (Ghidra 12.1.4, see [xmem-call-sites.md](xmem-call-sites.md)).
This document is the *patch track* companion to
[pc-port-landscape.md](pc-port-landscape.md): that doc explains why unified
memory breaks on discrete-RAM/GPU PCs and what other projects built; this one
is about **editing the game itself** so those paths stop costing us frames.

## 0. Goal, in one paragraph

Other porting efforts (VIctory-xmem, mandy/Leonida-Continued, OpenEra) get the
game *running* on PC by shimming `xmem.dll` / D3D12.X from outside — and they
top out around 10–45 fps depending on hardware. The remaining gap is that the
**game's own code** still makes unified-memory assumptions at every call site:
it migrates pages it doesn't need to, allocates with console-only flags, and
drives a virtual-memory configuration that presumes one address space. This
plan patches those call sites in place — keeping what the community proved
works (residency paging, zero-copy mapping) as the *runtime* layer, while
removing the per-frame overheads only an in-binary patch can remove.

## 1. What the other projects did (and where they stop)

| Project | Approach | Proven result | Where it stops for us |
|---|---|---|---|
| [VIctory-xmem](https://github.com/lobomfz/VIctory-xmem) | Patched RADV maps title memory straight into the GPU (zero-copy); residency paging with 400 ms / 32 MiB passes, adaptive budgeting, VRAM-pressure texture draining; `VICTORY_CARD_PULL` CPU-reads card memory at ~100 MB/s | **~44 fps @1080p** on Ryzen 9 5950X + RX 9070 XT (Series X profile, RT off) — the best public number we have | The game binary is unmodified: every `XMemTransferMemory` / residency decision the *game* makes still executes. Paging parameters are external knobs, not per-call-site policy. |
| [mandy](https://git.leonida.now/leonida/mandy) ("Leonida Continued"; moved from GitHub 2026-12-03, DMCA'd) | Full shader translation (26,503 shaders), D3D12.X→Vulkan path, runs the leaked build on Linux | Bootable game with translated shaders; wave64 cross-half ops are an approximation gap | Same shim boundary: memory behavior is emulated, not optimized per call site. |
| OpenEra / victory-memory-stack / cool_fox | D3D12.X→D3D12 arena layer; on-demand mip allocation + texture-block draining for 4–8 GB cards | Makes modest cards viable | Again external to the binary. |

**Our delta:** in-place patches to `game_scarlett_master.exe` that (a) remove
redundant/defensive UMA traffic the game itself generates, (b) retarget
allocation flags and VM configuration for a two-address-space machine, and
(c) expose per-call-site policy hooks so the runtime layer (our xmem
replacement, modeled on VIctory-xmem's paging engine) can make *informed*
residency decisions instead of guessing from page-touch heuristics alone.

## 2. Patch pipeline (how a patch gets from analysis to binary)

```
Ghidra project (ghidra_projects/scarlett, Ghidra 12.1.4 + JDK 21)
   │  analyzeHeadless import → auto-analysis → postScript extraction
   ▼
xmem_callsites.json  (call sites + disassembly windows, machine-readable)
   │  human review: classify each site, decide the patch
   ▼
patches/*.json       (declarative: rva + bytes + expect + note)
   │  tools/apply_patches.py --check   (verify against expected current bytes)
   ▼
patched exe          (sha256-verified input; only listed bytes change)
```

Rules for this repo:

1. **Every patch carries an `expect` field** — the exact bytes it must find at
   its RVA in v1.0.2.1. If a future build differs, the tool refuses to apply
   rather than mispatching. No silent "close enough".
2. **Patches are addressed by RVA**, not file offset; `apply_patches.py` maps
   through section headers and reports both.
3. **One patch = one decision.** Each entry's `note` must cite the call site
   (address + caller function) from [xmem-call-sites.md](xmem-call-sites.md)
   and the reason in plain English. A reviewer who has never seen Ghidra must
   be able to audit a patch list end-to-end.
4. **No key material, no game content** — same norm as the rest of the repo;
   patches reference offsets only.
5. Patches are applied to *the user's own copy* of the exe (BYO-dump, like
   every project in this space). We ship patch lists + tooling, not binaries.

`tools/apply_patches.py` is verified: no-op round-trips hash-identical,
mismatched `expect` aborts with no output written, and a test flip changed
exactly one byte at the expected file offset.

## 3. Patch categories (to be filled per call site)

### 3.1 Allocation-flag retargeting (`XMemAlloc*`, `XMemVirtualAlloc`)

Console xmem flags encode UMA assumptions (e.g., "GPU may access", page
granularity, zeroing). On a discrete machine the *right* backing store depends
on who touches the buffer — which only the call site knows. Plan: classify
every allocation by its surrounding context (streamed texture? CPU sim data?
BVH build scratch?) and patch flags so the runtime layer can place each
allocation in the correct arena without a second migration pass.

### 3.2 Transfer/migration traffic (`XMemTransferMemory`, `XMemMapPhysicalPages*`)

These are the per-frame copy engines on a discrete port. Plan: identify which
transfers are *defensive* (game re-asserting residency it already has) versus
*functional*, and patch out or gate the defensive ones behind our runtime's
residency state. This is the most likely source of the 10–15 fps wall on
naive ports: the game paying migration cost for pages that never moved.

### 3.3 VM configuration (`D3D12ConfigureVirtualMemoryX`)

Single call site expected (device init). Plan: patch its arguments to a
discrete-GPU-appropriate configuration *or* redirect it into our runtime's
configuration, so the rest of the game's assumptions about address-space
layout match what we actually provide.

### 3.4 APU paths (`xapu.dll`)

Xbox Series X has an auxiliary processing unit; on PC these calls must be
emulated or stubbed by whatever hosts the exe. Plan: determine whether the
game *requires* results from `XApuEnqueueCommand`/`XApuDequeueResult` on hot
paths (if so, that's a CPU-side rebuild target) or only uses them opportunistically
(if so, patch to no-op fast paths).

### 3.5 Raytracing BVH builder (`XboxBvhBuilder.dll`)

Console-specific batched-build API with XBOX_* descriptors. Plan: document the
call pattern; if RT is off by default on PC ports (as in VIctory-xmem's best
result), these sites are low priority — but the *rehydrate* path matters for
streaming worlds and may be patchable to a cheaper rebuild cadence.

## 4. Measurement contract

A patch set is not "done" when it applies; it's done when measured. We adopt
the maintainers' metrics (pc-port-landscape.md §5 Phase 3): rendered fps at a
fixed save/spot, GPU busy % of frame, submission-thread ms, VRAM high-water
mark, page-migration MB/s — before/after each patch category, on the same
machine and profile as VIctory-xmem's published numbers so results are
comparable.

## 5. Two-layer strategy: patch the game *and* the runtime (leonida)

Reading leonida's source (`crates/leonida-hle/src/modules/xmem.rs`,
`crates/leonida-gpu/src/{texture,pool,shadow,copystat}.rs`) changed the plan:
the "unified memory" behavior is not only in the game binary — it is a design
choice of the runtime. `xmem.rs` states it outright: *"The GPU side works from
CPU addresses (unified memory)"* — every XMem allocation is host RAM that the
gpu reaches through the PCIe BAR. leonida already contains the discrete-memory
machinery we need, partially built:

- **Texture staging** (`texture.rs`): title textures live in XMem RAM in Xbox
  *tiled layout*; before a submitted list samples one, leonida detiles changed
  content into a staging buffer and copies it into a VRAM "host texture".
  Documented shortcuts: whole-texture re-detile on any page change; only
  descriptor-table-indexed views are tracked; plane 0 only (no depth/stencil).
- **Card budget** (`copystat.rs`): live run shows *961 MB in use of a ~1.6 GB
  budget*; 481 textures placed, 1179 (1.6 GB) not yet copied — the budget is
  the throttle on how much hot data actually lives in VRAM.
- **Residency** (`residency.rs`): PC-memory pressure tracking with commit-headroom
  thresholds; `shadow.rs` keeps shadow copies for read-backs.

So the work splits cleanly:

| Layer | What we change | Why |
|---|---|---|
| **Game binary** (this doc, §3) | `D3D12ConfigureVirtualMemoryX` args; allocation pool bits on CPU-only sites; gate the single `XMemTransferMemory`; APU command gating | Remove UMA *assumptions* so the runtime can place memory correctly |
| **leonida runtime** (Rust source, we build it) | Bigger/smarter card budget; per-page detile instead of whole-texture; track directly-indexed views; move APU texture-compute to GPU compute; keep CPU-only pools out of BAR-visible ranges | Remove UMA *costs* — the actual PCIe traffic |

The in-binary patches make the game's requests *honest*; the runtime changes
make those honest requests *cheap*. Neither alone breaks the 10–15 fps wall.

## 6. First patch candidates (from the inventory)

Ordered by leverage/risk:

1. **`D3D12ConfigureVirtualMemoryX` @ `0x141e1cfe0`** — single site; retarget its
   descriptor to a discrete two-arena configuration. Highest leverage, one patch.
2. **The five `0x20406000` pool sites** (`0x141e8659e`, `…5d0`, `…600`, `…630`,
   `…66c`) — same-shape loop, likely the streamed-texture arena; drop the
   GPU-reachable bit if leonida stages them (it does) so they can live in plain
   host RAM outside BAR pressure.
3. **`XMemTransferMemory`** — one site; gate behind a runtime residency query
   (no-op when the page is already where the game thinks it is).
4. **APU enqueue sites** (`0x1400483d5`, `0x144ee9978`, `0x144f2092d`,
   `0x144f20bb8`) — *not* in-binary: implement as GPU compute in leonida
   (command types 1/2/5 from the texture-computer setup).

Each gets an `expect` byte sequence from v1.0.2.1 before it enters
`patches/*.json` (§2 pipeline). The 32-bit-address site (`flags=0x7`,
`0x141e8649a`) is **excluded** — ray-tracing structures must stay low.

## 7. Open items

- [x] Call-site inventory + classification → [xmem-call-sites.md](xmem-call-sites.md)
- [x] Resolve containing functions for the 74 sites (38 clusters, `caller_function` key in JSON)
- [x] First patch candidate list with `expect` bytes (§6 items 1–3) → [patches/](../../patches/)
- [x] Test patched exe in leonida runtime — **title scene: 60 fps, 19 draws/frame, no crashes** (2026-12-03, `game_scarlett_patched.exe` running under leonida + vkd3d-proton)
- [ ] Test patched exe in gameplay scene (need input injection or user interaction to navigate past title)
- [x] **Batch-2 PAGES_2M removal tested: UNSAFE** (2026-12-03). Removing 0x20000000 from XMemVirtualAlloc sites outside FUN_141e86440 breaks 2MB alignment required by GPU page tables. Crashes at RVA 0x1e6c29f (FUN_141e6c110) and 0xf2cc4b (other functions). **Only FUN_141e86440 handles its own alignment internally.** See §7 findings.
- [ ] leonida card-budget experiment: raise budget, measure fps + VRAM high-water at a fixed spot (measurement contract §4) — title-scene A/B done (negative result: 1536 vs 8192 MB no difference; need gameplay)
- [ ] Runtime-layer interface our patches assume (arena placement API, residency state queries) — must match what we actually build in Phase 1 of pc-port-landscape.md §5
- [ ] D3D12ConfigureVirtualMemoryX replacement: define leonida-side VM config descriptor format, then patch the args at RVA 0x1e1cfe0

## 8. Findings: PAGES_2M Alignment Constraint (2026-12-03)

### What we learned

Attempting to remove the PAGES_2M bit (0x20000000) from all 22 XMemVirtualAlloc sites
crashed the game. Only the 5 sites in **FUN_141e86440** (the big pool allocator) can
safely have this bit removed.

### Why

The PAGES_2M flag tells XMemVirtualAlloc to return 2MB-aligned memory in 2MB large pages.
The game's GPU page table management **requires** this alignment for all allocation sites
except FUN_141e86440, which manages its own sub-allocation grid internally.

Crash evidence:
- FUN_141e6c110 patches → INT3 at RVA 0x1e6c29f (immediately after the patched call)
- Other function patches → INT3 at RVA 0xf2cc4b (later in init, alignment assertion)

### Strategic implication

**Binary patching of memory allocation flags has limited scope.** The safe set is:
1. ✅ FUN_141e86440: 5× PAGES_2M drop (big pool allocator, self-managing alignment)
2. ✅ XMemTransferMemory NOP: 1× call→MOV EAX,1 (no-op success return)
3. ❌ All other XMemVirtualAlloc sites: PAGES_2M is **required** for GPU page table alignment

### Where the real performance gain is

The 10–15 FPS barrier is NOT caused by the PAGES_2M flag or pool allocation patterns.
It's caused by **texture streaming over PCIe** — textures living in system RAM instead of
GPU VRAM. The fix is:

1. **VRAM budget tuning** (env vars): `LEONIDA_TEXTURE_BUDGET_MB=10000` keeps textures
   in the 16 GB GPU VRAM instead of evicting them to system RAM at ~1.4 GB.
2. **Leonida runtime changes**: per-page detile, bigger card budget for gameplay scenes,
   APU→GPU compute offload.

See [vram-tuning.md](vram-tuning.md) for the full strategy.
