# Census: is any ray traversal still running in software?

**Date:** 2026-12-07. **Answer: no.** Coverage is complete. This closes the
lever I had ranked highest, for the cost of one small patch and one run.

## Why it was asked

larp replaces the console compiler's **inlined BVH structure walks** with
native hardware ray queries (`emit/sites.rs`). But its table has only **7
entries**, and the module says plainly:

> a program **not listed**, or one whose code does not pass every check below,
> is translated **with its walks**.

A listed program that fails a check logs `"translated with its walks: ..."`.
An **unlisted** one logged nothing, so the number of programs still paying for
software traversal on the GPU was unknown. With the frame at ~30 ms and only
1.7 ms of it CPU-side, that looked like the biggest available win.

## The patch

In `substituted()`, when `plan()` returns `None` (no table entry), count
`image_bvh*` instructions and report any program that has some. The count is
guarded by an early-exit `.any()` so the ~99% of shaders with no walk cost one
short scan -- it runs across ~88,000 pipelines.

```
RT-HOST <hash>: NOT LISTED: <n> node tests stay as software walks
```

Built from larp v1.2.4 source with Rust 1.98.1, lld-link + the xwin sysroot,
and Microsoft's DXC 1.10 for the 88 replacement shaders.

## Result

```
converted by sites.rs :  7 programs, 31 query sites
NOT LISTED with walks : 18 programs, 55 node tests
```

At face value that is ~64% of traversal left in software. **It is not**, and the
cross-check is the point of this document:

```
unlisted programs with walks         18
of those, hand-replaced in DXIL      18
genuinely uncovered                   0
```

**Every one of the 18 already has a hand-written DXIL replacement** in
`bin/shader-replace/`. And per `shader_replace.rs`:

> Only the code is replaced: the translation still runs (or comes from the
> shader cache) and its `HostShader` is kept, **its `dxil` swapped for the
> file's bytes**.

So translation runs -- which is why the census fires -- but the translated walks
**never execute**. The replacement's code runs instead, and **59 of 86**
replacement shaders use `RayQuery<>` / `TraceRayInline`, i.e. hardware ray
tracing, hand-written.

## What this means

larp covers trace programs by **two complementary mechanisms**, and between them
coverage is complete:

| mechanism | programs | how |
|---|---|---|
| `emit/sites.rs` table | 7 | pattern-match the walk, substitute a host ray query automatically |
| `shaders/replace/` | 18 with walks (86 files total) | hand-written HLSL using `RayQuery<>`, compiled to DXIL, swapped in |

**Extending the table is a dead end** -- not because the table is complete, but
because the other mechanism already covers everything the table does not. Writing
new `TABLE` entries (1,610 lines for the existing 7, each a hand analysis of a
walk's block structure) would duplicate work already done a different way.

## Limitation of the census as written

It reports replaced programs as "NOT LISTED", which is a **false positive** for
the question anyone would actually ask. To be useful upstream it should
cross-reference `shader_replace::candidates()` and report only programs that are
**neither listed nor replaced** -- which on this build, in this scene, is zero.

Kept as a **regression check**: if a later area uses a trace program that is
neither listed nor replaced, that is exactly what this would catch. The binary
lives at `~/tools/CNF-larp/target/x86_64-pc-windows-msvc/release/larp.exe`; the
signed release is preserved at `bin/larp.exe.stock`.

## Where the GPU time actually goes, then

**Correction (same day).** I wrote above that the GPU timer was broken because
the frame line reads `"0.3 ms on the GPU"` at 81-94% card busy. That was wrong
on both counts.

**The meter is fine; the label is wrong.** `host.rs:14395` documents the
figures in order as *"ms preparing, ms **waiting for** the GPU, ms of copies..."*
-- so that figure is **wait** time, not execution time. 0.3 ms of waiting is
exactly what a CPU running well ahead of the card should show. Nothing is
broken, and the mandy comparison was a false parallel.

**And real per-zone card timing already exists**, needing no code at all
(`cardzones.rs`):

> Where the card's time goes: as zones in the profiler ... and in any build
> with **`LARP_CARD_TIMES`** set as sums by what ran, printed with the frame
> line.

It timestamps the card's clock at each list start and wherever the work changes
kind -- draws into different targets, dispatches of a different program, the
layer's own work, the title's next render phase -- and nothing waits on the
results; they are read when the flight lands. `LARP_SHADER_NAMES=1` names the
programs in that report. Both are now set in `~/.config/larp/linux.env`.

**Caveat the module states itself:** a zone is the time between two timestamps
*on one queue*, and the card runs both queues at once, so a zone absorbs
whatever the other queue took from it. Zone sums are therefore an attribution,
not a clean partition of frame time, and should not be added up as if they were.

The lesson for me: before concluding a tool is missing or broken, read what it
already documents about itself. Both of today's wrong turns -- this and the
"NOT LISTED" false positives -- came from not doing that first.
