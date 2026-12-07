# The Opus stall: a 128-slot pool in the title, and what releases it

**Date:** 2026-12-05. **Status:** mechanism recovered from the completed
decompile. Explains the observed signature end to end. The specific trigger is
not yet proven.

Recovered from `work/decomp_full/` (364,127 functions, 100% of `.text`, 1.9 GB)
by grepping for the APU imports -- Ghidra resolves import names, so the corpus
is searchable by API.

## The call sites

| function | role |
|---|---|
| `0x1443aee50` | `XApuConnect` |
| `0x144f20ad0` | enqueues **PROCESS** (`kind=3`), `frame_count=0x3c0` (960 = 20 ms @ 48 kHz) |
| `0x144f20990` | the **submission loop** -- decides whether to submit |
| `0x144f20a60` | the **gate** -- allocates a slot |
| `0x144e64eb0` | the **release** -- returns a slot |
| `0x144eaa820` / `830` / `840` | the **drain loop** -- `XApuGetResultCount` + `XApuDequeueResult` |
| `0x140048390` | enqueues RESET (`kind=5`), then `FUN_144eaa940(stream, 2)` |
| `0x144f20900` | enqueues DEACTIVATE (`kind=2`), then `FUN_144eaa940(stream, 3)` |

(`0x145f40110-150` are IAT thunks, 255-269 B, not real callers.)

## The mechanism

### 1. Submission is gated per item

`FUN_144f20990` walks a queue of pending work (array at `+8`, count at `+4`,
stride `0x28`) and for each item:

```c
cVar2 = FUN_144f20a60(stream);     // the gate
if (cVar2 == '\0') { ...; break; } // STOP, leave the rest queued
FUN_144f20ad0(_Src);               // else submit PROCESS
```

On `break` it `memmove`s the unsubmitted remainder to the front and updates the
count. **Work is not dropped, it is retained** -- which is why recovery floods.

### 2. The gate is a 128-entry slot pool

```c
undefined8 FUN_144f20a60(int stream) {
  if (slot[stream] == -1) {                 // slot[] = DAT_149ae8c98, stride 0xc
    head = DAT_149ae8b6a;                   // free-list head
    if (head != 0x80) {                     // 0x80 = 128 = POOL EXHAUSTED
      DAT_149ae8b6a = freelist[head];       // pop (DAT_149ae8b6c, u16 array)
      slot[stream] = head;
      if (DAT_149ae8c6c != 0) DAT_149ae8c6c--;   // free-count
      return 1;                             // gate OPEN
    }
    slot[stream] = -1;
  }
  return 0;                                 // gate CLOSED
}
```

**There are exactly 128 slots.** When the free list is exhausted the gate
returns 0 for every stream, `FUN_144f20990` breaks immediately, and **no PROCESS
command is submitted at all**.

### 3. Slots are returned only when the title drains a result

`FUN_144e64eb0(stream)` pushes the slot back and sets `slot[stream] = -1`. Its
callers are the **drain loop** functions, and the release is **conditional**
(`0x144eaa820:52`):

```c
count = XApuGetResultCount(conn, 0);
while (count--) {
  if (XApuDequeueResult(conn, &result) >= 0) {
    state = DAT_149ae8c90[result.stream * 0xc];
    if (state != 3 || result.kind == 2) {
      if (result.kind == 3) { ... FUN_144eaa940(stream, 4 or 5); }       // PROCESS
      else if (result.kind == 1) { ... }                                 // ACTIVATE
      else if (result.kind == 2) { FUN_144eaa970(stream); }              // DEACTIVATE -> releases
      else if (result.kind == 5 && state == 2) { FUN_144e64eb0(stream); }// RESET -> releases
    }
  }
}
```

So a slot comes back on exactly two paths:

| path | condition |
|---|---|
| RESET result | `result.kind == 5` **and** `state == 2` |
| DEACTIVATE result | `result.kind == 2` (via `FUN_144eaa970`) |

and `state` is the title's own per-stream value, written by
`FUN_144eaa940(stream, N)`: RESET enqueue writes **2**, DEACTIVATE enqueue
writes **3**.

Note the outer guard: **if `state == 3` and the result is not DEACTIVATE, the
entire body is skipped** -- no state update, no release.

## Why this matches our signature exactly

| observed | explained by |
|---|---|
| ACTIVATE **and** PROCESS both stop | the gate breaks the loop before any submit |
| stops for 50-82 s, not forever | slots come back when some stream finally resets/deactivates |
| recovery is a **flood** (28,000 decodes in one 10 s bucket) | the pending queue was retained by `memmove`, not dropped |
| leonida refuses nothing (`refused_queue_full=0`, `no_decoder=0`) | the title never submits, so there is nothing to refuse |
| no error anywhere | pool exhaustion is not an error condition in either party |
| music dies, one-shot SFX continue | this pool is Opus-only; XMA is a separate decoder on its own pump thread |

## What is NOT yet proven

That the pool actually exhausts, and why. The alternative is that the title
stops for its own reasons and the pool is incidental. Two cheap ways to settle
it, both without a playthrough:

1. **Count the lifecycle from leonida's side.** We already instrument
   `XApuEnqueueCommand`; add counters for results pushed **per kind** and for
   RESET/DEACTIVATE specifically. If RESET/DEACTIVATE results stop flowing
   before the stall, the pool starves. This is a small patch to the already
   instrumented `apu.rs`.
2. **Check result ordering.** `apu.rs:7` promises *"the order of results is the
   order of commands"*. The title's drain loop is a state machine keyed on
   `result.kind` **and** its own `state`; if leonida ever reorders or drops a
   result, the state machine can land in `state == 3` and then skip every
   non-DEACTIVATE result -- permanently, for that stream. With 128 slots and
   streams leaking one at a time, that produces exactly a slow march into
   exhaustion.

Hypothesis 2 is the more interesting one because it is a **runtime** bug rather
than a title bug, and `state == 3` is a one-way trap in the code above.

## Method note

The complete corpus makes this kind of question answerable in minutes:

```sh
D="…/work/decomp_full"
grep -rl XApuEnqueueCommand "$D"     # find call sites by API name
grep -rl FUN_144f20ad0 "$D"          # walk callers by symbol
```

The raw `full_disasm/` could not do this: it is missing a chunk entirely and has
a 6.5% instruction shortfall from linear-sweep desync.


---

# Follow-up 2026-12-06: the pool is actively managed, and release runs off teardown

Two things found after the mechanism write-up, both from the decompile.

## The pump passes a "slots are scarce" flag

`apu_submit_pending_queue` has **two** queues, pumped by `0x144f208e0`:

```c
FUN_144f20990(&DAT_149ae8c70, 0);                                 // queue 1, always
FUN_144f20990(&DAT_149ae8c80, DAT_149ae8c6c < DAT_149ae8c84);     // queue 2
```

`DAT_149ae8c6c` is the free-slot count and `DAT_149ae8c84` is a **low-water
threshold**. The second argument is the `char param_2` that triggers
`FUN_1443a7770(...)` -- a re-prioritisation pass over the queue -- at the top of
the loop. So the title itself treats the 128 slots as a scarce resource with a
documented-by-construction low-water mark. That is strong corroboration that
pool pressure is a real operating condition, not a theoretical one.

## Release is driven by object teardown, not by a timer

`apu_enqueue_deactivate` (`0x144f20900`) has exactly one caller, `0x144f20630`,
which sweeps a list (`DAT_149ae8948`, count `DAT_149ae8950`) and dispatches on a
handler pointer at `+0x70`:

```c
if (*(code **)(lVar10 + 0x70) == FUN_1456e7ce0) {
    if      (pcVar3 == FUN_144f20900) { FUN_144f20900(plVar2); }   // DEACTIVATE
    else if (pcVar3 == FUN_140092580) { ... }
}
```

This is a **deferred-destruction sweep**: objects being retired have their
handler invoked, and for audio objects that handler enqueues DEACTIVATE. Slot
release therefore rides on **object teardown**. If teardown stalls or objects
stop being retired, slots are never returned and the pool drains one stream at a
time.

`apu_enqueue_reset` (`0x140048390`) has **no direct callers** at all (it appears
in 6 files, all as an address rather than a call), so it is presumably dispatched
through the same pointer-comparison mechanism. That matters because the drain
loop's RESET release path (`result.kind == 5 && state == 2`) may therefore never
fire in practice, leaving **DEACTIVATE as the only release path**.

## What was ruled out, from leonida's side

leonida's result delivery is **correct**: all five command kinds
(ACTIVATE/DEACTIVATE/PROCESS/NOTIFY/RESET) fall through to a single
`state.results.push_back(result)` with `result.id = id`, so the kind is
preserved and ordering is global and FIFO. The earlier worry that leonida might
reorder or drop a result, trapping a stream in `state == 3`, is **not supported
by the source**.

## Instrumentation added

`patches/apu-lost-wakeup-and-instrumentation.patch` now also counts **commands
received per kind** and reports them on the watchdog's own 2 s tick and on every
"not calling the APU" warning:

```
apu watchdog: alive ... activate=N deactivate=N process=N notify=N reset=N
apu watchdog: THE TITLE IS NOT CALLING THE APU ... deactivate=N reset=N process=N
```

**The reading that settles it:** if `deactivate` stops advancing shortly before
`process` stops, the pool starved and the chain is confirmed end to end. If
`deactivate` keeps advancing while `process` stalls, the pool is not the cause
and the stall is upstream of submission -- in which case the next instrument is
the `stall.rs` / `stacks.rs` port, which says what the audio thread is actually
blocked on.
