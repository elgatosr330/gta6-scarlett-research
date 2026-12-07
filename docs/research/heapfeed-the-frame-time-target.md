# `heapfeed`: CNF's answer to the cost that dominates our frame

**Date:** 2026-12-06. **Status:** mechanism identified and matched to our own
measurements; portability confirmed; **not yet ported.**

Prompted by a community claim that CNF runs at "8 GB RAM and 32 fps average".
The claim as stated is garbled — see §5 — but chasing it found the most
actionable performance lead we have.

## 1. What CNF claims

`docs/faq.md:7-13` lists four mechanisms. The first is the one that matters:

> **Direct Graphics Heap Feed (`heapfeed.rs`):** Feeds the title's graphics heap
> (`0x10340000+0xae00000`) into a single GPU buffer over the async copy queue at
> title announcements — **no page guards, no byte-by-byte CPU diffing, and no
> readbacks.**

## 2. That is our bottleneck, on the same heap, by measurement

Our frame is page-tracking syscall cost: of a 278 ms world frame, ~302 ms is
shadow-page refreshes, 128 ms is changing page protections, 58 ms is kernel
write-watch queries, and **actual copies are 2.4 ms**
([smoothness-findings-20261204.md](smoothness-findings-20261204.md)).

The heap CNF names is **the same heap we log**, in every run:

```
leonida_gpu::host::traffic:
  0xb10000+0xae00000: 5.0-5.7 MB up in 2781 different pieces,
                      0.00 MB fetched in 0, 0 of them both ways
```

Identical `0xae00000` extent (182 MiB). Two things stand out:

- **2,781 separate pieces for ~5 MB** — about 1.9 KiB per piece. Each fragment
  costs a page query and a copy command. This is the byte-by-byte diffing CNF
  removes.
- **`0.00 MB fetched`, `0 both ways`** — nothing is ever read back from this
  heap. That is exactly the precondition that makes a one-way feed safe, and we
  have measured it independently across every run.

The frame line separately shows this heap walked **12x per frame**.

## 3. How `heapfeed` works

`crates/larp-gpu/src/heapfeed.rs`, 1,645 lines. From its own header:

- The heap gets **one buffer in card memory**; its whole range goes up once at
  creation (`fill`).
- Thereafter **title-side hooks** call `written(address, len, event)` with each
  range **the title itself announces** as written. The bytes are taken into
  upload memory on the caller's thread and a copy is queued.
- Before each host submission the queued copies go to the copy queue and the
  submission waits on them.
- **"Nothing comes back from the card and nothing is compared."** Ranges the
  card alone writes (the title's frame heaps 4 and 5, `cards_own`) are never a
  copy destination.

The substitution is the whole point: **the title's own write announcements
replace page-guard diffing.** No guards means no protection changes, no
write-watch queries, and no refresh walk — the three costs that make up our
frame.

It also ships its own correctness check: `LARP_HEAP_CHECK=1` keeps a model of
every byte queued and compares it against title memory at each flip and at each
list submission, reporting any range that differs. A port can be validated
rather than trusted.

## 4. It is portable to us — same executable

`heapfeed` depends on hooks into the title's code, and
`crates/larp-game/src/hooks.rs:1` says *"Offsets are for one exact
executable."* So the question is which executable:

| | build hash |
|---|---|
| CNF (`hooks.rs:1210`, `lib.rs:26`, `mips.rs:262`) | `b99f876b74d4a77f03af5f878223b27bd647b5c35a79d5decd9f716504239e93` |
| mandy (`leonida-loader/src/hooks.rs:14`) | `b99f876b74d4a77f` |

**The same build.** CNF's hook RVAs apply to the executable we run. That turns
this from "a good idea in another project" into a port with known addresses.

And we are better placed than CNF's authors were: we have **100% of `.text`
decompiled and greppable**, so every hooked function can be read and verified
before a byte is detoured.

## 5. On the "8 GB / 32 fps" claim itself

Treat it with care; it does not survive contact with the repo:

- **The repo claims ~10 GB, not 8 GB** (`faq.md:7`). Every "8 GB" string in the
  docs is guidance for 8 GB **VRAM** cards (RTX 3070 / 4060 / 4060 Ti), e.g.
  `stream_budget = 2500`, not a report of system RAM usage.
- The one RAM number it does give, *"saving ~11.7 GB of system RAM"*, is
  attributed to disk-backed PSO release and is a **counterfactual** — savings
  against keeping all ~95,000 PSOs resident, with no run, no hardware and no
  before/after. Our box reports 36,886 MB free and `0 under pressure`, so that
  mechanism is moot here.
- **No fps figure appears in the repo at all.** "32 fps average" is a community
  report, and CNF is **Windows-native** while we are Linux + Wine + DXVK. Our
  10-15 fps and their 32 fps are not measured on the same stack, so the
  difference cannot be attributed to CNF's code without a controlled comparison.

**None of that weakens §2-§4.** The heap-feed mechanism is worth having on its
own measured merits: it attacks the cost we have measured as dominant, on the
heap we have measured it on, with a precondition (`0.00 MB fetched`) we have
independently confirmed.

## 6. What to do

1. **Read the hook set.** `crates/larp-game/src/hooks.rs` names each title
   function, its RVA, and its entry bytes. Cross-check each against our
   decompile (`work/decomp_full/<rva+0x140000000>.c`) to confirm it does what
   CNF says. This is analysis only — no runs, no GPU.
2. **Port the feed behind a switch**, defaulting off, so the old path stays
   available for A/B.
3. **Validate with the equivalent of `LARP_HEAP_CHECK=1`** before trusting a
   single frame-time number. A feed that misses an announcement renders stale
   data, which is a correctness bug that looks like a graphics glitch.
4. **Then measure**: refreshes per flush, kernel-ask ms/frame, and protection-
   change ms/frame should all fall sharply; actual copies should stay ~2.4 ms.

This is a materially larger undertaking than the xmem predicate fix — 1,645
lines plus hooks, versus six lines. It is also the first thing we have found
that targets the measured bottleneck head-on rather than around the edges.
