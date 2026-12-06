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

## Batch 5 — registry slot replacement, pool teardown, and the global hash map

**`0x1450bc1b0`** (size 668, **in-degree 258**) — **registry slot replacement with lock-free free list.**
The list-aware sibling of `0x145302dc0`. Registry elements carry embedded doubly-linked-list indices
(prev/next ushorts at +8/+10, `0xffff` sentinel); this function unlinks the old element (rewiring neighbors,
including an external holder's back-pointer), clears its presence bit under LOCK, decrements the count field [2],
and pushes the freed index onto a **lock-free free list** in field [4] — whose upper 32 bits act as an
epoch/version counter incremented on every pop (ABA protection). It then pops a fresh index (CAS-style retry loop,
`-2` = empty sentinel), increments the count, sets the presence bit, runs add/remove callbacks when field [3] is
non-null (`FUN_140189080` / `FUN_14004c030` — constructor/destructor hooks), re-links into the list via
`FUN_1450cb0c0`, and stores the new index back into the caller's slot. The state bump from entry is released at the
tail (`FUN_144d9dab0(&DAT_14abbf350)`, paired with `FUN_140004b40`). This is the engine's core *object swap*
operation: every entity/resource re-binding goes through free-list pop + presence-bit set + list relink.

**`0x14546b690`** (size 339, **in-degree 255**) — **reference-swap primitive, sibling instance.** Structurally
identical to `0x145302dc0` (batch 4): no-op when unchanged, state bump, release old through the in=508 resolver,
install new into `DAT_14abbf370` with the `-2` sentinel walk. A second copy of the same acquire/release pattern —
either a per-object-class duplicate or an inlining artifact; both are on the hot path.

**`0x14591efb0`** (size 234, **in-degree 240**) — **pool teardown / bulk free.** When the pool's secondary buffer
(field [3]) is live: computes total size as count × stride (`param_1[1] * *(+0xc)`), rounds up to a 64 KB boundary,
then walks a per-64KB-chunk flag word array and calls `FUN_142216a60` on each marked chunk (per-chunk release),
frees the rounded total, and releases both backing buffers ([3] and [5]) through an alloc-handle → free pair
(`FUN_144fc99c0(0,5)` + `FUN_140093420`), zeroing the pool header. Pools are evidently created/destroyed frequently
(in=240) — consistent with per-streaming-region or per-level memory pools.

**`0x1451ba480`** (size 157, **in-degree 225**) — **per-entity flag marking.** Gated by a flag byte at +0xc8 of the
caller struct (`& param_2`); resolves an owner object via id at +0x9c (`FUN_1451ba520`), then sets bit `0x20` in a
byte inside the owner's slot array — indexed by a 6-bit field extracted from +0xd0 (bits [5:0] of an int, ×8 byte
stride, base at owner+0x50+0x10). Pattern = *"mark entity X's slot Y dirty/active"* on a per-owner 64-slot byte
array. High call count suggests per-frame per-entity state marking (visibility/dirty/activation class).

**`0x144f1f810`** (size 176, **in-degree 224**) — **global hash-map lookup (MurmurHash3 finish).** The mix is the
textbook MurmurHash3 finalizer — `(h >> 10 ^ h) * 0x85ebca6b` then `(h >> 13 ^ h) * 0xc22b1f35` (the two constants
appear negated in the decompile). Bucket = `hash & (size-1)` with a power-of-two table size in `DAT_14ab5d228`,
16-byte entries at `DAT_14ab5d230`, and **linear probing** on collision. One of the most-called functions in the
binary resolving through a single global map — an id/hash → 16-byte-record directory (resource or property class).

### Reading of the set (inferred)

Batch 5 completes the registry picture: elements are doubly-linked, allocation is a lock-free epoch-protected free
list with constructor/destructor callbacks, and pools tear down in 64 KB chunks. The two new cross-cutting structures
are the **global MurmurHash3 map** (`DAT_14ab5d228`/`DAT_14ab5d230`) — a second load-bearing directory beside the
presence-bitmap registry — and per-owner 64-slot flag arrays. Still none of this is the discrete-GPU bottleneck;
it is the native CPU reference/allocation profile any port must keep correct.

## Batch 6 — entity record resolution, slot reset, fixed-point spatial quantization, typed member scan

**`0x144fe3470`** (size 175, **in-degree 214**) — **per-entity 16-byte record resolver.** Writes a 16-byte
record to its output. Multi-source lookup for the id at +0x9c of the entity: (a) when the mode flag is 0 and a
global default object exists (`FUN_1450bb780`), fill from it; (b) otherwise validate the id, read a category byte
at +0x30, and do a table lookup keyed by {entity high bits | category} → index into one of **32 per-category arrays
of 16-byte records** (`DAT_14a951468` = pointer array, entries at +8, stride 0x10); (c) fallback to an id-based
resolver; (d) else zero the output. Pattern = *"get this entity's associated record"* with a category fan-out —
per-entity state/parameter fetch on a hot path.

**`0x144fe0120`** (size 991, out 25, **in-degree 210**) — **entity-relation predicate (multi-level).** Given two entity
pointers (ids at +0x9c each), answers *"are these related / the same side?"* through a cascade: (a) an optional
mode-flagged check (`FUN_144fe0660` with packed flags from the mode/count args); (b) owner identity — resolve entity 1's
object and test whether its +0xf8 field already points at entity 2; (c) **key comparison** — extract a key from each
entity (`FUN_1401331f0`) and compare (`FUN_1401337d0`); (d) direct relation probe (`FUN_144fe0b10`); (e) **shared
group/ancestor** — resolve both ids, walk to +0x128 on each, and test equality of the group object
(`FUN_144f81f90`); (f) asymmetric checks in both directions (`FUN_144fe05a0`). On any match it returns an encoded tag
(kind byte 1 | id>>8). Pattern = per-frame pairwise entity queries — *same owner / same crew / same faction* class.

**`0x145224ba0`** (size 245, **in-degree 200**) — **slot hard-reset to a new object.** Companion to batch 4's
aliasing function (`0x1453c60b0`, which syncs with payload compare): this one *resets*. Sets the slot's flag bytes
(offset 8 keeps only bit 0x80; offset 12 = old & 0xfe | mode), resolves the packed handle at offset 24 through the
`DAT_14abbe7c0` sibling registry, and if it doesn't already point at the target re-encodes a fresh packed handle from
the target's address (bucket byte at +0x30, offset-within-bucket, 10-bit presence tag; `0x1ffff` sentinel for null),
then zeroes the payload half of the slot.

**`0x144f92060`** (size 273, **in-degree 187**) — **SIMD transform → fixed-point quantize → fractional lerp.**
Resolves a matrix object from {byte at +7, qword at +8}; if a flag bit (+0x5d & 0x80) is set it diverts to an
indirect path (`FUN_1433dd9e0`). Otherwise: AVX **3×4 matrix × vector** multiply (rows at +0x40/+0x50/+0x60,
translation column at +0x70) with a reciprocal-scale correction polynomial against global constants, then
`vroundps` to integer and a **16.16 fixed-point fractional extraction** (`vpunpckhwd` → `vpsrad 16` →
`vcvtdq2ps`) used as a lerp factor between the quantized grid value and its neighbor. Net effect: *transform a
coordinate, snap to an integer grid, interpolate by the sub-grid fraction* — a spatial sampling / grid-quantization
helper (medium confidence on the exact consumer; structure is unambiguous).

**`0x144ffa120`** (size 238, **in-degree 178**) — **typed member scan with vtable dispatch.** Iterates a container's
member array (count at +0x570, accessor `FUN_144ffa210`); for each element it checks the **vtable**
(`*(code**)(elem+0x10) == &LAB_1456b56d0`) — if the element is of one specific class it decodes a packed handle at
+0x18 through the `DAT_14abbe7c0` sibling registry, otherwise it makes a **virtual call** (vtable slot +0x10,
a get-reference method). Returns the first member whose resolved reference equals the target. Pattern =
*"find entity X in this group/crew/party"* — membership lookup with per-class resolution.

### Reading of the set (inferred)

Batch 6 shows the sibling registry (`DAT_14abbe7c0`) is used for *reset* and *typed-scan* paths just as the central
one is for swap/resolve, adds a **multi-level entity-relation predicate** (owner → key → group cascade), a
**32-category per-entity record table**, and a **fixed-point grid-quantize + lerp** spatial helper. The vtable check in
`0x144ffa120` is also the first clean evidence of C++ class dispatch inside these literal-free hubs — the registry
elements are polymorphic objects.

## Method note

Ranked by in-degree among functions not yet documented (size ≥ 150 to skip thunks), from `focus_all.tsv`. The keyword
score column is empty for all of these (`-`) — confirming they are literal-free and only discoverable by degree. Next
candidates in the same ranking: `0x144f3e9a0` (size 152, out 4, **in 324** — carried over from the
original queue), `0x1450422a0` (size 1181, in 172), `0x145338810` (in 161), `0x144fdb460` (size 701, in 149),
`0x144eb6c10` (size 748, in 146).
