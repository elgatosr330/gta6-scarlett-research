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

## Batch 7 — three-tier resolver, refcounted hash-registry release, threshold-gated commit, entity teardown, free-slot scan

**`0x144f3e9a0`** (size 152, **in-degree 324**) — **three-tier object resolver with kind validation and global-default fallback.**
Fetches a global subsystem via `FUN_144da10f0()` (null → return 0). When `param_3 == -1` it resolves directly from the
subsystem's field +0x658 (`FUN_144f3ea40(*(lVar1+0x658), 0x162)` — id/size constant 0x162 = 354). Otherwise it makes a
two-stage lookup through `FUN_140558120(param_1, 1)` then `(param_1, 0)`, and each candidate must pass the **kind check**
`*(int*)(cand+700) == param_3` (offset 700 = 0x2BC — a type/kind discriminator). If neither lookup hits and the caller
passed "allow default" (`param_2 == '\0'`), it falls back to resolving from a *different* subsystem field (+0x650, same id
0x162). Returns 0 only when every tier fails. Highest in-degree function in this queue (324) — the engine's workhorse
"give me object X of kind K, else the default" accessor.

**`0x1450422a0`** (size 1181, **in-degree 172**) — **refcounted release on a hash-table registry (third instance).**
Reads a packed handle at `param_1+0xc`; sentinel `0x1ffff` → no-op. Bumps state on `DAT_1499fd168`, then operates on the
header at `DAT_1499fd288`: [0]=count, +16=hash-table base (8-byte slots {handle u32, refcount-index u32}),
+40=presence/refcount array, [5]=array capacity, +48=array base. Lookup is again the **MurmurHash3 finish**
(`0x85ebca6b` / `0xc22b1f35`) with power-of-two mask and linear probing — same hash family as `0x144f1f810`, but this
registry is **reference-counted**: on hit it decrements the count at `*(puVar9+10)+idx*4`; when that drops below 2 it runs
the full release:
- removes the entry from the hash table with **Robin-Hood relocation** — a do/while loop comparing probe distances and
  moving entries into earlier slots when a closer one is available (steal-from-long-probes), then stamps `0x1ffff` and
decrements the count;
- **swap-remove compaction**: copies the last array element into the freed index and decrements capacity (`puVar9[5]`);
same for the parallel refcount array (`puVar9[9]`);
- if the *moved* element carries a live handle, rehashes it (its position changed).
Net effect: *"release one reference to object X; on last reference, evict from hash table and compact arrays."*
in=172 → per-frame object-release path.

**`0x145338810`** (size 172, **in-degree 161**) — **SIMD threshold gate → state commit.**
Broadcasts a global float `DAT_145fc6f70`, ANDs the four u32 inputs (`param_2`) against per-lane mask
`DAT_145fc6f4c`, then does an AVX greater-than compare (`vcmpps` imm 0x11 = GT) + `vmovmskps`. If **all four** values are
below the global threshold: sets state byte to 4 at `param_1+2` (low byte of a flags word, `& 0xffffff80 | 4`), and if the
packed handle at `param_1+5` is valid per the sibling registry `DAT_14abbe7c0` (full presence check: bucket table + tag
match + full mask) releases it (stamps `0x1ffff`). Then copies 24 bytes from `param_2` into `param_1` (+0/+8/+0xc) and
zeros `param_1+6`. Pattern = *"when all four metrics are under the global limit, commit new data and drop the old
reference."* (Inferred: the four floats are per-channel/per-axis metrics — distances, times, or rates.)

**`0x144fdb460`** (size 701, **in-degree 149**) — **full entity teardown / recycle.**
Calls `FUN_144fdb720(param_1, 0)`; releases the packed handle at +0x60 through sibling registry `DAT_14abbe7c0` (stamps
sentinel); zeroes state fields +0x40 (16 B), +0x98, +0xb0, **+0xc8** — the same flag byte batch 5's `0x1451ba480` marks,
confirming this is the same entity type — and +0xe0. If +0xf0 is non-null: bumps state on `DAT_14abbf350`, reads a ushort
index at +0xe8, resolves the element via presence bitmap, **unlinks from the central registry's embedded doubly-linked
list** (prev/next at +8/+10 with `0xffff` sentinel — same pattern as batch 5), then:
- computes slot index = (element offset ÷ stride); **clears the presence bit under LOCK()** (atomic AND-NOT on the bitmap
  byte);
- decrements the count (`plVar6[2] -= 1`) under LOCK();
- **pushes onto a lock-free free list with CAS + ABA counter**: stores the old head into the freed slot, then
  `if (head == old) head = idx | (old << 32)` — epoch in the upper 32 bits, exactly matching batch 5's free-list structure;
- invokes a dtor callback (`FUN_140189080`) if one is registered at plVar6[3].
Final cleanup: clears bit 0 of the byte at +0x110, stamps constant `0x800bf800000` into +0x108 (packed float pair / magic),
releases +0x100 through a thunk if non-null, zeros +0xfc/+0xf8. This is the **destructor** that pairs with batch 5's
slot-replacement primitive (`0x1450bc1b0`) — acquire/replace on one side, teardown/recycle on this side.

**`0x144eb6c10`** (size 748, **in-degree 146**) — **memoized first-free-slot scan over a fixed 35-slot pool.**
Early-out when `*(param_1+0x96) != -1` (result already cached). Otherwise linear-scans shorts at offsets
0x00, 0x04, …, 0x88 (stride 4 bytes = 35 slots, indices 0..34) for the first `-1` sentinel; uVar1 = that slot index. The
final else encodes "no free slot" as `0x23` (35): `(param_1[0x88] == -1) ^ 0x23` yields 34 when the last slot is free,
35 when full. Stores the result into +0x96 so subsequent calls early-out. Pattern = *"lazily find and cache the first
empty slot in a fixed-size per-object pool (or report 'full')."* in=146 → frequent small-pool allocation.

### Reading of the set (inferred)

Batch 7 closes out the object-lifecycle picture: **resolve** (`0x144f3e9a0`, three-tier with kind check + global
default), **release** (`0x1450422a0`, refcounted hash registry — third instance, Robin-Hood relocation + swap-remove
compaction), **commit** (`0x145338810`, SIMD threshold gate that swaps data and drops the reference), **teardown**
(`0x144fdb460`, full recycle with atomic presence clear + ABA-protected free-list push + dtor callback), and **slot
allocation** (`0x144eb6c10`, memoized scan of a 35-slot pool). The per-frame CPU profile is now consistent across all seven
batches: resolve → alias → refcount swap/release through presence-bitmap tables, with SIMD math and hash-map lookups
interleaved. None of this is the discrete-GPU FPS bottleneck (that remains leonida's XMem copy cost — see memory-xmem.md);
it is the native CPU reference/allocation profile any port must keep correct.

## Batch 8 — indirect-index slot lookup, SIMD vector normalization, reference assignment, scalar curve mapper, vtable event dispatch

**`0x144e25cf0`** (size 312, **in-degree 143**) — **u16 slot lookup with indirect-index remapping chain.**
Returns `0xffff` for the `0xffffffff` sentinel. Primary path: reads a count at +0x1c4 of the table object
(`*(param_1+0x170)`); if the index is in range it indexes a **6-byte record array** (base at +0x1c8) — flag byte at
record offset 4, value u16 at offset 2 — and returns the u16 only when flag bit `4` is set. Out-of-range indices take an
indirect path: walks a chain of objects (+0x100 → +0x1a0, falling back through +0x468/+0x4a0 → +0x100), bounds-checks
against a second count at +0x1d4, then **loops `thunk_FUN_144da5a50` remapping the index until it lands in range** —
param_2 is not always a direct slot but can be an indirect ID that must be translated. A null-table fallback builds a key
(`FUN_14002cb00`) and looks up through `FUN_14006bb80` on two table fields (+0x20, +0x34). Pattern = *"give me the u16 ID
stored in slot N (directly, or after indirect remapping); 0xffff if absent."* in=143 → per-frame ID lookup (slot→ID
class: texture/material/animation indices).

**`0x1452444e0`** (size 179, **in-degree 142**) — **SIMD vector normalization with rsqrt + Newton-Raphson refinement.**
Takes a float4 (`param_2`); ANDs each lane against mask `DAT_145fc6f4c` and compares greater-than the broadcast global
`DAT_145fc6f70` — **the same two globals as batch 7's `0x145338810`**, confirming a shared vector-math subsystem with
global magnitude limits. If all four lanes pass: checks at least one lane is non-negative, squares the lanes,
`vblendps` + double `vhaddps` → scalar length²; if that is below global limit `DAT_14615b36c`: **`vrsqrtps`** (hardware
reciprocal-sqrt approximation) refined with one Newton-Raphson step using magic constant `DAT_145fc6f08`
(`((r·r·len²·C − C)·r + r)`), then scales the original vector → normalized float4 written to `param_1`. Pattern =
*"normalize this direction/normal if its magnitude is within the global limits."* in=142 → per-frame vector
normalization.

**`0x144fdafd0`** (size 415, **in-degree 137**) — **reference assignment: copy object handle + payload from source to dest.**
Resolves the packed handles at `param_2+0x10` and `param_1+0x10` through sibling registry `DAT_14abbe7c0` (full presence
check). If they differ: when the source resolved to null it stamps sentinel `0x1ffff`; otherwise it **re-encodes a fresh
packed handle from the resolved pointer** — bucket byte at object +0x30, index = (ptr − base) ÷ stride & 0x1ffff, tag bits
from the presence array (`& 0x7fe0000 << 5`) — exactly the inverse of batch 4's decode. Then compares the u32 payloads at
+0x14 via `FUN_144fdb170` (typed equality; lives in the same module region as batch 7's teardown) and copies the source
payload only when changed. Returns `param_1`. Pattern = *"assignment operator for a {handle, payload} slot — point this
reference at the same object as that one."* in=137 → per-frame reference copying / entity state sync.

**`0x144e2d0f0`** (size 507, **in-degree 135**) — **scalar curve mapper: sign-dependent grid quantization + residual polynomial shaping.**
Gated on the input float not being NaN/Inf. Broadcasts the scalar; a `vcmpps > 0` select blends between two constant sets
(**sign-dependent**: positive inputs use one offset/step pair, negative another), then `(x − blended)·k + blended` and
**`vroundps` (round-to-nearest)** — quantizing x onto a sign-asymmetric grid. The residual `rounded·scale + x` feeds two
piecewise **polynomial evaluations** (`x²(x²C₃+C₂)+C₁`-shaped chains over ~10 global coefficients), interleaved with
float-bit extraction tricks: `(uint)f & mask | const`, `vpcmpeqd(x,x)` non-zero tests, int↔float conversions, and `vpand`
with bit masks — mantissa-bit harvesting for the curve approximation. Net effect: *"map a scalar through a quantized,
sign-asymmetric piecewise-polynomial curve"* (four lanes at once). Medium confidence on the exact math; structure is
unambiguous. in=135 → per-frame scalar shaping (easing/grading/loudness-class mapping).

**`0x145024b40`** (size 213, **in-degree 132**) — **vtable-based event dispatch with devirtualization fast path.**
Reads a handler count at `param_1+0x5c`; for each of the count u32 IDs at +0x60 it indexes the global class table
`DAT_14ab5d248` to get a vtable, then calls **vtable slot +0x18** with (handler, param_1, param_2, &result) — except when
the slot points at `FUN_140168fc0`, in which case it calls that directly (**devirtualization**: skip the indirect jump for
the base implementation). The first handler returning non-zero wins; if none handled it, a default handler
(`FUN_140169920`) runs. Finally a **virtual call on `param_2` through vtable slot +0x30** delivers the result (skipped when
the slot is `FUN_144e89130`, again devirtualized). Pattern = *"send event X to object Y: walk its registered handler
types, first success wins, then notify the payload."* in=132 → per-frame event/message dispatch.

### Reading of the set (inferred)

Batch 8 adds the **vector-math and dispatch** layer on top of batch 7's object lifecycle: a shared SIMD vector subsystem
with global magnitude limits (`0x1452444e0` normalizes, `0x145338810` gates commits — same two globals), a **scalar
curve mapper** with sign-asymmetric quantization + polynomial shaping, an **assignment operator** that canonicalizes
packed handles (the exact inverse of batch 4's decode), an **indirect-index slot lookup** whose out-of-range path remaps
IDs through a chain, and a **vtable event dispatcher** with devirtualized fast paths. The per-frame CPU picture is now:
resolve → alias → refcount swap/release → vector/curve math → event dispatch — all through the presence-bitmap registry
families already mapped.

## Batch 9 — priority-fallback lookup, bulk-push with SBO, active-entity getter, central-registry slot swap, candidate validation

**`0x145203960`** (size 173, **in-degree 131**) — **priority-fallback object lookup.**
Tries `FUN_144f3ea60(param_1, param_3, N)` for N in the order **5, 4, 3, 1, 2, 0** (note: not strictly descending — level 1 is tried before 2), returning the first non-null hit. If every level misses and `param_4` is set, falls back to a secondary source lookup `FUN_145203a10(param_2, param_3)`. Returns 0 when all fail. The helper lives in the same module as batch 7's three-tier resolver (`FUN_144f3ea40`), so this is the **resource-resolution-with-fallback-priorities** path (LOD/quality-tier class): *"give me object X at any priority level, else from the secondary source."* in=131 → per-frame multi-tier resource lookup.

**`0x1451ae770`** (size 250, **in-degree 126**) — **bulk push with small-buffer optimization.**
Stamps a capacity constant (0x100) at +0x20 and zeroes a counter at +0x624. When the requested count exceeds current capacity (+0x620): if < 7 elements it uses **inline storage at +0x630** (small-buffer optimization), otherwise allocates `count×8` bytes (`FUN_144d9c140(4, …)` — alloc class 4), memcpys the existing data, and frees the old heap buffer. Then loops over all `param_3` elements of the source array calling the per-element inserter `FUN_1400d0320(param_1, elem, param_4)`. Pattern = *"grow this 8-byte-element list (inline ≤6, heap beyond) and insert every element."* in=126 → per-frame batch insertion into a growing list (event/entity queue).

**`0x144e587b0`** (size 385, out 8, **in-degree 123**) — **active-entity getter with deep fallback chain.**
No-arg. Fetches a global state object (`FUN_144e6ea20()`); reads its **type byte at +0x30** (values 2 and 3 observed) and an **ID at +0x9c**. When type == 3 it walks a fallback chain: direct ID resolution (`FUN_144e58940`) → secondary resolution (`FUN_144dd7510`) → a boolean gate (`FUN_144da28f0`) that unlocks **four keyed lookups** in the global table `DAT_14a9b3e18` (keys 0xef0c005c, 0xf556f2b6, 0xa0a304fe, 0x18476421), each validated by a predicate (`FUN_144f9fed0`) and a sub-resolution (`FUN_144dd0bd0` on field +0x58). Every returned object must have type byte **== 2** at +0x30 or the result is discarded. Pattern = *"get the current active entity of class 2, trying every fallback source."* The +0x9c ID / +0x30 type layout matches batch 6's per-entity records — this resolves an **active entity of a specific category**. in=123 → per-frame "what is currently active" query.

**`0x144fdb1c0`** (size 668, out 6, **in-degree 123**) — **central-registry slot swap: full acquire/release lifecycle.**
The key function of the central registry `DAT_14abbf370`. No-op when the current value already equals the new one. **Release half** (when old is non-null): reads the ushort slot index, resolves the element via presence bitmap, **unlinks from the embedded doubly-linked list** (prev/next at +8/+10, `0xffff` sentinel), computes slot = offset ÷ stride, **clears the presence bit under LOCK()**, decrements count under LOCK(), **pushes onto the lock-free free list with CAS + ABA counter** (`head = idx | (old << 32)` — identical to batch 7's teardown), and invokes the dtor callback. **Acquire half** (when new is non-null): walks the free-list head in a CAS loop (next-pointer read from each slot, `-2` sentinel for empty), on match sets `head = slot | (epoch << 32)`, increments count under LOCK(), **sets the presence bit under LOCK()**, invokes the ctor callback, then initializes the element (`FUN_1450cb0c0`) with a link to the caller's list position and relinks prev/next. Net effect: *"swap the object this slot points at in the central registry — full teardown of the old (unlink + presence clear + ABA free-list push + dtor) and full construction of the new (free-list pop + presence set + ctor + list insert)."* This is the **acquire/release pair** that complements batch 5's slot-replacement primitive and batch 7's teardown. in=123 → per-frame entity swap/recycle.

**`0x145234970`** (size 263, out 5, **in-degree 123**) — **candidate validation against the global active state.**
Takes a candidate object (`param_1`) plus two mode flags. Resolves it by its **+0x9c ID** through the global subsystem (`FUN_144eb3750`); on miss it falls back to the candidate itself, gated on its **type byte at +0x30**. Two validation modes (selected by param_2/param_3) perform a **double-resolution cross-check**: resolve two related objects and compare a field (+0x5fc or +0x604) against a byte in the other — a *"do these two entities agree on X"* predicate. A final gate (when param_3 == 0) resolves the candidate's own ID and requires flag bit `0x20` at +0x12 to be **clear**. Returns the validated object or 0. Pattern = *"is this candidate still valid/active against the current global state?"* The shared +0x9c/+0x30 layout with `0x144e587b0` makes these a **getter** (find the active one) and a **validator** (check a candidate). in=123 → per-frame validity check.

### Reading of the set (inferred)

Batch 9 completes the **central-registry lifecycle**: `0x144fdb1c0` is the full acquire/release slot swap (free-list pop/push with ABA counters, presence-bit atomics, ctor/dtor callbacks, list relink) — the missing counterpart to batch 5's replacement and batch 7's teardown. The rest add a **priority-fallback resource lookup**, a **bulk-push container grow** with small-buffer optimization, an **active-entity getter** with a four-key fallback chain, and a **candidate validator** that cross-checks related entities. Together with batches 4–8 the per-frame CPU profile is now: resolve (multi-tier) → validate → swap/recycle through the central registry → vector/curve math → event dispatch.

## Batch 10 — reverse slot lookup, subsystem bootstrap, entity identity test, find-by-ID dispatch, dual-source vector selector

**`0x1450e1d80`** (size 153, **in-degree 123**) — **reverse slot lookup in a small handle array.**
param_1 is an array header: signed count at +2, u32 packed handles from +0x44. Scans each entry: sentinel
`0x1ffff` → returns the current index when param_2 == 0 (first empty slot), otherwise skips it. Valid handles are
validated against a sibling-registry table `DAT_14abb6918[5]`: stored tag at `(handle & 0x1ffff) * 4`, bucket-bit
compare (`& 0x7fe0000` against the handle's bits) plus presence-mask check (`~tag & mask == 0`). If valid, computes the
object address `*DAT_14abb6918 + (handle & 0x1ffff) * DAT_14abb6918[1]` and compares it to param_2; on match returns
the slot index. Returns `0xffffffff` when absent. Pattern = *"which slot in this small handle list holds object X"
(or the first empty slot for X == null)* — the inverse of batch 9's active-entity getter, on a **third** table instance
(`DAT_14abb6918`, distinct from `DAT_14abbe7c0` and `DAT_14abbf370`). in=123 → per-frame entity membership test.

**`0x144f413e0`** (size 238, out 3, **in-degree 117**) — **one-shot subsystem bootstrap.**
Body: `FUN_144f414d0(local_148)` fills a 264-byte stack record; then a no-arg global init call `FUN_1400b47e0()`;
then, if the recovered in-stack pointer is non-null, writes 0 through it — clearing an out-param/flag. Most of the
238 bytes are prologue plus record construction. Pattern = *"build a local descriptor, register with the global
subsystem, clear the pending flag."* Inferred: one-shot setup invoked from many sites (in=117) that must run before
the subsystem's use.

**`0x1451ab600`** (size 320, **in-degree 116**) — **entity identity test with positional tolerance.**
Takes two entity references (packed handle at +8 of the field each param points through) and an epsilon float.
Resolves both handles through sibling registry `DAT_14abbe7c0` (same table as batch 9's typed scan: bucket =
handle>>11 & 0x1f, index = handle & 0x1ffff, presence + bucket tag validation). If both resolve to the same object
address (including both invalid → equal): SIMD `|A_i - B_i| < eps` on all four lanes of the first 16 bytes, plus
low-7-bit equality of a flag field at +16 (`(a ^ b) & 0x7f == 0`) and int equality at +48. On pass returns the packed
tag `CONCAT31((field+52)>>8, (A[+52] == B[+52]))` — the encoded-tag return convention (kind byte | id>>8) seen in
earlier batches; otherwise 0. Pattern = *"are these two references the same entity within epsilon, with matching
variant/type?"* Inferred: dedup/coalescing predicate for identical entities.

**`0x145014060`** (size 355, out 5, **in-degree 115**) — **find-by-ID member lookup + virtual dispatch.**
param_1 is a container: u32 count at +4, pointer array at +8. Iterates entries; each entry points to an object whose
first qword is a function pointer (Ghidra devirtualizes three known targets `FUN_1450141d0`); calls it with no args
and breaks when the return equals param_2 — *find member by ID*. If not found (iterator at end) returns 0. Otherwise
takes the found object, reads vtable slot +0x38 (slot 7), devirtualizes against `FUN_14014bdf0` / `FUN_14014bf00` /
`FUN_14014c1a0`, and calls `obj->vtable[7](obj, param_3)`. Pattern = *"container::find(id) → item->handle(data)"* —
two-stage virtual dispatch with the same devirtualization fast-path pattern as batch 8's event dispatch.

**`0x144ec37c0`** (size 243, out 3, **in-degree 114**) — **dual-source vector selector with shared threshold gate.**
Starts from a base value `FUN_144f2b0e0()`; if global source A (`DAT_14ab74ce0`, active-flag byte at +0x24, scalar
`DAT_14ab74cc0` > 0) is valid: fetches a 16-byte value via `FUN_144daf0b0(&DAT_14ab73c40, ...)` and records the
scalar. If source B (`DAT_14ab75d90`, same active-flag layout) is also valid AND A's scalar < B's threshold
`DAT_14ab75d70`: overwrites with B's value — priority to B when A falls below B's bar. Then SIMD validation against
**the same shared vector-math globals as batches 7 and 8** (`DAT_145fc6f70` threshold, `DAT_145fc6f4c` mask): each
lane of `(mask & value) < threshold`; if all pass (low-3-bit check), writes the vector to *param_1, else zeroes it.
Pattern = *"pick between two candidate sources by scalar priority, then gate on the shared validity mask."* Inferred:
selection between two transform/camera-like sources with a common validation layer — the third appearance of the
shared SIMD globals (batches 7, 8, now 10).

### Reading of the set (inferred)

Batch 10 extends the registry family: `0x1450e1d80` is the inverse lookup (object → slot index in a small handle
array), completing the forward/inverse pair with batch 9's getter and introducing a third table instance
(`DAT_14abb6918`). The set adds an entity-identity predicate with positional tolerance (`0x1451ab600`), a two-stage
find-by-ID + virtual-dispatch hub (`0x145014060`), a dual-source vector selector reusing the shared SIMD threshold/mask
globals for the third time (`0x144ec37c0`), and a one-shot bootstrap wrapper (`0x144f413e0`). The per-frame profile is
unchanged: resolve → validate → dispatch, with vector math gated by the same two globals.

## Batch 11 — TLS bitwise validity gate, entity eligibility evaluator, two-mode state transition, per-thread reciprocal LUT, virtual stream reader

**`0x144e8f2f0`** (size 209, out 2, **in-degree 114**) — **TLS-referenced bitwise validity predicate on a float4.**
Fetches a descriptor pointer from `FUN_144e8f3d0()` and checks the dynamic-TLS slot (`__dyn_tls_on_demand_init`
pattern) before reading a global reference float4 through it. Loads the input float4 (*param_2), ANDs each lane
bitwise against the reference, XORs the low qword pair with constant `DAT_14aad4070`, then ORs in
`(and_result ^ _DAT_14aad4060)`; returns true if any bit survives. Pattern = *"does this float4 pass a
bitwise sign/magnitude mask against the thread's reference vector?"* — a value-validity gate (finite/sign-class
test) expressed in raw bits, with per-thread state via MSVC dynamic TLS. in=114 → frequent input validation.

**`0x144edd090`** (size 518, out 12, **in-degree 110**) — **entity eligibility evaluator with hash-set + bitset membership.**
param_1 is an entity record (**ID at +0x9c**, matching the known layout). Chains ID → object (`FUN_144f3a1d0`) →
second-level object (`FUN_144f3a0a0`), reading sub-objects at +0x28 and +0x10. A per-ID flag query
(`FUN_144e238f0`) selects the path: when clear, a type field `*(lVar3+4) == 8` gates an **open-addressed hash-set
walk** over global table `DAT_149fefb00` (mask `DAT_149fefaf8`, probe `(i*8+8)>>3 & mask`) for a fixed key, then a
lookup under constant u32 key `0xa4ca1326` (`FUN_14013dc10`) and a **bit-vector test** into `lVar3+0x18` — *"is this
entity ID in the global registered bitset?"* A related-entity fetch (`FUN_145234a80`) is cross-validated with
**batch 9's candidate validator `0x145234970`** (pass = it resolves back to param_1). Final state: type-field checks
(values 8/4/1) fold into a result byte, two more per-ID queries can force 0, and the return comes from a large
per-entity record (`FUN_144d9f7c0`, field at +0x1e68): `byte at +0x1c ^ 1`, optionally ANDed with param_2 when char
at +0x16 is set. Pattern = *"can this entity do X right now?"* — per-frame eligibility gating (in=110).

**`0x1452cda60`** (size 345, out 4, **in-degree 99**) — **two-mode state transition on a u16 flag word.**
Guard: pointer at +8 non-null and its byte +4 bit 0 clear. Reads the **u16 flag/state word at +0x1e**. Mode A
(param_4==1): sets bits `0x101` (bits 0+8); with param_3 also sets bit 5 (`0x20`) if unset, else increments a
saturating counter at +0x1d (cap 0x7f). Mode B: sets bit 0; with param_3 sets `0x21` and **increments a counter on
param_2 (+0x6c)**, then fires `FUN_144f3cc90(param_2)` when param_2's byte +0x46 has neither of bits 1–2 set and its
int +0x68 is 0. Both modes: if param_2 is present, the "active" bits (`& 0xc`) are not state 8, `*(param_2+0x48)`
is non-null, and a per-ID check passes → **`FUN_1404cba90(param_1, param_2)`** pairs the two objects. Returns 1
immediately when active bits == 8 (terminal), else bit 1 of the flag word. Pattern = *"activate/advance this
component in one of two modes, keep a counter on its partner, and associate them."* in=99 → frequent per-frame
state transitions.

**`0x1453e9f50`** (size 166, **in-degree 97**) — **one-shot per-thread reciprocal/rounding LUT build.**
MSVC thread-local init (`_Init_thread_header`, counter `DAT_1498c13c0`). On first call per thread: takes global
float `DAT_14615a290`, `vrcpps` (hardware reciprocal), applies a **polynomial Newton-style refinement**
`((-(r*C) + K) * r + r) * D` with constants `DAT_14615a290`/`DAT_145fc6ed8`/`_DAT_146164aa0..c`, rounds to integer
(`vroundps`), then assembles a 16-byte TLS record: refined values, one inserted float (`DAT_14616c9a0` at +8 via
`vinsertps`), and the four rounded reciprocals packed as ints (`vpackssdw`). Stored to `_DAT_1498c13b0`. Pattern =
*"lazily precompute refined reciprocal + integer-rounded forms of a global constant, cached per thread."* Math
setup for fast division/quantization; in=97 → many consumers read the TLS record after this init.

**`0x1451d2260`** (size 418, out 2, **in-degree 96**) — **virtual-backed stream reader with window wraparound.**
param_1 is a stream object: u32 read offset at +4, u32 end/available at +0x24, data base pointer at [2], total
consumed counter at [3], chunk size at [5], vtable at [0]. Fast path: if the request fits in `[offset, end)` copy it
(specialized 4-byte and 2-byte copies, else `memcpy`), advance the offset, return. Slow path (wraparound): drain the
remaining window, reset the offset to end, add the drained amount to total consumed, then **refill through vtable
slot +0x50** — either a no-destination refill `(obj, [1], base)` that returns a new end, or a direct read
`(obj, [1], dst, remaining)` into the caller's buffer. Returns -1 on source failure. Pattern = *"read up to N bytes
from an internal window over a pluggable virtual source, handling wraparound by drain + refill."* Core buffered
data-ingestion path (in=96).

### Reading of the set (inferred)

Batch 11 adds the **streaming layer** (`0x1451d2260` — windowed reader over a virtual source, the shape any asset
loader sits on), an **entity eligibility evaluator** that reuses batch 9's validator and adds a global hash-set +
bitset membership test (`0x144edd090`), a **two-mode component state machine** with partner counters and object
pairing (`0x1452cda60`), a **per-thread math LUT** built once via TLS init (`0x1453e9f50`), and a **bitwise
float-validity gate** against thread-referenced masks (`0x144e8f2f0`). The profile extends to: resolve → validate →
state transition → stream read, with the same entity-ID-at-+0x9c convention holding across batches.

## Batch 12 — slot state sync with dirty flags, TLS current-entity setter, handle fetch with fallback, transform matrix build, view matrix update

**`0x1454793f0`** (size 678, out 1, **in-degree 96**) — **per-slot state sync into an entity record with a dirty-flag word.**
Computes an index from param_1's table: u32 array at +0xc68 indexed by param_3, 9-bit field (bits
15–23) extracted, plus param_4. Compares the cached pointer at `param_2+0x12328` against the new one from a second
array (+0xc78); on change, if the old was null sets flag `0x700001f0ff`, else compares **four sub-pointers**
(+0x30/+0x38/+0x40/+0x48, each paired with a char at +0x50..+0x53) and ORs in per-slot codes `0x1011`/`0x2022`/
`0x4044`/`0x8088` (each duplicated across two bytes of the flag word) plus `0x10000`. Stores the new pointer and ORs
the codes into the **dirty-flag word at +0x12520**. Then walks a 24-byte record array (+0xc70, stride 0x18): its byte
at +10 is a **field-presence mask** (bits 0–3) gating four scalar copies — char → +0x1236c (flag bit 0x80000),
u8→s16 → +0x1236e (bit 0x4000), u8→u32 → +0x12368 (bit 0x800000), u8→s16 → +0x12378 (byte +0x12522 |= 0x20) —
each saving the **old value** into a previous-state area (+0x12748..+0x12758). Pattern = *"diff this slot's state
into the record: new vs old values plus per-field dirty bits."* The +0x12328/+0x12520 layout matches the entity
record type used by `0x145003f30` below — a property/animation state block. in=96 → per-frame slot sync.

**`0x145003f30`** (size 401, out 5, **in-degree 94**) — **TLS current-entity setter with change detection.**
Reads the thread-local pointer at `TLS+0x12b8`, saves the old value, writes param_1 → *set this thread's current
object* (returns the previous). If non-null: copies byte +0x6cc into TLS +0x10d8; when param_2 is set, runs
`FUN_144fa2c70(param_1)` and — if global `DAT_148fdc508` is live — three setup passes (`FUN_1450040d0`,
`FUN_145004200`, `FUN_1450050d0`). Then compares param_1's 24 bytes at +0x718..+0x730 (two SIMD XORs) against the
record at `TLS+0x12a8` (+0x12338..+0x12350); on difference copies them over and sets/clears **bit 26** of that
record's flag word at +0x12520 — the same record layout as `0x1454793f0`. Pattern = *"switch this thread's active
entity, run its setup, mark its cached state block dirty if identity fields changed."* in=94 → frequent per-thread
context switching.

**`0x1452fe1d0`** (size 157, out 2, **in-degree 94**) — **valid-handle fetch with local fallback copy.**
Reads the packed handle at +0x1f0 and validates it through sibling registry `DAT_14abbe7c0` (same table as
batches 9/10: bucket = handle>>11 & 0x1f, index = handle & 0x1ffff, presence-mask + base checks). If invalid —
sentinel, empty bucket, tag mismatch, **or byte at +0x142 bit 2 set** — copies the local 16-byte value from
+0x210/+0x218 into *param_2. If valid: calls `FUN_144dc3790()` to fill param_2 from the resolved object (Ghidra
dropped the argument). Pattern = *"give me this entity's 16-byte value (vector); use its live registry entry, else
the locally cached copy."* in=94 → per-frame transform/vector fetch with graceful fallback.

**`0x145026220`** (size 675, out 2, **in-degree 92**) — **transform matrix construction for an indexed slot.**
param_1 is a container: base pointer array at [0], count at +0x3b, 48-byte records. For param_2 == -1 it uses the
record at index = count (a *current* slot); otherwise reads a **s16 index** from a short table and — on -1 — lazily
resolves via `FUN_144da5ae0`. From the selected record it gathers three float pairs (basis vectors) plus a scale/offset
pair, then builds the matrix in SIMD: `vshufps` permutations and **cross-product components**
(`-(w*B) + A*C` patterns) with constant `DAT_145fc6ed8` (= 1.0, the same constant as batch 11's LUT) — an
orthonormal-basis construction. Output: four 16-byte rows into param_3 (row 3 = the raw basis pair). If a second
table (`param_1[1]`) is present, a per-axis vector (+4..+12) is **biased by +1.0** and multiplied through the rows
(per-axis scale), with further shuffles applying a translation from `*pfVar2`. Pattern = *"build this slot's world
transform: rotation from basis vectors via cross product, then scale (with +1 bias) and translation."* in=92 →
per-frame per-entity transform construction — the CPU core of the render pipeline.

**`0x144e3d5c0`** (size 884, out 2, **in-degree 91**) — **view/projection matrix rebuild with fan-out copies and entity notification.**
param_1 is a large matrix object: primary rows at +0x0..+0x30, derived rows at +0x51*16..+0x54*16, cached copies at
+0x24..+0x27 / +0x34..+0x37 / +0x10..+0x13. From source vector param_2 (four floats) and constants `DAT_146159c90`
(two scale floats) + 1.0, it rebuilds the primary rows in SIMD — including a **float-bit decomposition**
(`vpunpckhwd` + `vpsrad 0x10` + `vcvtdq2ps`: upper-16-bits-as-int of float lanes). Four more rows at +0x51..+0x54 are
computed as **linear combinations** of the primary rows using coefficients read from existing entries (+0x5c..+0x5f)
— dependent-row derivation (view → projection shape). Rows are then fanned out into the cached copy areas; param_3 == 0
adds one more copy set. Finally a TLS check: **if `*(TLS+0x12b8) == param_1`** — this matrix is the thread's current
one (same slot as `0x145003f30`) — it notifies the bound record at `TLS+0x12a8` via one of two thunks
(`thunk_FUN_144e3d960` with three args when byte `TLS+0x972 == 1`, else `thunk_FUN_144e3db30`), and a consistency check
on counter fields at +0x6c*16 can trigger `FUN_144fa3ae0(param_1)` (rebuild). Pattern = *"recompute the thread's
current view/projection matrix from its source vector, derive dependent rows, update all cached copies, and tell the
bound entity record."* in=91 → per-frame camera/view update.

### Reading of the set (inferred)

Batch 12 lands squarely on the **rendering CPU core**: `0x145026220` builds per-slot world transforms (basis +
cross product + scale/translate) and `0x144e3d5c0` rebuilds the thread's current view/projection matrix with
fan-out copies — and both are tied to the same TLS *current object* slot (`TLS+0x12b8`) whose bound record
(`TLS+0x12a8`, layout +0x12328/+0x12520) is exactly what `0x1454793f0` diffs and `0x145003f30` switches. The set
therefore maps the per-frame camera/transform pipeline: switch current entity → sync slot state with dirty flags →
build transforms → update view matrix → notify. `0x1452fe1d0` adds the registry-backed value fetch with local
fallback that feeds it.

## Batch 13 (in-degree 90 → 82)

**`0x144ec0a70`** (size 386, out 2, **in-degree 90**) — **quaternion→matrix transform builder.**
Reads a 0x30-byte record from an array of stride 0x30 based on `*param_1`: when param_2 == -1 it uses entry #count
(the u32 at +0x1ec) directly, otherwise it first reads an s16 slot selector from a parallel table
(`base+0x30+count*0x60+param_2*2`) and falls back to `FUN_144da5ae0` when that is -1. Each record holds a float4 at
+0x30 (quaternion-like V=(x,y,z,w)), two scale floats, and a translation pair. The body expands V into a 4×4 via
SIMD: the diagonal terms are exactly of the form `1−2(y²+z²)`, `1−2(x²+z²)`, `1−2(x²+y²)` (using constant
DAT_145fc6ed8 = 1.0f from batches 11/12) and the off-diagonals are of the form `2(xy±zw)`, `2(yz±xw)`,
`2(xz±yw)` — an unmistakable quaternion→rotation-matrix conversion, with per-axis scale multiplied into each row
and translation inserted in the final column. Pattern = *"build a rigid-body transform matrix (quaternion +
non-uniform scale + translation) for slot N."* in=90 → core per-entity transform construction; complements batch 12's
`0x145026220` (basis-vector form).

**`0x1450975b0`** (size 198, out 9, **in-degree 85**) — **entity-scoped resource/handle resolver.**
First tries the global context: `FUN_145097680()` → if its +0 is active, fetches the object at +0x10 via
`FUN_1401d89d0` and resolves by **entity ID at +0x9c** (the confirmed entity-ID offset from batches 6/9/11) through
`FUN_144eaa5a0`. Fallback: the param object's own field — gated on a predicate (`FUN_1450976b0`) and two flag bytes
(&8 at +0x12 / +0x9e) of an associated record fetched by the same entity ID, then reads u64 from +0x20 (or via the
context object's +0x10→+0x20 when byte +0x351 bit 7 is set). The result passes through `FUN_144ef66b0` →
`FUN_145097710` before returning. Pattern = *"give me this entity's current value for a property, preferring the
global active context; post-process the handle."* in=85 → widely used getter.

**`0x144eae720`** (size 172, out 4, **in-degree 85**) — **registry-handle validation + object fetch.**
Validates the packed handle at +0x10 against sibling registry `DAT_14abbe7c0` (the 32-bucket table from batch 5):
rejects sentinel index 0x1ffff; requires a non-null bucket, the per-slot u32's presence tag (bits [20:11]) matching
the handle's 10-bit tag, and the slot bit set in the bucket's presence mask. On success dispatches to `FUN_144eae970`
(main fetch) or `FUN_144eae7e0` (alternate source) depending on a global flag (`FUN_144eae7d0`). Pattern = *"is this
packed handle still alive? If so, give me the object."* in=85 → read-side twin of batch 9's acquire/release swap and
batch 12's `0x1452fe1d0`.

**`0x14517acd0`** (size 917, out 1, **in-degree 83**) — **per-thread entity-record sync / dirty-flag diff.**
param_3 is the bound TLS record from batch 12 (cached pointer at +0x12328, dirty word at +0x12520). It updates three
caches against a new object param_4: (1) the current-object cache at +0x12330 — on change it clears/sets fixed bit
sets (`& 0xfffffff37f46ffff` when both caches agree; `|0x480b90000` on unbind, `|0x800000000` otherwise); (2) the
sub-pointer cache at +0x12328 — diffs four double-dereferenced sub-pointers at object offsets +0x30/+0x38/+0x40/+0x48
against adjacent flag bytes +0x50..+0x53, producing exactly the same change-mask codes as batch 12's `0x1454793f0`
(0x1011/0x2022/0x4044/0x8088), plus |0x10000, or the full-dirty mask 0x700001f0ff when the cache was empty; (3) the
state byte at object +0x1e against cache +0x1237d (the same field batch 12's `0x1452cda60` transitions), setting
dirty bit 18 conditionally on a second cached byte. Finally it indexes a table of packed u32s (param_1, selected by
byte param_5) → extracts bits [26:18] + offset param_6 → slot into a 0x18-stride array (param_2), caches the result at
+0x12748, and — when entry flag bit 3 is set — diffs entry byte +9 against cache +0x12368 (dirty bit 25, old value
saved to +0x12758). Pattern = *"diff a new object into this thread's bound entity record, marking exactly which
sub-fields changed."* in=83 → write-side twin of `0x1454793f0`; the core of per-frame entity-state propagation.

**`0x1452dfc40`** (size 324, out 6, **in-degree 82**) — **central-registry slot allocation + pairing.**
The acquire side of `DAT_14abbf370`'s lifecycle: locks the registry (`FUN_140004b40` on DAT_14abbf350, 0x20 bytes
before the table), releases any previously held slot via teardown `FUN_1452dfd90`, stores the new handle in the owner
object. For a non-null handle: CAS loop on the ABA counter (plVar4[4], batch 9's scheme — per-slot counter at
head+stride*index, preserving the global upper half), bumps live count [2], sets the presence-bitmap bit
([5]+(idx>>3)); if the free list is empty (*plVar4==0) it calls vtable slot 3 (growth path) and bails; otherwise it
initializes the slot with batch 5's ctor `FUN_14004c030` + element init `FUN_1450cb0c0`. Then **pairing**: reads a u16
partner ID from handle+8, and if not 0xffff locates the partner's slot via the presence bitmap and writes my slot index
into the partner's +8 (bidirectional link); finally stores my own slot index in my handle's +8. Pattern = *"allocate a
live registry slot for this object, ABA-safely pop from the free list, and pair it bidirectionally with its
partner."* in=82 → core "bind an object to the world" operation; completes the registry lifecycle map (batch 5
replacement / batch 7 teardown / batch 9 swap / **this: allocation**).

### Reading of the set (inferred)

Batch 13 closes two loops. The transform story is now complete on both sides: `0x144ec0a70` builds per-entity
rigid-body matrices from quaternion+scale+translation records (the SIMD expansion is textbook quaternion→matrix),
sitting alongside batch 12's basis-vector builder and view-matrix updater — the full per-frame CPU transform pipeline
is mapped. The registry story gains its missing piece: `0x1452dfc40` is the allocator for `DAT_14abbf370`, using
carry-over of exactly the ABA counter, presence bitmap, ctor, and element-init functions documented in batches 5/7/9 —
plus a bidirectional slot-pairing scheme (u16 at handle+8) not seen before. The remaining three are the plumbing that
feeds them: an entity-scoped property resolver (`0x1450975b0`, third confirmation of the +0x9c entity-ID offset), a
packed-handle liveness gate (`0x144eae720`), and the dirty-flag diff engine (`0x14517acd0`) that writes into batch 12's
bound TLS record using the same 0x1011/0x2022/0x4044/0x8088 sub-pointer codes. None of this is UMA-specific — it is
the native CPU reference profile any port must keep correct.

## Batch 14 (in-degree 81 → 77)

**`0x1451d17a0`** (size 790, out 2, **in-degree 81**) — **per-thread state-block initializer (~1.8 KB record).**
Fills the output buffer with a repeating 64-byte constant block ×29 (matrix-row pattern: [1.0f, DAT_146159bc0, 0],
[_DAT_14614f7f0/_DAT_14614f7f8], [_DAT_145fc6ee0/_UNK_145fc6ee8]); a vrcpps+vroundps+pack-derived packed constant
(float/int dual representation) inserted via vinsertps; 128 bytes zeroed at +0x66*16; sentinel u64=-1/+0 pair at
param_1[0x6c]; u16=0x100 marker; broadcast of DAT_145fc6ed8 (1.0f, the shared SIMD constant from batches 11–13);
then — if `*(TLS+0x12a8) != 0` — runs a second init pass `FUN_1451d1ac0`, the same TLS bound-record slot as batch 12.
Pattern = *"initialize a ~1.8 KB per-thread/per-entity state block with identity-matrix rows and sentinel handles;
if this thread already has a bound entity record, run the second-pass init."* in=81 → frequently allocated
per-thread/per-entity state records; the backing store that batch 13's dirty-diff engine (`0x14517acd0`) writes into.

**`0x145162240`** (size 284, out 1, **in-degree 79**) — **three-list virtual priority search.**
The container holds three arrays (+0x10/count +0xc, +0x20/+0x1c, +0x30/+0x2c); it iterates each list in order,
calling vtable slot 1 on every element, and stops — returning the element pointer — when the query returns magic
constant **0x6bb7d1b6**. Pattern = *"find the first object across three priority-ordered lists whose predicate
returns the selection code 0x6bb7d1b6."* in=79 → widely used top-candidate/owner selection; 0x6bb7d1b6 is a
distinctive "selected as winner" signature for grepping call sites.

**`0x145072460`** (size 4370, out 31, **in-degree 78**) — **entity→snapshot record builder.**
The largest function in this ranking so far. Materializes a ~440-byte virtual "snapshot" of a live entity into
param_2: copies the vtable pair (the destination is itself a virtual object — proxy pattern), resolves packed handles
against sibling registry `DAT_14abbe7c0` and **repacks them** (index from slot address/stride, bucket byte at obj+0x30,
presence tag bits [20:11] — confirming the handle layout from batches 5/9/13), performs a LOCK()-guarded
**refcounted pointer transfer** (decrement old via vtable slot 1, destroy at slot +0x10 when it reaches 0; increment
new at +8), runs ~14 **virtual predicate queries with devirtualized fast paths** (vtable slots +0x48/+0x78/+0x80/
+0x90/+0x98/+0x140/+0x148/+0x2d0/+0x348/+0x398/+0x3a0/+0x3b0/+0x3b8/+0x408/+0x410/+0x490/+0x498) each setting a
flag byte/bit in the +0x1b1..+0x1ba region, type-switches sub-builders on `(int)param_1[5]` (values 3/4/5/6 select
different data paths — a **kind discriminator**), does SIMD vector sign-checks via vcmpps/vmovmskps, checks global
config vs DAT_14a9b3e18 (+0x1ad8/+0x1adc), and writes a u32 "mode" field at param_2+0x38 taking values 2–0x13.
Pattern = *"materialize a live entity into a ~440-byte virtual snapshot record (proxy carrying the source's vtable):
repack its registry handles, transfer refcounts under lock, and stamp ~14 capability flags."* in=78 → the per-frame
entity-state snapshot that feeds render/physics/AI consumers.

**`0x144f3ef00`** (size 200, out 3, **in-degree 78**) — **query-result record init by entity ID.**
Field 0 = `FUN_144f3f020(*(u32*)(param_2+0x9c))` (**fourth confirmation of the +0x9c entity-ID offset**), field 1
from `FUN_144f3efd0`, field 2 from the thread record at TLS+0x1448 (or 0), then sentinels (0, −1,
0x7fffffffff = max-index). Pattern = *"initialize a query-result record keyed by entity ID, with a per-thread context
field and a max-index sentinel."* in=78 → frequent query setup.

**`0x145290d80`** (size 230, out 2, **in-degree 77**) — **second registry allocator (`DAT_148fe1088`).**
Structurally identical to batch 13's `0x1452dfc40`: ABA CAS on [4], sentinel 0x1fffe (vs 0x1ffff in the sibling
table), live count at [2], presence bits OR'd from the bucket mask at [6], vtable-slot-3 growth path when the free
list is empty — and it uses **the same ctor `FUN_14004c030`**, confirming both tables are instances of one registry
class. Differences: slots store the object pointer directly (`*slot = param_2`, previous owner saved at slot+8, owner
handle updated), and it calls vtable slot 1 on the object to get a type index; if < 0x3e (62) it sets bit (idx>>5)
in a **62-bit category bitmap** at owner+8. Pattern = *"allocate a live slot in the second registry instance,
storing object pointers directly and tracking a per-owner 62-category bitmap."* in=77 → likely the entity/world-object
registry, vs batch 13's more generic handle registry.

### Reading of the set (inferred)

Batch 14 maps the **entity snapshot/proxy layer**: how live entities get materialized into per-frame records
(`0x145072460`, the largest function in this ranking — a ~440-byte virtual proxy with repacked handles, locked
refcount transfer, and ~14 capability flags), the state blocks that back them (`0x1451d17a0`, tied to batch 12's
TLS+0x12a8 bound record), priority selection among candidates (`0x145162240`'s 0x6bb7d1b6 magic code), and a
**second registry instance** (`DAT_148fe1088`) sharing the class — same ctor, ABA scheme, and presence bitmap — with
the central `DAT_14abbf370`. The +0x9c entity-ID offset is now confirmed four times. None of this is UMA-specific;
it is the native CPU reference profile any port must keep correct.

## Batch 15 (in-degree 76 → 75)

**`0x144f412b0`** (size 296, out 1, **in-degree 76**) — **SIMD vector-pair transform through a 3×4 matrix.**
The output is two float4s (`*param_2`, `param_2[1]`), first initialized by broadcasting constants
DAT_145fc6f50/DAT_145fc6f54 (safe fallback when the sub-object at param_1+0x20 is null). Otherwise: two float4s are
copied from that sub-object (+0x30/+0x38, +0x40/+0x48) and decomposed into midpoint = (a+b)·DAT_145fc6edc and
half-diff = (b−a)·DAT_145fc6edc — the constant sits adjacent to batch 13's 1.0f pool entry and the algebra requires
0.5f (inferred). A 3×4 float matrix is read from param_1+0x40..+0x6c (three rows of four), a packed-s16 offset quad is
extracted from the record at +0x70 via vpunpckhwd+vpsrad(16)+vcvtdq2ps and scaled by DAT_146159c90, and the base result
is `M·midpoint + scaled_offset + translation`. A second term applies the shared SIMD mask constant DAT_145fc6f4c
(batches 7/8/10) as `(float)((uint)f & mask)` — a ±0.0 sign extraction — to sign-weighted half-diff components, and the
final outputs are `base − sign_term` / `base + sign_term`. Pattern = *"transform a vector pair (held in
midpoint/half-extent form) through a 3×4 matrix with fixed-point offset, writing both results."* in=76 → per-frame
position/extent-pair transform; complements the batch 12/13 transform builders. (Note: Ghidra reads the same 16 bytes at
+0x70 both as a float4 translation and as packed s16s — possibly an aliasing of two adjacent fields.)

**`0x14517a290`** (size 432, out 3, **in-degree 76**) — **ring-buffer slot allocator with cursor advance.**
The state block lives at param_1+0x12698..+0x126dc. Fast path: when a buffer is allocated (+0x126b0) and the cached
stride (+0x126d8) equals the requested stride (param_3), it advances the index (+0x126dc) by param_2 against capacity
(+0x126a0) and returns `buffer + stride·old_index`. It maintains a **32-bit arena-offset remap**: low 32 bits of
(buffer − _DAT_1475df1b8) + DAT_1475df138, stored at +0x126d0. Dirty bookkeeping: when the cached block pointer
(+0x12420) or cached stride (+0x12538) changes it updates them and sets bit 0x20 in byte **+0x12523 — adjacent to batch
12's dirty word at +0x12520** — plus writes 1 to +0x12530. Slow path: total bytes = stride·count, rounded up to whole
elements of a **0x1000 (4 KB) minimum granularity**; allocates via `FUN_14517a440`, frees the old buffer via
`FUN_144da9f50`, and stores stride & 0xfff into the low 12 bits of u16 +0x126a4 (upper nibble preserved). Pattern =
*"allocate/advance a per-object ring buffer of fixed-stride slots (4 KB minimum), returning the current slot and
maintaining the arena-offset remap."* in=76 → frequent per-frame scratch/ring allocation; the +0x12xxx offset family
matches batch 12's TLS-bound record region.

**`0x1453c08a0`** (size 234, out 6, **in-degree 76**) — **memoized per-thread hash lookup with two-level cache.**
param_1 is a small cache record: result pointer at +0, cached hash at +8, cached slot value at +0xc. The fast path
hashes the key's low 32 bits (`FUN_144e66270`); when the cached hash matches and is non-zero it validates against a
global table `DAT_14ab7f610` indexed by a per-thread slot (TLS record from `FUN_144ddb100(1)`, slot at +0xac), and on
mismatch invalidates (*param_1 = 0, +0xc = 0xffffffff). The slow path derives the full key from both 32-bit halves via
`FUN_145213fe0` → `FUN_145213ee0`, looks up/inserts in a per-thread table via `FUN_144dd3550(tls_record, derived_key,
0x31)`, and caches the result pointer plus the slot index. Returns a packed u32: low byte = found flag, upper bits from
a key fragment (CONCAT71). Pattern = *"resolve a 64-bit key to an object through a per-thread hash table, with a
per-call-site two-level cache (hash + global slot validation)."* in=76 → widely used cached key→object resolution.

**`0x145478e80`** (size 246, out 6, **in-degree 76**) — **entity→component resolver with fallback chain.**
Starts from the entity's ID at **+0x9c (fifth confirmation of the offset)** and fetches a related record via
`FUN_144dd7540`. Flag-gated chain on that record: bit 0x800 at +0x10 → sub-object from +0x8e8 replaces the entity;
bit 0x20 → alternate object from +0x898 (else the entity itself). When param_2 is set, it re-resolves by that
object's own +0x9c ID through a predicate (`FUN_144dd11b0`) and `FUN_144de6230`, accepting the result only if its
type byte at **+0x30 (batch 6's entity-record type offset)** satisfies `(0x1c >> (type & 0x1f)) & 1` — i.e. type ∈ {2,3}.
When param_3 == 1 and the resolution changed the object, a final stage fetches via `FUN_144e63d10`; if byte +0xb79
bit 3 is set it returns `FUN_1450021b0(*(record+0x688))`. Pattern = *"resolve an entity to its active component /
representation, walking a flag-gated fallback chain (sub-object → alternate → type-set {2,3} override → final
indirection)."* in=76 → core "give me this entity's current representation" getter.

**`0x144fb42c0`** (size 283, out 6, **in-degree 75**) — **record-chain walk with validation and fallback builder.**
lVar6 = *param_1 walks a chain of records: if the request context is incomplete (*param_2 == 0, param_2[3] == 0,
or param_2[4] == 0) or the record's +8 field equals sentinel **−0x7bae06b1**, it simply advances to the next record
(lVar6 += 0x14). Otherwise it gathers context — `FUN_14502fdc0(param_2)`, a double-deref through param_2[5],
`FUN_14502fd00(param_2[4])` — reads the record's state code (+0xc) and field +0x24, runs `FUN_14502fd80` with a third
argument taken from 0 or from `*(u32*)(*plVar4+0x10+4)` (plus a mismatch check bVar8 on plVar4's first two ints), and
on failure (`cVar3 == 0 && state != 1 && !mismatch`, or `FUN_144fb4770` returning 0) builds a fallback via
`FUN_144fb43e0(*param_1, param_2[1], uVar5)` where uVar5 comes from plVar4's +0x10. Pattern = *"walk a chain of
records (sentinel −0x7bae06b1), validate the candidate against the request context, and build a fallback on failure."*
in=75 → frequent resource/record resolution with validation.

### Reading of the set (inferred)

Batch 15 is almost entirely **resolver plumbing**: a memoized per-thread key→object lookup (`0x1453c08a0`), an
entity-representation resolver with a flag-gated fallback chain (`0x145478e80` — fifth confirmation of the +0x9c
ID offset and third use of the +0x30 type byte), and a record-chain walk with validation (`0x144fb42c0`). The other
two are per-frame workhorses: a SIMD pair transform in midpoint/half-extent form (`0x144f412b0`) and a ring-buffer
slot allocator (`0x14517a290`) that sets bit 0x20 in the same dirty-byte family as batch 12's +0x12520 word — further
tying the +0x12xxx offset cluster to one large per-entity state structure. None of it is UMA-specific; it is native
CPU reference behavior any port must keep correct.

## Batch 16 (in-degree 74 → 70)

**`0x1452445a0`** (size 245, out 1, **in-degree 74**) — **SIMD normalize with threshold fallback + NR-refined rsqrt.**
The input float4 sits at param_2[0]; it is shuffled into (y,z,x,w) and (z,x,y,w) forms, then a transformed
vector is built from the constant set _DAT_14615bd00..c (one lane = y·a + x·1.0f, the others single-component ×
const). The result is squared, its w-lane zeroed (vblendps mask 8), and horizontally summed (vhaddps×2) to a
squared length; **if that length < threshold DAT_146159ec4 it recomputes the transform with an alternate constant
set _DAT_14615af60..c** — a degenerate-case fallback projection. Normalization is then sign-XOR'd via
DAT_145fc6f10, run through `vrsqrtps`, and refined by one Newton-Raphson step with coefficient DAT_145fc6f08
(classic rsqrt NR: `(f²·len·c − c)·f + f`), zeroed for non-positive lengths via vcmpps/vmovmskps. The output record
is 3×float4: [0] the normalized transformed vector, [1] the original input, [2] a bilinear derived combination.
Pattern = *"normalize a float4 (with a degenerate-case fallback projection) using an rsqrt + one NR refinement,
emitting the unit vector, the source, and a derived term."* in=74 → per-frame vector normalization on a hot path.

**`0x145464ab0`** (size 205, out 2, **in-degree 73**) — **linked-list scan for first flagged node + index→address resolve.**
param_1 is the output record; the list head is at param_1+0x18 with a next-pointer at node+0x20. Mode A (byte
param_1+0x10 == 1): walk until a node whose flag byte **+0x8b != 0 AND char +0x4c != 1**. Mode B: skip leading nodes
with +0x8b == 0 and stop at the first flagged one. On selection it stores the flag byte → param_1+0xc, the node
pointer → param_1+0x30, and computes `param_1+0x38 = (u16)(node+0x70) × *(int*)(ctx+0x14) + *(ctx+8)` where ctx =
`FUN_145165400()` — a global stride-table context performing an index→address conversion. Pattern = *"scan a
linked list for the first active/flagged node and resolve its packed index to an address through a global
stride table."* in=73 → frequent "find the current flagged entry" scan.

**`0x1454d6430`** (size 342, out 6, **in-degree 73**) — **central-registry SLOT REPLACEMENT (rebind).**
The replacement sibling of batch 13's allocator `0x1452dfc40`: it is a no-op if *param_1 == param_2; otherwise it
locks the registry (`FUN_140004b40` on DAT_14abbf350), **releases the old handle via teardown `FUN_1452dfd90`** (the
one step batch 13's allocator lacks), stores the new handle, and runs the ABA CAS loop on DAT_14abbf370[4]
(sentinel −2) with live count [2]+1, presence-bitmap set at [5], and a vtable-slot-3 growth path when the free list
is empty. It initializes the slot with the shared ctor `FUN_14004c030` + element init `FUN_1450cb0c0(slot, param_1,
partner_u16)` and performs **bidirectional pairing via the u16 at handle+8** (the same scheme as batch 13), then
unlocks. Pattern = *"rebind an object's live registry slot to a new handle: tear down the old one, ABA-safely take
a fresh slot, and re-pair it bidirectionally."* in=73 → core "rebind object to world" operation.

**`0x14587b740`** (size 247, out 5, **in-degree 72**) — **registry slot FREE + pair unlinking.**
Locks the registry; takes a packed u16 slot index (param_2 & 0xffff), validates its presence bit in the
DAT_14abbf370[5] bitmap, and locates the slot. It reads the partner u16 at slot+8: if != 0xffff and the partner is
live it **writes my +0xa value into the partner's +0xa** (unlinking the pair from the other side); then, if that
+0xa value is itself a live partner index, it writes back the old +8 value (restoring the partner link). It calls
`FUN_145515410` (free-list push — batch 7's teardown family) and, when plVar4[3] != 0, the dtor `FUN_140189080`
(batch 7's documented registry dtor), then unlocks. Pattern = *"free a live registry slot: unlink its bidirectional
partner from both sides, push it back to the free list, and run the element dtor."* in=72 → the release side that
completes the registry lifecycle (alloc b13 / replace b16 / **free+unlink here**).

**`0x144fa06b0`** (size 1483, out 12, **in-degree 70**) — **world-position resolver via packed handle + type switch.**
The largest function in this batch. It validates a packed handle from `*(param_1[2]+8)` against sibling registry
`DAT_14abbe7c0`: rejects sentinel index 0x1ffff; bucket = handle>>11 & 0x1f; requires a non-null bucket, presence
tag bits [20:11] matching handle>>16, and the slot bit set in the bucket mask. It then **switches on
`(int)*param_1[1] << 0x19 >> 0x19`** (a sign-extended small type code): case 0 fetches two pointers from object
+0x58/+0x60 and transforms via `FUN_144dc3790`; case 1 does the same plus a **full 4×4 matrix multiply** of the input
float4 against rows at object +0x20..+0x6c; cases 2/4 are a plain copy of the input float4 (identity); case 3 is the
complex path — if object byte **+0x30 == 3** it tries `thunk_FUN_144fa1030(entity-ID at obj+0x9c)` →
`FUN_1403e2d30`/`FUN_1403e2be0` (with an all-positive-input fast path via a vcmpps/vmovmskps `(~mask & 7) == 0`
check, else it builds a local matrix and multiplies); otherwise virtual dispatch: calls the vtable slot at +0xa8
(devirtualized fast path for FUN_144e258a0), then a `FUN_14014b540` lookup, falling back to vtable slot **+0x290**,
then `FUN_14002cac0`/`FUN_140047dc0`, or the `FUN_1400746e0` → `FUN_144fb4f10` / **`FUN_145026220`** (batch 12's
transform builder) path. Returns a packed u32 {found:1, data:7+}. Pattern = *"given a validated registry handle and
a type code, resolve an object's world position/transform — identity copy, rigid transform, full matrix multiply,
or a virtual/entity-ID dispatch."* in=70 → the per-frame "give me this object's world position/transform"
dispatcher; ties together handle validation, the +0x9c entity ID, the +0x30 type byte, and batch 12's transform
builder.

### Reading of the set (inferred)

Batch 16 completes two maps. The **registry lifecycle is now closed**: allocation (`0x1452dfc40`, b13), replacement/
rebind (`0x1454d6430`), and free+unlink (`0x14587b740`) all operate on `DAT_14abbf370` with the same ABA counter,
presence bitmap, shared ctor `FUN_14004c030`, element init/teardown family, and bidirectional u16 pairing — a
complete alloc→rebind→free cycle for "objects bound to the world." The other two are per-frame workhorses: a SIMD
normalize with a degenerate-case fallback (`0x1452445a0`) and a linked-list flagged-node scan with index→address
resolution (`0x145464ab0`). The standout is `0x144fa06b0`, the **world-position dispatcher** — it is where handle
validation, the +0x9c entity ID (sixth confirmation), the +0x30 type byte, and batch 12's transform builder all meet,
and its type switch (identity / rigid / full-matrix / virtual) is the single per-frame "where is this object" entry
point. None of it is UMA-specific; it is native CPU reference behavior any port must keep correct.

## Method note

Ranked by in-degree among functions not yet documented (size ≥ 150 to skip thunks), from `focus_all.tsv`. The keyword
score column is empty for all of these (`-`) — confirming they are literal-free and only discoverable by degree. Next
candidates in the same ranking: `0x144e6b090` (size 164, out 3, **in 69**), `0x14551dd20` (size 2613,
out 9, in 69), `0x1453c7f30` (size 174, out 2, in 68), `0x14541e760` (size 157, out 1, in 67),
`0x144da5ae0` (size 1258, out 1, in 66).
