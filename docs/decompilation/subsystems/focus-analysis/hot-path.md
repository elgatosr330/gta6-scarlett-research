# Hot-path core infrastructure — focus analysis (by call-graph degree)

The keyword scanner ([focus_scan.py](../../../../tools/focus_scan.py)) finds the *naming/config* surface well but is blind to
**literal-free hot loops** — functions with no string anchors that are called from everywhere. Those are found by
**call-graph degree** instead: high **in-degree** (many callers) + real size = a per-frame helper on the hot path.

This doc tracks those hubs. They matter for the FPS goal because they are where the game's *own* per-frame CPU work
concentrates — and, critically, one of them is a **central object/handle registry** that nearly every subsystem resolves
through every frame.

## The central handle→object registry (`DAT_14abbf370`, observed)

Two of the highest-in-degree functions in the binary resolve through the **same global table `DAT_14abbf370`**, which is
laid out as `{ base_ptr, element_size, …, presence_bitmap }`:

- **`0x1452dfd90`** (size 416, **in-degree 508**) — **index + presence-bitmap resolver**. Reads a `ushort` index from its
  argument, computes `ptr = base + index * element_size`, then tests the validity bit
  (`*(byte*)(bitmap + (index>>3)) >> (index&7) & 1`) and returns the object pointer or null. This is the fast "give me
  object N if it's alive" path.
- **`0x1450caf90`** (size 290, **in-degree 517**) — **locked lookup**. Acquires a lock on the table header
  (`FUN_140004b40(&DAT_14abbf350)`), walks `DAT_14abbf370` with an explicit `LOCK()`, handles a `-2` sentinel, and returns
  a resolved handle. The thread-safe sibling of the resolver above.

**Port implication (inferred):** this is the engine's core **entity/resource reference mechanism** — ~1,000+ call sites
across rendering, simulation, audio and UI all funnel through it per frame to turn an index into a live object pointer.
It is cheap on its own (a pointer arithmetic + bit test), so it is not the FPS bottleneck; but it is the single most
load-bearing data structure for *understanding* how the game references things, and any patch that rewrites object
lifecycle must go through here. The presence-bitmap layout means "is this entity alive" is a 1-bit read — a clean target
if a PC port ever wants to batch liveness checks.

## Characterized hot-path helpers (by in-degree)

| Address | size | in / out | What it does (inferred from structure) |
|---------|-----:|----------|----------------------------------------|
| `0x145311e80` | 201 | **657** / 1 | **SIMD AABB / frustum containment predicate.** Takes a 4-float center, reads a type enum (`param_1[4]`, masked <5), and runs AVX `vcmpps`/`vmovmskps` on `center ± extent` vs 0 → returns a compare mask. Core **culling math**, called from the visibility/cull front end everywhere. |
| `0x144edcc50` | 738 | **571** / 2 | **SIMD vector-math / periodic-wrap helper.** Heavy AVX (`vblendvps`, `vshufpd`) ending in an `fmodf` with a NaN guard → a phase/angle/periodic wrap. Per-frame math utility (time/phase/rotation class). |
| `0x1450caf90` | 290 | **517** / 5 | **Locked handle→object lookup** on the central registry `DAT_14abbf370` (see above). |
| `0x1452dfd90` | 416 | **508** / 2 | **Index + presence-bitmap resolver** on the central registry `DAT_14abbf370` (see above). |
| `0x144e2d5a0` | 1937 | **391** / 4 | **SIMD clamp / range-bucket helper.** Compares a float against several thresholds (`DAT_14615adac`, `…618b4`, `…624c0`, …) using the AVX clamp idiom (`vminss` → `vcmpss` → `vblendvps`) and writes a band index out. Multi-band structure → **LOD / distance attenuation bucketing**. |

### Reading of the set (inferred)

The per-frame CPU work is dominated by two families: **(1)** SIMD float math — culling predicates, clamps/buckets,
periodic wraps — each cheap but called hundreds of times; and **(2)** the central handle→object registry lookups. Neither
family is the FPS bottleneck on a discrete GPU (that is leonida's XMem copy cost, see [memory-xmem.md](memory-xmem.md));
these are the game's *native* per-frame CPU profile. Documenting them completes the picture of what the engine does each
frame independent of the port, and pins down the object-reference mechanism any lifecycle patch must respect.

## Method note

Ranked by in-degree among functions not yet documented (size ≥ 150 to skip thunks), from `focus_all.tsv`. The keyword
score column is empty for all of these (`-`) — confirming they are literal-free and only discoverable by degree. Next
candidates in the same ranking: `0x1453c60b0` (in 443), `0x145302dc0` (in 423), `0x144f3e9a0` (in 324),
`0x144ef6160` (in 288, out 11), `0x144fe4920` (size 7160, in 130).
