# Decompilation brief: the title's audio submission path

**For:** the local decompilation AI. **Written:** 2026-12-05.
**Why:** a reproducible audio failure that runtime instrumentation has narrowed
as far as it can from the leonida side. The remaining questions are all about
what the **title** does, which only the binary can answer.

Binary: `game_scarlett_master.exe`, image base `0x140000000`.

## What is already known (do not re-derive)

The runtime side is instrumented and measured. Established facts:

- The title connects to the APU with `options=1` and `commands_per_stream=2`.
  Since `RESULT_EVENT = 8`, `1 & 8 == 0`, so **no result event is created** --
  the title must **poll** for results.
- It polls continuously via `XApuGetResultCount`: ~375 calls per 2 s when idle,
  ~251 per 2 s while audio plays. It polls even with no audio work pending.
- leonida **refuses nothing**: `refused_queue_full=0`, `no_decoder=0`,
  `bad_packet=0`, `bad_arg=0` across every run.
- The failure: both `ACTIVATE` and `PROCESS` submissions **stop for 50-82 s**,
  then resume with a catch-up flood (28,000 decodes in one 10 s bucket). The
  title stops asking; leonida is idle and willing.
- Opus (`apu.dll` path) and XMA (`AcpHal.dll` / SHAPE path) are **separate**
  decoders. During the failure, music and streamed dialogue die while one-shot
  SFX keep playing -- so XMA is unaffected and only the Opus path stalls.
- It is **not** frame-rate related: reproduced at a healthy 13-15 fps
  (66-76 ms/frame) with no GPU contention.

## Import addresses (from your own `import_table.txt`)

```
xapu.dll
  0x146794140  XApuConnect
  0x146794148  XApuDequeueResult
  0x146794150  XApuDisconnect
  0x146794158  XApuEnqueueCommand
  0x146794160  XApuGetResultCount
```

Note for searching: `full_disasm/` renders calls to these as
`call qword ptr [rip + <disp>]` and does **not** resolve the absolute target, so
a plain grep for `146794158` finds nothing. Resolve RIP-relative displacements
against the instruction's own address, or work from the IAT thunks in `.rdata`.

## Command structure (confirmed against the leonida implementation)

```c
struct CommandId {        // 24 bytes
    uint32_t kind;        // 1=ACTIVATE 2=DEACTIVATE 3=PROCESS 4=NOTIFY 5=RESET
    uint32_t stream;
    uint32_t sequence;
    uint32_t options;     // bit 0 = SIGNAL, bit 2 = DEINTERLEAVED_OUTPUT
    uint64_t context;
};
// PROCESS commands extend this with:
//   void*    input;  uint32_t input_length;
//   void*    output; uint32_t output_length;
//   uint32_t first_frame, frame_count;
```

## Already decompiled (confirm, then build on)

| your file | address | what it is |
|---|---|---|
| `work/decomp/apu_enq1_140048390.c` | `0x140048390` | enqueues `kind=5` **RESET**, `options=4`; then `FUN_144eaa940(stream, 2)` |
| `work/decomp/apu_enq2_144f20900.c` | `0x144f20900` | enqueues `kind=2` **DEACTIVATE**; then `FUN_144eaa940(stream, 3)` |

Both read the stream id from `*(param_1 + 0x5b58)`, so `param_1` is an audio
object whose stream id lives at offset `0x5b58`. That offset is a good anchor
for finding the rest of the class.

`FUN_144eaa940(stream, N)` is called after both with different N (2, 3) --
likely a state-transition bookkeeping function. Worth decompiling.

## The questions, in priority order

1. **Where is `PROCESS` (kind=3) enqueued?** Neither known site does it. Find
   every `XApuEnqueueCommand` call site and classify by the `kind` written into
   the struct before the call. The PROCESS site is the one that stalls.

2. **What thread is the PROCESS site on?** Walk callers up to a thread entry
   point (`CreateThread`/`_beginthreadex` target, or a job-system worker). The
   decompiled main loop (`mainloop_top_141d39c00.c`, 1,147 lines) contains
   **zero** direct audio references, so either audio runs on its own thread or
   the main loop reaches it indirectly. Which it is matters: it decides whether
   a stalled audio path can be caused by the render path.

3. **What gates the submission?** At the PROCESS site, what condition must hold
   for the title to submit? Look for: a ring/queue depth check, a "samples
   needed" figure from the mixer, a wait on an event or semaphore, a check of
   `XApuGetResultCount`'s return. **A gate that can latch false is the bug** --
   the title stopping while leonida stays willing means the title's own
   precondition stopped being met.

4. **What does the title do with `XApuGetResultCount`?** It returns
   `results.len()` and writes the cumulative `dequeued` count to the out
   parameter. Does the title use the **return value**, the **out parameter**, or
   both -- and does it compare them against a counter of its own? A mismatch in
   which figure means what is a plausible stall: the title could be waiting for
   a number that never arrives.

5. **Where is the WASAPI mixer?** Find the `IAudioRenderClient::GetBuffer` /
   `ReleaseBuffer` sites and what feeds them. Separately: at 0.2 fps the audio
   became *chopped and distorted* while Opus decode continued perfectly, which
   points at a mixer that cannot keep the output buffer fed. Establishing
   whether that mixer is paced by the frame loop or by its own clock would
   confirm or kill that explanation.

## What a useful answer looks like

For each question: the function address, a short decompilation, the caller
chain, and the specific condition or comparison involved. Precision beats
coverage -- question 3 alone, answered properly, probably closes the bug.

---

# Addendum 2026-12-05: call sites found, and a coverage gap in `full_disasm/`

## Audio import call sites recovered by RIP resolution

`full_disasm/` renders indirect calls as `call qword ptr [rip + disp]` without
resolving the target. `FF 15 disp32` is 6 bytes, so
`target = instruction_address + 6 + disp`. Resolving all 2,457 such calls
against the audio IAT slots gives:

| import | sites | addresses |
|---|---|---|
| `XDspDisconnect` | 5 | `0x1428C7612`, `0x1441D3ED7`, `0x1441E331C`, `0x1441E6AA4`, `0x1458AB26E` |
| `XDspDeactivate` | 3 | `0x1428C75EC`, `0x1441E69C2`, `0x1441E6A29` |
| `XDspSubmitCommand` | 2 | `0x1441E30A0`, `0x1458AB248` |
| `XDspConnectWithMaximumStreamLimit` | 1 | `0x1428C765F` |
| `ApuIsVirtualAddressValid` | 1 | `0x1443AD810` |
| `AcpHalAllocateShapeContexts` | 1 | `0x1443AEA6F` |

Note the clustering: `0x1441E3xxx`/`0x1441E6xxx` holds the DSP submit and
teardown together, and `0x1458AB2xx` has a second submit+disconnect pair. Those
two regions are the DSP driver. `0x1428C7xxx` is the connect/activate side.

**No `XApuEnqueueCommand` or `XApuGetResultCount` site resolved** -- see below
for why that is a tooling artifact, not an absence.

## `full_disasm/` is NOT complete, despite the summary's "✅ COMPLETE"

Measured 2026-12-05:

| problem | detail |
|---|---|
| a whole chunk missing | **23 files, not 24** -- `text_0009_0x142401000.asm` does not exist (4 MB of `.text`) |
| chunk 0 essentially empty | `text_0000` has **16 instructions**; its range `0x140001000-0x140401000` should hold ~1.1 M |
| four more near-empty | `text_0012`: 4, `text_0013`: 2, `text_0021`: 3, `text_0023`: 1 instruction |
| total shortfall | **20,201,913 decoded** vs the summary's claimed **21,611,985** -- **6.5% missing** |

The cause is linear-sweep desync: once the sweep hits data or an invalid
opcode, instruction boundaries shift and real function starts are skipped. The
evidence is direct -- **both APU functions Ghidra already decompiled are absent
from the raw disassembly**:

- `apu_enq1` `0x140048390` -> in chunk 0000, which holds 16 instructions
- `apu_enq2` `0x144F20900` -> chunk 0019 is populated, but the nearest decoded
  addresses are `0x144F20003/005/00C/00F` -- the sweep decoded the start of the
  page and lost alignment before reaching the function

### What follows from this

1. **The six call sites above are real but the set is incomplete.** Any
   conclusion of the form "X is only called from N places" drawn from
   `full_disasm/` is unsafe.
2. **Ghidra is the right tool for question 1**, because recursive descent from
   entry points does not desync the way a linear sweep does. That is how
   `apu_enq1`/`apu_enq2` were found in the first place.
3. **Worth fixing anyway**, and cheaply: re-sweep the five empty/near-empty
   chunks seeded from known function starts (`function_entries.txt`) rather
   than from the chunk base, and regenerate the missing `text_0009`. The
   function-decompilation track does not depend on it, but any future
   call-site or xref work does.
4. The summary table should not read "✅ COMPLETE" for this row.

## Recommended priority (from the leonida side)

Not the 10 FAIL retry. Checked against our own indexes: none of the ten appears
in any hot path, none is in the top-200 by in-degree, and none is in either
queue file. For scale, of the 14,877 viable+called functions only **42 have
more than 100 callers** and the **median is 1 caller** -- so the tail of that
set is big-but-rarely-called code, which is exactly what timed out.

Order:
1. **Questions 1-3 above** (find the PROCESS site, its thread, and its gate).
   This closes a reproducible user-visible bug and is well scoped.
2. **The UMA/memory thread** -- the original goal, and where the frame-time
   work lives. Open-ended, so it benefits from being second.
3. The 10 FAIL retry only if it is genuinely free.
