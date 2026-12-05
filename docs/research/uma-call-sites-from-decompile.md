# Unified-memory call sites, recovered from the full decompile

**Date:** 2026-12-05. **Source:** the local AI's full decompile,
`work/decomp_full/<address>.c` (one file per function), 32.5% through the
address space (94,787 functions, 0x140001000-0x141ef8b50).

This is the first concrete answer to the project's original question -- *where
does the title assume unified memory?* -- because the decompiled corpus is
greppable **by import name** (Ghidra resolves them), which the raw
`full_disasm/` was not (see
[local-ai-audio-path-brief.md](../handoff/local-ai-audio-path-brief.md) for why).

## The sites

| address | size | APIs used |
|---|---|---|
| **`0x141e6c110`** | 4,287 B | `XMemVirtualAlloc`, `XMemAllocatePhysicalPages`, `XMemFreePhysicalPages`, `XMemMapPhysicalPages`, `XMemAlloc`, `XMemFree` |
| **`0x141e86440`** | 9,040 B | same six |
| `0x141e1cf60` | 7,169 B | `D3D12ConfigureVirtualMemoryX`, `XMemVirtualAlloc` |
| `0x140f2c460` | 14,212 B | `XMemMapPhysicalPages` |
| `0x140f2c470` | 14,035 B | `XMemMapPhysicalPages` |
| `0x14193de10` | 8,154 B | `XMemVirtualAlloc` |
| `0x141d6bdf0` | 3,266 B | `XMemAlloc` |
| `0x141d6e620` | 555 B | `XMemVirtualAlloc` |
| `0x140b18dc0` | 327 B | `XMemMapPhysicalPages` |

`0x141e6c110` and `0x141e86440` are the pair that use **every** XMem entry
point -- they are the core allocator and the first place to look.
`0x141e1cf60` is the VM configurator (the AI had already decompiled it as
`vmemcfg_141e1cf60.c`), and `0x14193de10` is `arena_a_14193de10.c`. The other
seven are new.

Not yet reached by the sweep (above 0x141ef8b50), so expect more:
`XMemSetAllocationHints`, `XMemGetAllocationStatistics`, `XMemUnmapPhysicalPages`
currently show **0** call sites, which almost certainly means "not decompiled
yet" rather than "unused".

## The flags, which are the actual payload

From `0x141e6c110`:

```c
DAT_149e1dac0 = (LPVOID)XMemVirtualAlloc(0, param_1, 0x20402000, 0x21, 4);
DAT_149e1dad0 = (LPVOID)XMemVirtualAlloc(0, param_1, 0x20402000, 3,    0x801);
DAT_149e1dac0 = (LPVOID)XMemVirtualAlloc(0, DAT_149e1dac8, 0x20402000, 0x23, 0x2004);
DAT_1471bfaa8 =         XMemVirtualAlloc(0, DAT_1471bfac8, 0x20402000, 0x23, 0x2004);
iVar5 = XMemAllocatePhysicalPages(0x380, &local_50, lVar6);
lVar8 = XMemMapPhysicalPages(DAT_1471bfaa8, _Size, lVar6);
```

From `0x141e86440`:

```c
local_60 = (LPVOID)XMemVirtualAlloc(0, lVar8, 0x42000, 7);
lVar5    =         XMemVirtualAlloc(local_60, param_1, 0x20406000, 0x27);
iVar4    = XMemAllocatePhysicalPages(0x280, &local_98, (longlong)local_d8 + lVar5);
lVar10   = XMemMapPhysicalPages(pvVar7, param_4, (longlong)local_d8 + lVar5);
```

Recurring constants to decode:

| constant | where | meaning to establish |
|---|---|---|
| `0x20402000` | `XMemVirtualAlloc` arg 3 | allocation-type bits |
| `0x20406000` | `XMemVirtualAlloc` arg 3 | the variant used by the second allocator |
| `0x42000` | `XMemVirtualAlloc` arg 3 | the plain reserve in `0x141e86440` |
| `0x21`, `0x23`, `0x27`, `0x3`, `0x7` | arg 4 | protection / attribute |
| `4`, `0x801`, `0x2004` | arg 5 | the extra attribute word |
| `0x380`, `0x280` | `XMemAllocatePhysicalPages` arg 1 | physical page attributes (cacheability / page size) |

These flag words are where the unified-memory assumptions live. On the console
CPU and GPU share physical pages, so a page can be allocated once and mapped to
both; on a discrete card each such mapping becomes a PCIe transfer. Decoding
`0x20402000` / `0x20406000` and the `0x380` / `0x280` page attributes tells us
which allocations the title expects to be GPU-coherent, and that in turn says
which of leonida's copies are mandatory and which are an artifact of modelling
the console's behaviour literally.

## Why this matters for frame time

Our measured dominant cost is a CPU "preparing" phase plus an unattributed
~80 ms refresh path; an earlier breakdown put 80.3 ms in refreshes (26 flushes
of 5,667 records, 68% "known to copy nothing") against only **1.7 ms** of real
copying. If most refreshes copy nothing, the question is why they are being
driven at all -- and the answer is likely in how these allocations are
classified, i.e. in exactly these flag words.

## Next steps

1. Decode the constants above against the Xbox GDK `XMEM_*` / `XALLOC_*`
   definitions (the GDK headers are not in this repo; derive from behaviour and
   from leonida's own `xmem.rs` handling if it names them).
2. Read `0x141e6c110` and `0x141e86440` in full and map which engine subsystem
   each allocation serves.
3. Cross-reference against leonida's `leonida-hle/src/modules/xmem.rs` to see
   which flag combinations it honours and which it flattens.

## Method note

`work/decomp_full/_index.tsv` (97,016 entries: address, size) is the navigation
index for the corpus. Searching by import name works and is fast; searching the
raw `full_disasm/` does not, because that output has a missing chunk and a 6.5%
instruction shortfall.
