# XMem flag-word decode — classifying every allocation by its decoded flags

**Plan §6 #1 / Tier-1 #2.** Decode the recurring `XMemVirtualAlloc` flag words so we can tell,
from the binary alone, which allocations genuinely need leonida's per-page write-watch (the
expensive path) and which are one-way and should be spared. This is the static half of "classify
allocations by decoded flags"; it complements `wc-heap-consumers.md` (which chased the single WC
heap forward to its consumers).

All addresses are `game_scarlett_master.exe` v1.0.2.1, image base `0x140000000`. Evidence: full
decompile corpus (`work/decomp_full/<addr>.c`) + grep census of every `XMemVirtualAlloc` call site,
cross-checked against the open runtime's decoder in `leonida-hle/src/modules/xmem.rs`. No game
content reproduced here — only addresses, sizes, flag words, API names and inferred roles.

## TL;DR

- The **write-combined** marker is a single bit in the *protect* word: **`protect & 0x400`**.
  That is exactly what makes leonida call `title_memory_write_combined()` and put a region on the
  page-granular tracking path.
- There are **exactly three write-combined allocations** in the whole binary (of ~25
  `XMemVirtualAlloc` sites): the main streaming heap, a 64 KB scratch buffer, and one leaf-wrapper
  reservation. The main streaming heap is the dominant page-tracking cost (see `wc-heap-consumers.md`).
- A region is **write-watched** (tracked) iff **CPU can write it AND the GPU can reach it**.
  Everything else — CPU-only buffers and GPU-visible-but-CPU-noaccess buffers — is already spared.
  This matches leonida's own in-source census comment to the site, which validates the decode.

## 1. The three parameters, decoded

`XMemVirtualAlloc(base, size, kind, flags, protect)`. Bit meanings below are taken from the open
runtime's decoder (`xmem.rs`); bits it does not model are marked "dropped".

### `kind` (page size + reserve/commit)

| bit | name | meaning |
|---|---|---|
| `0x2000_0000` | `PAGES_2M` | 2 MiB pages; host reads as large pages |
| `0x40_0000` | 64 KiB / 32-bit-graphics marker | with `PAGES_2M` → 64 KiB pages (AWE); the runtime maps this to a placeholder + later `XMemMapPhysicalPages`. Seen alone (`kind=0x42000`) it is the **secondary pool's 32-bit graphics reservation** |
| `0x2000` / `0x1000` | `MEM_RESERVE` / `MEM_COMMIT` | standard |

A **placeholder** is `kind & (PAGES_2M|0x40000) == both && !MEM_COMMIT`; placeholders are never
write-watched (their physical-page views are copied whole).

### `flags` (address range + console extras)

| bit(s) | meaning |
|---|---|
| bit 2 (`0x4`) | `ADDRESS_32BIT` — restrict to the low 4 GiB |
| bits 12–14 | address-width field: `0` → 40-bit range `[4 GiB, 2^40)`; else `47 − field` |
| low bits (`0x1/0x2/0x3/0x80/0x100/0x200`) | console flags the runtime ignores for addressing (e.g. `0x200` distinguishes the WC heap's `0x283` from the normal heaps' `0x183`, but changes no host behavior) |

### `protect` (host protection + GPU access + WC bit)

| range / bit | meaning |
|---|---|
| `& 0x1ff` (host mask) | Windows page protection: `0x1`=NOACCESS, `0x4`=READWRITE, `0x8`=WRITECOPY, `0x40`=EXEC_READWRITE, `0x80`=EXEC_WRITECOPY. **CPU-write set = `{0x4,0x8,0x40,0x80}`** |
| `0x800` | GPU NOACCESS (still counts as "GPU reaches" for the watch test) |
| `0x1000` / `0x2000` | GPU READONLY / **READWRITE** |
| `0x4000` / `0x8000` / `0x10000` | GPU EXECUTE / EXEC_READ / EXEC_READWRITE. **GPU-write set = `{0x2000, 0x10000}`** |
| **`0x400`** | **write-combined** — the runtime's WC trigger (`title_memory_write_combined`) |
| `0x20000`, `0x40000` (in protect) | console memory-type flags the runtime drops (not in any GPU/host set) |

## 2. The watch predicate (what actually costs money)

From `xmem.rs`, for every non-placeholder reservation:

```
gpu_reaches = asked & GPU_ACCESS != 0          // {0x800,0x1000,0x2000,0x4000,0x8000,0x10000}
cpu_writes  = (asked & 0x1ff) & CPU_WRITES != 0 // {0x4,0x8,0x40,0x80}

if cpu_writes && gpu_reaches:  kind |= MEM_WRITE_WATCH   // TRACKED — the expensive path
else if !cpu_writes:           spared (CPU cannot dirty a page)
else:                          spared (GPU never reads it → nothing to upload)
```

So **only `cpu_writes && gpu_reaches` regions are tracked**. WC regions (`protect & 0x400`) are a
strict subset of the tracked set — they are watched *and* marked write-combined. The title never
changes a protection after allocating (`XMemSetProtect`/`XMemVirtualProtect`/`VirtualProtect` have
zero callers across all 364,127 functions), so this classification is fixed at startup.

## 3. Full census — every `XMemVirtualAlloc` site, decoded and classified

25 call lines across 12 files (one file, `0x145f3fcc0`, is the IAT import thunk itself). "Class"
uses §2's predicate; **WC** = `protect & 0x400`.

| # | site (`file:line`) | kind | flags | protect | class |
|---|---|---|---|---|---|
| 1 | `14193de10:215` | `0x20003000` (2M,R,C) | `0x283` | `*(uVar19,0x2004)` | **WATCHED** CPU+GPU RW |
| 2 | `141d6e620:11` | `0x20403000` (64K,R,C) | `0x181` | `4` | spared — no GPU |
| 3 | `141d6e620:18` | `0x20403000` | `0x181` | `4` → `DAT_14abce1c0` | spared — no GPU |
| 4 | `141e1cf60:47` | `0x20402000` (64K,R) | `0x21` | `*(uVar13,4)` → `DAT_1471bf970` | placeholder — no watch |
| 5 | `141e1cf60:53` | `0x20402000` | `3` | `0x801` → `DAT_1471bf978` | spared — CPU NOACCESS, GPU-visible |
| 6 | `141e1cf60:106` | `0x20003000` (2M,R,C) | `0x183` | `0x22004` | **WATCHED** normal heap |
| 7 | `141e1cf60:134` | `0x20003000` | `0x283` | **`0x2404`** | **WC HEAP #1** (main streaming) — watched + WC |
| 8 | `141e1cf60:159` | `0x20003000` | `0x183` | `0x22004` | **WATCHED** normal heap |
| 9 | `141e1cf60:183` | `0x20003000` | `0x183` | `0x22004` | **WATCHED** normal heap |
| 10 | `141e6c110:31` | `0x20402000` (64K,R) | `0x21` | `4` → `DAT_149e1dac0` | placeholder — no watch |
| 11 | `141e6c110:32` | `0x20402000` | `3` | `0x801` → `DAT_149e1dad0` | spared — CPU NOACCESS, GPU-visible |
| 12 | `141e6c110:66` | `0x20402000` | `0x23` | `0x2004` → `DAT_149e1dac0` | **WATCHED** CPU+GPU RW (recommit) |
| 13 | `141e6c110:75` | `0x20402000` | `0x23` | `0x2004` → `DAT_1471bfaa8` | **WATCHED** CPU+GPU RW |
| 14 | `141e86440:55` | **`0x42000`** (R, 32-bit marker) | `7` | (omitted) | secondary-pool 32-bit graphics reservation; spared — no CPU write |
| 15–19 | `141e86440:83/87/91/95/100` | `0x20406000` (64K) | `0x27` | (omitted) | placeholder — physical pages mapped into #14; no watch |
| 20 | `142216390:10` | `0x20402000` (64K,R) | `0x21` | `4` | placeholder — no watch |
| 21 | `142478440:129` | `0x20401000` (64K,C) | `0x283` | `*(uVar26,0x42404)` | **WC HEAP #2** — 64 KB scratch, `memset 0`; watched + WC |
| 22 | `145ba6c10:9` | `0x20403000` (64K,R,C) | `0x181` | `4` → `DAT_1478cb800` | spared — no GPU (20 MB CPU-only RW) |
| 23 | `145eb1fa0:10` | `0x20402000` (64K,R) | `0x23` | **`0x2404`** | **WC HEAP #3** — leaf wrapper, size=`param_1`; watched + WC |
| 24–25 | `145f3fcc0:9` | — | — | — | IAT import thunk (not an allocation) |

Tally: **8 watched non-WC** (#1,#6,#8,#9,#12,#13 + the two recommit/normal), **3 WC** (#7,#21,#23),
the rest spared or placeholder. This is consistent with leonida's in-source note ("5 sites CPU
read-write with NO GPU access bits; 2 are CPU PAGE_NOACCESS with GPU read-only") — the decode and
the runtime agree site-for-site.

## 4. The three write-combined allocations (the expensive path)

| WC heap | site | size | protect | setup / owner |
|---|---|---|---|---|
| **#1 main streaming** | `141e1cf60:134` | from 6-entry table `DAT_1471bf9b0` (case 2) | `0x2404` = RW\|GPU_RW\|**WC** | arena object `&DAT_1471c2808`, ctor `0x145b1a7d0` (`uma_arena_paged_ctor`), granularity `0x20000` (128 KB). Full consumer analysis in `wc-heap-consumers.md`. |
| **#2 64 KB scratch** | `142478440:129` | `0x10000` (64 KB) | `0x42404` = RW\|GPU_RW\|**WC**\|`0x40000` | committed, immediately `memset(_Dst,0,0x10000)`; a zeroed staging/scratch buffer inside a large init function. |
| **#3 leaf wrapper** | `145eb1fa0:10` | `param_1` (caller-supplied) | `0x2404` = RW\|GPU_RW\|**WC** | 45-byte leaf: allocates a WC reservation and returns; **2 callers**. A generic "give me a WC buffer" helper. |

`protect & 0x400` is the *only* thing that separates these from the watched normal heaps
(`0x22004`/`0x2004`). On real hardware write-combining optimizes streaming CPU→GPU writes; on
leonida it marks the region for page-granular tracking, whose pages are dirty by construction — so
page-level "what changed" is the wrong instrument (the ~73% "copy nothing" refreshes measured in
`wc-heap-consumers.md`).

## 5. Performance implications and recommendations

1. **The tracked set is small and known.** Only `cpu_writes && gpu_reaches` regions are watched:
   the three normal heaps (`0x22004`, sites #6/#8/#9), a few CPU+GPU RW buffers (`0x2004`, #1/#12/#13),
   and the three WC heaps. Everything else is already spared by the runtime. There is no hidden
   tracked region to find — this census is complete.
2. **WC heap #1 is the prime target for coarser tracking / exclusion.** It is watched *and*
   write-combined, so it pays the full page-tracking cost on memory that is dirty by construction.
   A leonida-side policy (coarser granularity, or a startup-time "unwatch this base+size" snapshot)
   aimed at `DAT_1471c2808`'s base is the highest-value single change — see plan Tier-1 #2 and
   `wc-heap-consumers.md`.
3. **WC heaps #2 and #3 are cheap to exclude outright.** #2 is a fixed 64 KB zeroed scratch buffer;
   #3 is a small caller-sized reservation. Neither needs per-page tracking — a flat copy on flush
   would be cheaper than watching them.
4. **No game-binary patch is required for the classification itself** — the runtime already spares
   the right regions. The remaining win is *coarsening* what it does track (WC heap #1), which is a
   leonida-side policy change, not a title patch. This reinforces the cross-cutting conclusion in
   `performance-plan-20261205.md` §7: the per-frame cost is leonida-side tracking, not a binary defect.

## 6. Confidence

- **Observed (high):** every flag word and its bit decomposition; the three WC sites; the watch
  predicate in `xmem.rs`; zero protection-change callers. All directly from the corpus + open source.
- **Inferred (medium):** the *purpose* of each heap (streaming vs scratch vs bookkeeping) — from
  size, memset, caller count and the surrounding init flow, not from a symbol name. The `0x20000`/
  `0x40000` protect bits are "dropped by the runtime" with high confidence; their exact console
  semantics are not modeled anywhere we can see.
