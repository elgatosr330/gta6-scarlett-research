# Memory utilization: what the decompile says we can stop doing

**Date:** 2026-12-06. **Method:** census of every `XMemVirtualAlloc` call site in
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
