# Memory utilization: what the decompile says we can stop doing

**Date:** 2026-12-06. **Status: Finding 1 is IMPLEMENTED and built** (`patches/xmem-write-watch-predicate.patch`); awaiting a measured run. **Method:** census of every `XMemVirtualAlloc` call site in
the completed decompile (364,127 functions, 100% of `.text`), with the flag
words decoded against leonida's own constants in
`leonida-hle/src/modules/xmem.rs`. No runs; pure analysis.

## Why this is the right place to look

Measured frame budget
([smoothness-findings-20261204.md](smoothness-findings-20261204.md)): of a
278 ms world frame, ~302 ms is shadow-page refreshes, 128 ms is changing page
protections, 58 ms is kernel write-watch queries — and **actual copies are
2.4 ms**. The frame is page-tracking syscall cost. Every page leonida tracks
unnecessarily is pure loss.

## Decoding the flags

leonida's signature is `XMemVirtualAlloc(base, size, kind, flags, protect)`
(`xmem.rs:97-103`), with:

```
PAGES_2M      = 0x2000_0000      GPU_ACCESS = 0x800|0x1000|0x2000|0x4000|0x8000|0x1_0000
PAGES_64K_BIT = 0x0040_0000      GPU_WRITES = 0x2000|0x1_0000
HOST_PROTECTION = 0x1ff          GRAPHICS   = 3   (a `flags` value, not `protect`)
placeholder = kind & PAGES_64K == PAGES_64K && kind & MEM_COMMIT == 0
```

So the recurring words decode as:

| word | position | meaning |
|---|---|---|
| `0x20402000` | kind | 64 KiB pages, RESERVE, **no COMMIT → placeholder** |
| `0x20403000` | kind | 64 KiB pages, RESERVE **+ COMMIT → real, watchable memory** |
| `0x20003000` | kind | 2 MiB pages, RESERVE + COMMIT |
| `4` | protect | CPU read-write, **no GPU access** |
| `0x801` | protect | **CPU `PAGE_NOACCESS`**, GPU read-only |
| `0x2004` | protect | CPU read-write + GPU read-write |
| `0x22004` | protect | as above, plus bit `0x20000` |
| `0x2404` | protect | as `0x2004` plus **`PAGE_WRITECOMBINE` (0x400)** |

## The census — 17 call sites

| access class | sites | needs write-watch? |
|---|---|---|
| CPU RW + GPU RW | 7 | **yes** — the CPU can dirty pages the GPU reads |
| CPU RW, **GPU none** | 5 | **no** — never reaches the card |
| **CPU `PAGE_NOACCESS`**, GPU RO | 2 | **no** — the CPU *cannot write it at all* |
| protect not a literal | 3 | unknown |

So **7 of 17 sites can never be dirtied by the CPU in a way the GPU needs to
see**, and only 7 genuinely require tracking.

## Finding 1 — leonida watches memory the CPU cannot write

`xmem.rs:150-162`:

```rust
let gpu_reaches = asked & GPU_ACCESS != 0;
let no_watch = std::env::var("LEONIDA_CPU_ONLY_NO_WATCH").ok().as_deref() == Some("1");
if kind & MEM_RESERVE_PLACEHOLDER == 0 && (gpu_reaches || !no_watch) {
    kind |= MEM_WRITE_WATCH;
}
```

`LEONIDA_CPU_ONLY_NO_WATCH` is **not exported by any launcher**, so `no_watch`
is false, `!no_watch` is true, and the condition is **unconditionally true** for
every non-placeholder allocation. leonida's own comment two lines above says
CPU-only memory "never goes to the card, so watching it is pure overhead."

**The predicate is also the wrong one.** It asks *can the GPU reach this?* The
question that matters for a write-watch is *can the CPU write this?* Those come
apart precisely at the `0x801` allocations: CPU `PAGE_NOACCESS`, GPU read-only.
`gpu_reaches` is **true** there (0x800 ∈ GPU_ACCESS), so those pages are watched
**even with `LEONIDA_CPU_ONLY_NO_WATCH=1`** — despite the CPU being structurally
incapable of dirtying them. A watch on `PAGE_NOACCESS` memory cannot ever report
a page.

The correct predicate is a conjunction:

```rust
let cpu_writes = matches!(asked & HOST_PROTECTION,
    PAGE_READWRITE | PAGE_WRITECOPY | PAGE_EXECUTE_READWRITE | PAGE_EXECUTE_WRITECOPY);
let gpu_reaches = asked & GPU_ACCESS != 0;
if kind & MEM_RESERVE_PLACEHOLDER == 0 && cpu_writes && gpu_reaches {
    kind |= MEM_WRITE_WATCH;
}
```

This is strictly more correct than the current code *and* than the
`LEONIDA_CPU_ONLY_NO_WATCH` switch, and it needs no env var.

## Finding 2 — committed CPU-only allocations, not just placeholders

A previous review dismissed `LEONIDA_CPU_ONLY_NO_WATCH` on the grounds that the
pools it targets are placeholders and never watched anyway. The census shows
that is **incomplete**. These CPU-only sites use kind `0x20403000`, which has
`MEM_COMMIT` set and therefore is **not** a placeholder:

| site | size | kind | protect |
|---|---|---|---|
| `0x141d6e620` | `param_1` | `0x20403000` | `4` |
| `0x141d6e620` | `param_3` | `0x20403000` | `4` |
| `0x145ba6c10` | **`0x1400000` (20 MiB)** | `0x20403000` | `4` |

All three are committed, CPU-read-write, with **no GPU access bits**, and all
three receive `MEM_WRITE_WATCH` under the current default. That is real,
non-placeholder memory being tracked for nothing.

## Finding 3 — the write-combined heap is tracked like ordinary memory

`0x141e1cf60` (the `D3D12ConfigureVirtualMemoryX` site) walks a **4-entry table**
at `DAT_1471bf9b0` and allocates one region per entry:

```c
lVar6 = XMemVirtualAlloc(0, lVar1, 0x20003000, 0x183, 0x22004);   // x3
lVar6 = XMemVirtualAlloc(0, lVar1, 0x20003000, 0x283, 0x2404);    // x1  <- WRITECOMBINE
```

The fourth heap carries `PAGE_WRITECOMBINE`. Write-combined memory exists for
**streaming CPU writes toward the GPU**: writes bypass cache and are flushed in
bursts, and CPU *reads* from it are deliberately slow. leonida treats it
identically to the three cached heaps — per-page watch, per-page refresh.

For a heap whose entire purpose is sequential streaming, page-granular dirty
tracking is the wrong instrument: the pages are dirty by construction. A
range/fence-based upload is the idiomatic handling. This is the heap most likely
to be generating the "73% of refreshes already known to copy nothing" we
measured, and it is worth checking first.

## Finding 4 — a startup double-allocation (minor, but free to remove)

`0x141e6c110` reserves two views and then throws them away:

```c
DAT_149e1dac0 = XMemVirtualAlloc(0, param_1, 0x20402000, 0x21, 4);     // CPU RW
DAT_149e1dad0 = XMemVirtualAlloc(0, param_1, 0x20402000, 3,    0x801); // GPU RO
...
VirtualFree(DAT_149e1dac0, 0, MEM_RELEASE);
VirtualFree(DAT_149e1dad0, 0, MEM_RELEASE);
DAT_149e1dac0 = XMemVirtualAlloc(0, DAT_149e1dac8, 0x20402000, 0x23, 0x2004);
DAT_149e1dad0 = DAT_149e1dac0;      // one range, both pointers
```

Note what this says about the memory model: the title's *preferred* layout is a
clean **split** (CPU-only range + GPU-read-only range, which between them need
**no** write-watch at all), and it collapses to the single dual-writable range
only afterwards. On a discrete GPU the split is the better shape, not the
unified one.

Four wasted syscalls at startup is not a frame-time problem. It is recorded
because the branch is a hint about where a title-side patch could do real good
(§5).

## What to do, in order

1. **Fix the watch predicate** (Finding 1). Small, local change in
   `xmem.rs:157-161`; strictly more correct; removes tracking from 7 of 17
   sites including two that cannot physically report a page.
   *Confirm:* "kernel asks" ms/frame and the tracked-region count both fall;
   actual copies stay at ~2.4 ms.
2. **Check the write-combined heap against the refresh census** (Finding 3). If
   the 4th heap is a large share of the "73% known to copy nothing" refreshes,
   special-case it to a range upload.
   *Confirm:* refreshes per flush drop sharply with no change in bytes copied.
3. **Only then** consider a title-side patch (`vipatch.rs`-style) to keep the
   split layout of Finding 4 instead of collapsing to the dual-writable range.
   This is the biggest possible win and the most invasive; it should follow the
   two free ones.

## Caveats

- The three sites whose `protect` is a variable are unclassified; they could
  move the census either way.
- Sizes are mostly symbolic (`param_1`, `lVar1`), so this ranks sites by
  **count**, not by bytes. The one hard number is the 20 MiB at `0x145ba6c10`.
  Logging actual sizes at runtime would convert this census into a byte budget,
  and `xmem.rs:194-201` already has a `tracing::debug!` on every
  `XMemVirtualAlloc` with a null base — it just needs to be enabled and read.


---

# Implemented 2026-12-06: the corrected predicate

`patches/xmem-write-watch-predicate.patch`. `xmem.rs` now reads:

```rust
let gpu_reaches = asked & GPU_ACCESS != 0;
let cpu_writes  = asked & HOST_PROTECTION & CPU_WRITES != 0;
if kind & MEM_RESERVE_PLACEHOLDER == 0 {
    if cpu_writes && gpu_reaches { kind |= MEM_WRITE_WATCH; WATCHED.fetch_add(1, Relaxed); }
    else if !cpu_writes { UNWATCHED_NO_CPU_WRITE.fetch_add(1, Relaxed); }
    else { UNWATCHED_NO_GPU.fetch_add(1, Relaxed); }
    // every 64 allocations: tracing::info!("xmem: write watches established")
}
```

with `const CPU_WRITES: u32 = 0x04 | 0x08 | 0x40 | 0x80;` (`PAGE_READWRITE`,
`PAGE_WRITECOPY`, `PAGE_EXECUTE_READWRITE`, `PAGE_EXECUTE_WRITECOPY`).

### Why it is safe

**The title never changes a protection after allocating.** `XMemSetProtect`,
`XMemVirtualProtect`, `XMemProtect` and `VirtualProtect` have **zero callers
across all 364,127 decompiled functions.** CPU writability is therefore fixed at
allocation time, and `MEM_WRITE_WATCH` -- which can only be requested at
allocation -- can never be needed later for a region that could not be written
when it was made.

Corollary worth recording: the **128 ms/frame of protection changes** we measure
is **leonida's own guard mechanism**, not the title's.

### Predicted effect, from the census

| protect | meaning | CPU writes? | GPU reaches? | old | new | sites |
|---|---|---|---|---|---|---|
| `0x4` | CPU RW, no GPU | yes | no | WATCH | **skip** | 5 |
| `0x801` | CPU `PAGE_NOACCESS`, GPU RO | **no** | yes | WATCH | **skip** | 2 |
| `0x2004` | CPU RW + GPU RW | yes | yes | WATCH | WATCH | 2 |
| `0x22004` | CPU RW + GPU RW | yes | yes | WATCH | WATCH | 3 |
| `0x2404` | CPU RW + GPU RW + WC | yes | yes | WATCH | WATCH | 2 |

**14 watched sites -> 7. Half the watched reservations, none of which could
contribute a dirty page the GPU needed.**

This counts *sites*, not bytes, and sites are not equal. The run below converts
it to bytes.

### How to measure it

`tools/launch_memdiag.sh` enables `leonida_hle::modules::xmem=debug`, which
turns on the existing per-allocation log at `xmem.rs:194-201` (size, kind,
flags) for every allocation with a null base -- all 17 of them -- and surfaces
the new counters.

Read out of one run:

1. `xmem: write watches established watched=N spared_cpu_cannot_write=N spared_gpu_unreachable=N`
2. the per-allocation lines, to turn the site census into a **byte** census.
3. then compare against a stock-binary run: **kernel asks ms/frame** and
   **refreshes per flush** should fall; **actual copies** must stay at ~2.4 ms.
   If copies change at all, the predicate dropped a watch that was needed and
   the change must be reverted.


---

# Measured 2026-12-07: the byte budget, and a correction to my own estimate

Run with `leonida_hle::modules::xmem=debug`, which logs size/kind/flags for
every allocation. `kind` carries the answer directly: `0x200000` is
`MEM_WRITE_WATCH` and `0x40000` is `MEM_RESERVE_PLACEHOLDER`.

| size | kind | flags | watched? |
|---|---|---|---|
| 25,769,803,776 | `0x42000` | `0x21` | placeholder — never watched |
| 25,769,803,776 | `0x42000` | `0x3` | placeholder — never watched |
| 1,228,931,072 | `0x203000` | `0x183` | **watched** |
| 2,305,818,624 | `0x203000` | `0x283` | **watched** |
| 590,348,288 | `0x203000` | `0x183` | **watched** |
| 624,951,296 | `0x203000` | `0x183` | **watched** |
| 20,971,520 | `0x3000` | `0x181` | **spared by the fix** |
| 65,536 | `0x203000` | `0x283` | **watched** |
| 193,986,560 | `0x42000` | `0x7` | placeholder |
| 6,538,919,936 | `0x42000` | `0x23` | placeholder |
| 11,468,800 | `0x203000` | `0x283` | **watched** |
| 13,631,488 | `0x3000` | `0x181` | **spared by the fix** |
| 33,554,432 | `0x203000` | `0x283` | **watched** |
| 2,678,390,784 | `0x42000` | `0x23` | placeholder |

```
committed + WATCHED       4.47 GiB
committed + NOT watched   33.0 MiB   <- spared by the predicate fix
placeholders (never)     56.76 GiB
```

## Correction: the fix is correct, but small

The site census predicted "14 watched sites -> 7, **half** the watched
reservations". **By bytes it is 0.7%** — 33.0 MiB of 4.5 GiB. The caveat in
that section ("this ranks sites by count, not bytes, and sites are not equal")
turned out to be the whole story, and the measurement should be believed over
the estimate.

Two specific predictions were also wrong:

- The 20,971,520-byte allocation **is** the 20 MiB `0x145ba6c10` site
  (`0x1400000` exactly), now `kind=0x3000` with no write-watch. The fix does
  what it claims.
- The `0x801` sites (CPU `PAGE_NOACCESS`, GPU read-only) were predicted to be
  spared. They are **placeholders** (`kind=0x42000`), so neither the old nor the
  new predicate ever watched them. That part of the gain never existed.

The change stays: it is strictly more correct, costs nothing, and removes a
watch that can never report a page. It is simply not a performance fix.

## The real target, now quantified

| heap class | protect | watched bytes | allocs |
|---|---|---|---|
| cached | `0x22004` | **2.28 GiB** | 3 |
| **write-combined** | `0x2404` | **2.19 GiB** | 4 |

**The write-combined heap is 49% of all page-watched memory**, and 2.19 GiB of
it. Finding 3 argued on principle that page-granular dirty tracking is the wrong
instrument for memory whose pages are dirty by construction — streamed CPU
writes toward the GPU, where reads are deliberately slow. That argument now has
a number behind it: **half the tracking burden is on the one heap least suited
to being tracked.**

This is the same conclusion the frame measurements reach from the other side
("73% of refreshes already known to copy nothing"), and the same place
`heapfeed` attacks
([heapfeed-the-frame-time-target.md](heapfeed-the-frame-time-target.md)).
Three independent lines of evidence now point at the same 2.19 GiB.


---

# Correction 2026-12-07: the WC heap is 49% of watched memory but ~0.1% of traffic

Finding 3 argued the write-combined heap was "the prime suspect" for the 73% of
refreshes that copy nothing. The traffic census says otherwise. Per-region
traffic, mapped back to parent allocations:

| region | MB up | pieces | parent |
|---|---|---|---|
| **`0xb10000+0xae00000`** | **6.80** | **433** | the graphics heap — **77% of all bytes** |
| `0x133600000` | 0.60 | **1024** | unidentified — **44% of all pieces**, ~600 B each |
| `0xe7ffa0000` | 0.35 | 6 | CPU+GPU RW @ `0xe39e00000` (placeholder) |
| `0xe7f450000` | 0.33 | 36 | same |
| `0xe882e0000` | 0.22 | 384 | same |
| **`0xdfa967000`** | **0.01** | **1** | **WRITECOMBINE @ `0xd8b200000`** |

Total: 8.86 MB up in 2,338 pieces across 18 regions.

**The write-combined heap moved 0.01 MB in one piece.** As a claim about
*traffic*, Finding 3 was wrong.

## But traffic is not query cost, and that distinction is the open question

A watched region costs `GetWriteWatch` time over its whole extent **whether or
not it is ever dirty**, and the frame log says exactly that is happening:

```
texture refreshes per frame: 36.5 ms, of them 33.8 ms asking the write watch   (93%)
preparing per frame:         19.4 ms asking the write watch (0.3 of them finding what to ask)
```

93% of refresh time is *asking*, and almost nothing is found. A 2.19 GiB region
that is watched and never dirty is precisely that shape. The traffic census
cannot settle it, because it reports what **moved**, not what was **asked**.

### Made testable rather than argued

`LEONIDA_NO_WATCH_WC=1` (off by default) skips `MEM_WRITE_WATCH` for any
allocation carrying `PAGE_WRITECOMBINE`. The A/B is one number:

- **"asking the write watch" ms/frame** with the switch on vs off.
- If it falls materially, the WC heap's watch was pure query cost and the
  switch should become the default.
- If it does not move, Finding 3 is dead in both forms and the effort belongs
  entirely on the graphics heap.

Off by default on purpose: dropping a watch the renderer relies on shows up as
**stale geometry**, not as an error. Check the picture, not just the counters.

## Where this redirects the work

The graphics heap `0xb10000+0xae00000` is **77% of bytes in 433 pieces**, and
it is exactly what `heapfeed` replaces
([heapfeed-the-frame-time-target.md](heapfeed-the-frame-time-target.md)). That
is now the **third independent line of evidence** pointing at the same heap:
the CNF claim, the `0.00 MB fetched` precondition in our own logs, and now the
traffic ranking.

`0x133600000` is also worth identifying: 1,024 pieces for 0.60 MB is ~600 bytes
per piece, the most fragmented region in the run and 44% of all pieces, with no
parent allocation logged.


## The fragmentation target: `0x132600000` and `0x133600000`

Neither falls inside any logged `XMemVirtualAlloc` (the debug log fires only for
null-base allocations, so these come from another path — `XMemAlloc`, a mapped
physical range, or one of leonida's own buffers).

| region | extent | pieces | MB up | bytes/piece |
|---|---|---|---|---|
| `0x132600000` | 16 MiB | 256 | 0.15 | ~600 |
| `0x133600000` | 64 MiB | **1024** | 0.60 | ~600 |

**Together 1,280 of 2,338 pieces — 55% of every copy operation in the run — to
move 8% of the bytes.**

That matters because of what we already measured: bandwidth is **not** the
bottleneck (actual copies are 2.4 ms of a 278 ms frame). **Piece count is what
costs**, through per-copy setup and the write-watch query behind each one. By
that measure this pair outranks the graphics heap's 433 pieces, even though the
graphics heap carries 77% of the bytes.

Both extents are exact powers of two over leonida's 64 KiB page
(`xmem.rs: const PAGE: usize = 64 << 10`): 16 MiB / 256 and 64 MiB / 1024 both
give one piece per 64 KiB. So these are page-granular dirty reports where each
page contributes ~600 bytes of genuine change — the classic case of tracking
granularity far exceeding actual change.

**Next step for this one:** identify the owner. It is not in the
`XMemVirtualAlloc` census, so start from `XMemAlloc` / `XMemMapPhysicalPages`
call sites and from leonida's own buffer allocations, and log the base of
whatever claims that range.
