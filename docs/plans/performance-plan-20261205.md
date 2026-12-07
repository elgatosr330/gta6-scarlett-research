# Plan: making GTA VI run better

**Date:** 2026-12-05. Written after the full decompile completed and after a
74-agent review of our own changes and a 56-agent review of the CNF fork.

## 1. Where the frame actually goes

Measured, from a 278 ms world frame
([smoothness-findings-20261204.md](../research/smoothness-findings-20261204.md)):

| cost | ms | note |
|---|---|---|
| shadow-page **refreshes** | ~302 | 3,961 refreshes in 27 flushes; **73% already known to copy nothing** and walked anyway, ~76 µs each |
| changing **page protections** | 128 | |
| **kernel asks** (write-watch queries) | 58 | |
| waiting for guards | 41 | |
| port-6 shared lock | 61 | |
| texture upload | 6.3-7.3 | ~180 MB/frame at ~27 GB/s — **healthy, 2-3% of frame** |
| **actual copies and fills** | **2.4** | |

(Components overlap across threads, so they do not sum to 278.)

**The frame is Wine page-tracking syscall cost. It is not bandwidth and it is
not the GPU.** Textures are not the bottleneck; do not spend sessions on
streaming.

Caveat to keep: GPU time is **not instrumented** in this build ("0.0 on the GPU"
appears even in 54 fps intervals). Any CPU-vs-GPU balance claim is inference.

## 2. Why no environment variable will fix this

Of our 12 change units, **8 have no measurable effect on this machine** (74-agent
review). Of CNF's nine reviewed dimensions, **one** survived adversarial
refutation. Two whole families were falsified outright this week:

- **All thread-priority knobs are inert.** `RLIMIT_NICE` soft=hard=0 and we are
  not in `@gamemode`, so wineserver skips `setpriority` entirely. Every
  `SetThreadPriority` returns success and changes nothing.
- **Timer granularity is fine.** Measured `Sleep(1)` = 1.055 ms under our
  Flatpak Wine, and `timeBeginPeriod(1)` changes nothing.

No `LEONIDA_*` export addresses page-tracking syscall cost. Env-var tuning is
finished as a performance strategy; what remains there is hygiene.

## 3. Why the page tracking exists — and the lever the decompile just handed us

The console gives the title one pool of memory that CPU and GPU both address.
leonida cannot do that on a discrete card, so it **shadows** title memory and
uses Win32 write-watch to learn which pages changed and need re-uploading. Every
one of those watches is a Wine syscall, and we are paying ~76 µs per refresh for
3,961 refreshes a frame, **73% of which are already known to copy nothing**.

The decompile now tells us which allocations actually need that treatment. From
[uma-call-sites-from-decompile.md](../research/uma-call-sites-from-decompile.md):

| address | role |
|---|---|
| `0x141e6c110` | core allocator — uses all six XMem entry points |
| `0x141e86440` | second core allocator |
| `0x141e1cf60` | `D3D12ConfigureVirtualMemoryX` + `XMemVirtualAlloc` |
| `0x140f2c460` / `470` | large `XMemMapPhysicalPages` paths |

with recurring flag words `0x20402000`, `0x20406000`, `0x42000`, protections
`0x21/0x23/0x27`, and physical page attributes `0x380` / `0x280`.

**Decoding those flags tells us which allocations are genuinely CPU-written and
GPU-read, and which are one-way.** A one-way allocation needs no write-watch at
all. That is the difference between tracking everything and tracking what
matters.

## 4. The plan, ranked by expected payoff

### Tier 1 — attack the refresh path directly (the 73%)

1. **Stop walking refreshes already known to copy nothing.** 3,961 refreshes a
   frame, 73% known-empty, ~76 µs each. If the known-empty ones can be skipped
   rather than walked, that is the single largest number on the board.
   *Confirm:* refresh count per flush drops while "actual copies" stays at
   ~2.4 ms, and frame time falls.
2. **Classify allocations by the decoded XMem flags and stop watching the
   one-way ones.** Needs §3 done first. This reduces the *population* being
   tracked rather than the per-item cost.
   *Confirm:* "kernel asks" ms/frame and tracked-region count both fall.

### Tier 2 — see what we are still guessing about

3. **Port CNF's `stall.rs` + `stacks.rs`** (all-thread stack dumper + stall
   watchdog, ~600 lines, pure Win32, no GPU). This is the review's top
   recommendation. It replaces inference with evidence for both the unattributed
   refresh cost and the Opus stall.
4. **Instrument GPU time.** "0.0 on the GPU" is a missing meter. Until it exists
   every CPU-vs-GPU statement is inference, including some of mine.

### Tier 3 — the title-side route (see §5)

5. Use `vipatch.rs`-style patching to reduce the title's own write-watch surface,
   once §3 says which allocations deserve it.

### Not on the list, with reasons

- Texture/streaming tuning — measured at 2-3% of frame.
- Thread priorities — inert under our Wine (§2).
- Timer granularity — measured fine (§2).
- Switching wholesale to CNF — it points Linux users at darner, has 53
  `cfg(windows)` sites, and deleted `ab.rs`, the in-run A/B harness that is the
  only honest way to measure a 2 ms effect here.

## 5. Editing DLLs and patching game functions — we already can

This was asked as a new idea; mandy already ships the machinery, which changes
the answer from "could we?" to "which mechanism, and what do we patch?"

| facility | what it does |
|---|---|
| `leonida-loader/src/vipatch.rs` (637 lines) | a working **game patch set** — patches the title's code in memory. Sites are located **by what the code does**, not by hardcoded addresses, and the bytes are leonida's own |
| `leonida-loader/src/game_actions.rs` (704 lines) | hooks the title's own cheat-handler call site and runs work through the title's **deferred-call queue** — so a patch runs where the title runs its own cheats, never on one of our threads |
| `leonida-loader/src/natives.rs` (270 lines) | finds the title's script natives **by handler shape**, no address table |
| `leonida-loader/src/thunks.rs` | generated stubs for unimplemented imports |
| CNF `larp-loader/src/callhook.rs` (340 lines, from Darner) | `call rel32` redirects and entry hooks, register/flag/xmm preserving, with an after-stub for return values — **worth porting**, it is the cleanest general hook of the three forks |

**Do it as runtime hooks, not by editing the .exe on disk.** Two reasons, both
concrete:

- `leonida-loader/src/hooks.rs` has a **BLAKE3 gate** on the title build
  (`BUILD_1_0_2_1 = "b99f876b74d4a77f"`). Our 6-patch exe fails it, which
  *silently* disables resolution levers, `PORT_DESCRIPTORS` and watchdog hooks.
  We lost a session to that once. A modified exe is a self-inflicted wound.
- Runtime hooks survive a re-dump of the game and keep the repo DMCA-clean —
  nothing game-derived is ever written to disk or committed.

**What the decompile changes:** `vipatch.rs` locates sites by behaviour because
nobody had the code. We now have **100% of `.text` decompiled and greppable by
import name**, so finding and verifying a patch site is minutes of grep instead
of a reverse-engineering session. That is what makes Tier 3 realistic.

**What not to do:** patch the title to "fix" the Opus slot pool. The 128-slot
pool (`0x144f20a60`) is the title behaving correctly; the open question is
whether *leonida* mishandles result ordering and leaks slots. Patching the title
to paper over a runtime bug would hide it.

## 6. Immediate next actions

1. Decode the XMem flag words (§3) — no runs needed, pure analysis against the
   decompile and leonida's `xmem.rs`.
2. Add per-kind result counters to the already-instrumented `apu.rs` — settles
   whether the slot pool starves, no playthrough needed.
3. Port `stall.rs` + `stacks.rs` — no GPU, ~half a day.
4. Only then: one measured A/B run per Tier-1 item, using `LEONIDA_AB` so the
   comparison is same-scene and in-run.

## 7. Update 2026-12-07 — two decompile findings that sharpen Tier 1

Both from the finished focus-area labeling; neither needs a game run to act on.

**A. The dominant arena's allocations are one-shot, not per-frame churn.**
The `(0,5)` general heap (`&DAT_147444b30`, ~1,041 accessor sites) is reached only
through a get-or-allocate chain — `uma_arena_alloc_guarded` (`0x144fac3c0`) calls a
context virtual getter first and allocates via `uma_arena_alloc_worker`
(`0x142219620`, vtable slot `+0x30`) **only when the context has no buffer and a state
flag at `arena+0x18` is set**. Seven characterized callers are all guarded one-shot
inits (one allocates a single 24 MB block). Consequence for Tier-1 #2: because these
buffers are allocated once at startup and then written through stored pointers, a
**startup-time snapshot** of which regions are CPU-written vs GPU-read-only is feasible —
long-lived init buffers that go static after setup can be unwatched. The per-frame
*writers* remain statically opaque (pointer indirection), so attributing the ~5 GB/frame
of watched traffic to subsystems still needs the runtime probe (§6 #3 / Tier-2).
See [streaming-refresh-consumers.md](../decompilation/subsystems/focus-analysis/streaming-refresh-consumers.md).

**B. The "buggy cutscene" is a leonida recheck-cadence bug, not a game defect.**
Run-log evidence: three ~54 KB texture slots (135/129/141) in fixed rotation are
re-uploaded 140× over a ~64 s intro window with `late=` climbing monotonically 1→149.
The cutscene video decodes in real time into those slots, but leonida rechecks on a
render-frame cadence (`LEONIDA_HEAP_RECHECK_EVERY`); at the port's low FPS the recheck
lags the video clock, so displayed frames are perpetually stale/jumping. Concrete
leonida-side lever: **per-frame invalidation (or a render-decoupled recheck) for slots
that advance in real time.** No game patch. See [cutscene.md](../decompilation/subsystems/focus-analysis/cutscene.md).

**Net:** both findings reinforce §1's conclusion — the cost is leonida-side tracking,
and they each convert a Tier-1/Tier-2 item from "guess which regions" to "here are the
regions / here is the cadence bug."
