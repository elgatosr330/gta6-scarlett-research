# Brief: labeling priorities for the GTA VI decompile

Self-contained. Target: `game_scarlett_master.exe` v1.0.2.1, image base
`0x140000000`, full decompile in `work/decomp_full/<address>.c` (364,127
functions, 100% of `.text`). `work/decomp_full/_index.tsv` is address+size.

Context: we run this title on **Linux with a discrete NVIDIA GPU** through the
"leonida" D3D12 translation runtime. Two problems drive everything below:
**frame time** (~66-106 ms at ~2,000-2,500 draws) and **an audio stall**.

## Already solved — do NOT re-investigate

The Opus audio submission path is fully recovered. Labeling it is still useful;
re-deriving it is not.

| address | name to apply | what it does |
|---|---|---|
| `0x144f20990` | `apu_submit_pending_queue` | walks pending work (stride `0x28`); calls the gate per item; on a 0 return **breaks** and `memmove`s the remainder to the front |
| `0x144f20a60` | `apu_slot_acquire` | the gate. 128-slot pool; returns 0 when the free list is exhausted (`head == 0x80`) |
| `0x144f20ad0` | `apu_enqueue_process` | enqueues `kind=3` PROCESS, `frame_count=0x3c0` (960 = 20 ms @ 48 kHz) |
| `0x144e64eb0` | `apu_slot_release` | pushes the slot back, sets slot = -1 |
| `0x144eaa820`/`830`/`840` | `apu_drain_results` | `XApuGetResultCount` + `XApuDequeueResult`; releases slots on RESET(`kind=5`,`state==2`) or DEACTIVATE(`kind=2`) |
| `0x144eaa940` | `apu_set_stream_state` | writes the per-stream state word |
| `0x144eaa970` | `apu_on_deactivate_result` | release path for DEACTIVATE |
| `0x140048390` | `apu_enqueue_reset` | `kind=5`, then `apu_set_stream_state(stream, 2)` |
| `0x144f20900` | `apu_enqueue_deactivate` | `kind=2`, then `apu_set_stream_state(stream, 3)` |
| `0x1443aee50` | `apu_connect` | `XApuConnect` |

Globals (all stride `0xc` per stream unless noted):

| symbol | name |
|---|---|
| `DAT_149ae8c98` | `g_apu_slot_by_stream` |
| `DAT_149ae8c90` | `g_apu_state_by_stream` |
| `DAT_149ae8b6a` | `g_apu_freelist_head` (u16) |
| `DAT_149ae8b6c` | `g_apu_freelist` (u16[128]) |
| `DAT_149ae8c6c` | `g_apu_free_count` |
| `DAT_149ae8960` | `g_apu_connection` |

Memory side, also already mapped:

| address | name | note |
|---|---|---|
| `0x141e6c110` | `xmem_init_main_pool` | uses all six XMem entry points |
| `0x141e86440` | `xmem_init_secondary_pool` | all six |
| `0x141e1cf60` | `xmem_configure_virtual_memory` | `D3D12ConfigureVirtualMemoryX`; walks a **4-entry heap table** at `DAT_1471bf9b0`; 3 heaps at protect `0x22004`, 1 at `0x2404` (**`PAGE_WRITECOMBINE`**) |
| `0x140f2c460`/`470` | `xmem_map_pages_*` | large `XMemMapPhysicalPages` paths |
| `0x14193de10` | `xmem_arena_alloc` | |
| `DAT_1471bf9b0` | `g_heap_size_table` | 4 × 8 bytes |

## What to label next, in priority order

### 1. The write-combined heap (highest value)

`0x141e1cf60` allocates one heap with `PAGE_WRITECOMBINE` (protect `0x2404`)
and three without (`0x22004`). We measure that **73% of per-frame page
refreshes already "copy nothing"** and are walked anyway, and the WC heap is the
prime suspect: write-combined memory exists for *streaming* CPU writes to the
GPU, so its pages are dirty by construction and page-granular tracking is the
wrong instrument.

**Find and label every consumer of that 4th heap.** Which subsystem allocates
out of it, and what writes to it? Walk forward from the `0x2404` allocation and
label the allocator/arena that hands out of that base pointer.

### 2. The audio thread

Walk callers **upward** from `apu_submit_pending_queue` (`0x144f20990`) to a
thread entry point (`CreateThread`/`_beginthreadex` target, or a job-system
worker). Name the whole chain. This matters because leonida decodes Opus
**inline on whatever thread calls it**, while XMA has its own pump thread — so
if the title's audio thread blocks, music dies and SFX continue, which is the
symptom we see.

### 3. The WASAPI mixer

Find and label `IAudioRenderClient::GetBuffer` / `ReleaseBuffer` call sites and
whatever feeds them. Specifically: **is the mixer paced by the frame loop or by
its own clock?** At 0.2 fps we hear chopped/distorted audio while Opus decode
stays healthy, which points at a frame-paced mixer, but the chain is unproven.

### 4. The streaming/refresh consumers

Anything that writes large buffers the GPU then reads — these are what generate
the page-tracking cost that dominates our frame. Label the arenas and their
writers.

## Useful facts about the corpus

- **Ghidra resolved import names**, so the corpus is greppable by API:
  `grep -rl XMemVirtualAlloc "$D"` works and is fast. Walk callers the same way:
  `grep -rl FUN_144f20ad0 "$D"`.
- **`full_disasm/` is NOT reliable** — one chunk (`text_0009_0x142401000.asm`)
  is missing entirely and there is a 6.5% instruction shortfall from
  linear-sweep desync. Both known APU functions are absent from it. Use
  `decomp_full/`, not the raw disassembly.
- The title **never changes a page protection**: `XMemSetProtect`,
  `XMemVirtualProtect`, `XMemProtect`, `VirtualProtect` have **zero callers**
  across all 364,127 functions.

## Output format that is most useful

For each labeled function: address, chosen name, one-line purpose, its callers
and callees by address, and any constants that look like sizes, limits or flag
words. Constants matter more than prose — `0x80` being the slot-pool limit was
the whole answer to the audio bug.
