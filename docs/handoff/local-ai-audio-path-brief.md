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
