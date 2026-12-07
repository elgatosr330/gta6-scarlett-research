# Readback is 77% of the frame

**Date:** 2026-12-07. **Status:** measured on a clean GPU, warm pipeline cache,
draw-matched sample. This supersedes the page-tracking framing as the headline
cost.

## The measurement

Clean GPU, no local LLM, Agility SDK installed, pipeline cache warm
(`made=0, loaded=3597`), all fixes deployed. Frames with **>1800 draws** and
**zero pipelines compiling**:

```
n=28   median 116.5 ms/frame   best 101.8   draws ~2506
copying back: median 89.9 ms   =  77% of the frame
```

A representative frame:

```
8.6 fps, 116.5 ms/frame
   79.1 ms preparing (copies 47.9 ms / 39.9 MB, textures 7.7 ms / 24.4 MB)
   22.1 ms on the GPU
   95.1 ms copying back 11.6 MB          <- the single largest item
 2621 draws/frame
```

**95.1 ms to move 11.6 MB back from the card is ~122 MB/s**, two orders of
magnitude below what PCIe should manage. The cost is not the bytes.

## Where it reads back from

20 regions, ~50 fetches each, 38.18 MB per report:

| region | MB fetched | fetches | owner |
|---|---|---|---|
| `0xe44c50000` | 3.50 | 51 | CPU+GPU RW @ `0xe39e00000` |
| `0xe7abc0000` | 3.46 | 56 | CPU+GPU RW @ `0xe39e00000` |
| `0xe7b1c0000` | 3.44 | 57 | CPU+GPU RW @ `0xe39e00000` |
| `0xe76e00000` | 3.24 | 75 | CPU+GPU RW @ `0xe39e00000` |
| **`0xda777f000`** | **3.16** | 52 | **WRITECOMBINE @ `0xd8b200000`** |
| **`0xda7abbc00`** | **3.11** | 52 | **WRITECOMBINE** |
| `0xe41a50000` | 2.82 | 56 | CPU+GPU RW |
| **`0xda8b50000`** | **2.72** | 54 | **WRITECOMBINE** |

```
75%  from the 2.49 GiB CPU+GPU-RW region at 0xe39e00000
25%  (9.38 MB)  from the WRITE-COMBINED heap at 0xd8b200000
```

## Why this reframes the work

Previous framing (from a **contended, cold-cache** run) put ~302 ms in
shadow-page refreshes and 128 ms in protection changes, with copies at 2.4 ms.
On a clean machine with a warm cache the ordering is different:

| cost | ms/frame | share |
|---|---|---|
| **copying back** | **89.9** | **77%** |
| preparing (incl. copies 47.9) | 79.1 | — |
| on the GPU | 22.1 | 19% |
| asking the write watch | ~24 combined | ~20% |

Both framings are real measurements; they were taken under different conditions,
and the clean one is the one that describes play. **Write-watch cost is roughly
a quarter of what readback costs.** The `LEONIDA_NO_WATCH_WC` A/B is still worth
running, but it is no longer the biggest lever.

## Two consequences

1. **`heapfeed` matters more than the upload fragmentation suggested.** Its
   header says plainly: *"Nothing comes back from the card and nothing is
   compared."* Eliminating readback is its central property, not a side effect.
   It covers the graphics heap (`0xb10000+0xae00000`), which is only ~1.4 MB of
   this 38 MB, so it is not the whole answer — but it is the right shape.
2. **The 2.49 GiB region at `0xe39e00000` is now the primary target.** It is
   three quarters of all readback and has not been identified. It is a
   `MEM_RESERVE_PLACEHOLDER` (`kind=0x42000`, `flags=0x23`, i.e. CPU RW + GPU
   RW), so physical pages are mapped into it later by `XMemMapPhysicalPages`.
   Identifying its consumers is the next step, and the decompile makes that a
   grep.

## Caveat

One scene, one run. 28 frames is a reasonable sample for a median but the
readback share may be scene-dependent — a cutscene with heavy GPU-side
computation that the CPU then reads would skew high. Worth confirming in a
second scene before treating 77% as the general case.
