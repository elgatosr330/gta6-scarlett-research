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

## Batch 4 — registry reference primitives & global list maintenance

**`0x1453c60b0`** (size 427, **in-degree 443**) — **handle-slot aliasing / sync.** Both arguments are "handle slots"
carrying a packed 32-bit handle at +0x10 and a payload field at +0x14. Each packed handle decodes to {17-bit index,
5-bit bucket id} into the 32-bucket table `DAT_14abbe7c0` — a **sibling instance of the central registry structure**
same layout: base pointer, element size, presence-bitmap array and full-mask at offsets [0], [1], [5], [6]. After
resolving both slots to object pointers, if they differ it re-encodes slot A's packed handle from slot B's resolved
address (bucket byte stored in the object at +0x30, offset-within-bucket, and a 10-bit tag recovered from the presence
word). Finally a 16-byte SIMD compare of the two payload fields (`FUN_144fdb170`) gates copying B's payload into A.
Net effect: *make reference slot A agree with slot B* — object aliasing plus payload synchronization. The packed-handle
bit layout (17-bit index | 5-bit bucket | 10-bit tag) is now fully decoded from this function.

**`0x145302dc0`** (size 348, **in-degree 423**) — **reference-swap primitive (release old / install new).** No-op when
unchanged; otherwise bumps the registry's global state (`FUN_140004b40(&DAT_14abbf350)`), releases the old object through
`0x1452dfd90` — the in=508 resolver documented above, i.e. release goes through the same presence-bitmap path — writes
the new value, and if non-null inserts it into `DAT_14abbf370` (walking field [4] with a `-2` sentinel). This is the
**setter paired with the resolver**: together they form the acquire/release pair of the engine's core object-reference
mechanism.

**`0x144ef6160`** (size 284, **in-degree 288**) — **active-member resolution with fallback chain.** Given a container,
reads an id at +0x9c and resolves it via `FUN_144ef6280`; if the result is null or carries neither of two state flags
(+0x1c bit 0, +0xa8 bit 0) it falls back to a second lookup (`FUN_144e59150`) plus a validity probe (`FUN_144ef62d0`),
and on success returns an **encoded tag** — low byte = kind code 1, upper bits = id>>8. A deeper fallback re-resolves
through `FUN_144ef6310`, walks a large entity struct (state field +0x2b58 == 1 and validator `FUN_140e6b1c0` on +0x2b50,
both checked twice), plus flag-byte tests (+0x2b bits 1/2). Returns 0 when nothing is valid. Pattern = a
*"who is the currently active sub-object"* query (active weapon / attachment / actor class) with multi-level fallback.

**`0x144fe4920`** (size 7160, **in-degree 130**) — **locked global list maintenance.** No string literals; touches only a
tight cluster of four adjacent globals (`DAT_14a95deb8..ded0`, spaced 8–16 bytes apart = one {head, size, count, tail}
struct) and calls the small utility family `FUN_1400063f0` (×20), `FUN_140006180` (×6), `FUN_1400062d0` (×4). The tail
shows explicit LOCK/UNLOCK around mutation of the global with a do-while retry on `FUN_1400062d0(&DAT_14a95dec8, 1, …)`
— concurrent list insert/search. Argument is a pointer to a 16-byte record. Characterization (medium confidence):
engine-wide bookkeeping over a shared collection of 16-byte records (pool / queue / dirty-set maintenance), not
per-frame math.

### Reading of the set (inferred)

The top of the in-degree ranking is dominated by **reference machinery**: aliasing/sync (`0x1453c60b0`),
swap/release-install (`0x145302dc0`), active-member resolution (`0x144ef6160`). Combined with batch 3's resolver pair,
the engine's per-frame CPU profile is: *resolve → alias → swap* references through two sibling presence-bitmap tables
(`DAT_14abbf370`, `DAT_14abbe7c0`), plus SIMD math. None of it is the discrete-GPU FPS bottleneck (that remains leonida's
XMem copy cost, see [memory-xmem.md](memory-xmem.md)) — but the decoded packed-handle format and the acquire/release pair
are exactly what any lifecycle patch must preserve.

## Method note

Ranked by in-degree among functions not yet documented (size ≥ 150 to skip thunks), from `focus_all.tsv`. The keyword
score column is empty for all of these (`-`) — confirming they are literal-free and only discoverable by degree. Next
candidates in the same ranking: `0x1450bc1b0` (size 668, in 258), `0x14546b690` (in 255),
`0x14591efb0` (in 240), `0x1451ba480` (in 225), `0x144f1f810` (in 224), `0x144fe3470` (in 214),
`0x144fe0120` (size 991, out 25, in 210).
