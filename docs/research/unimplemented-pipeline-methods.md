# Two unimplemented D3D12.X pipeline-creation methods (device slots 0x1c8 / 0x218)

**Status 2026-12-04:** open. The title asks for pipelines through two D3D12.X
device methods that leonida does not implement, is told `E_NOTIMPL`, and
**goes without those pipelines silently**. Observed **16,384+ calls** in a
2½-minute session. This is the same *class* of failure as the Wine HLSL
compiler problem in
[wine-d3dcompiler-black-world.md](wine-d3dcompiler-black-world.md) — rendering
work dropped with nothing but a `WARN` — and is a candidate cause of remaining
visual artefacts (the intro cutscene renders but is visibly wrong).

This note recovers both descriptor layouts **from logged data alone**, to shorten
the path to implementing them.

**Confidence:** `[obs]` read from logged values · `[inf]` inferred.

---

## 1. What leonida currently does

`d3d12/crates/leonida-gpu/src/device.rs` installs a stub at vtable index 57
(`f[57] = unknown_pipeline::<0x1c8>`) and a second for `0x218`. Its own comment
states the problem and the intent:

> *"The title calls both (title+0x2477578 and title+0x24800d5) as `(this,
> description, interface id, out)`, asks for `ID3D12PipelineState`, and on
> success keeps the object `out` names and draws with it; on failure it goes
> without that pipeline, silently. What the descriptions hold is not known: the
> calls fail as they always did, with `out` null, and the first ones log the
> description's words and what its first word points at, so that the two methods
> can be written."*

The stub returns `E_NOTIMPL` and nulls `out` — deliberately, because answering
`S_OK` without making a pipeline would hand the title a garbage object. It logs
the first four calls and then each power of two, dumping 16 × 64-bit words at
`description` plus 16 words at `*description[0]`.

## 2. Observed call volume `[obs]`

One session, 2026-12-04T10:10:53→10:13:20Z, 29 dumped records (log-at-powers-of-two,
so the true call count is far higher than the record count):

| Slot | Records | Highest `calls=` seen |
|---|---|---|
| `0x1c8` | 16 | 16,384 |
| `0x218` | 13 | 2,048 |

## 3. Descriptor layout — recovered from the dumps `[obs]`

Both descriptors are **arrays of `(pointer, length)` pairs** — the shape of
`D3D12_SHADER_BYTECODE { const void* p; SIZE_T len; }`. Pointers are title-heap
addresses (`0xd4…`/`0xd8…`/`0xd9…`); word `[0]` is a host-side pointer in every
record. In several records consecutive blobs are **contiguous**
(`[1]+[2] == [3]`, `[3]+[4] == [7]`), i.e. they are slices of one packed buffer.

### slot 0x218 — 13 records, rigidly regular

| Word | Content | Observation |
|---|---|---|
| `[0]` | host pointer | 5 distinct values across 13 records — a small set of stubs/vtables |
| `[1]`,`[2]` | ptr, len | len **constant 0x1c (28)** |
| `[3]`,`[4]` | ptr, len | len **constant 0x14 (20)** |
| `[5]`,`[6]` | ptr, len | len **variable 0x140 … 0x1f9c0** (320 … 129,472 B) |
| `[7]`,`[8]` | ptr, len | len variable 0xb8 … 0x1798 (184 … 6,040 B) |
| `[9]`,`[10]` | ptr, ptr | two pointers, not a ptr/len pair |
| `[11]` | **64-bit high-entropy value** | full-range, distinct every record — a hash / cache key `[inf]` |
| `[12]` | **constant 0** | |
| `[13]`,`[14]` | ptr, len | len **constant 0x1c (28)** — same size as `[1]`/`[2]` |
| `[15]` | ptr | |

### slot 0x1c8 — 16 records

| Word | Content | Observation |
|---|---|---|
| `[0]` | host pointer | 5 distinct |
| `[1]`,`[2]` | ptr, len | len ∈ **4 distinct values**, 0x17c … 0x200 |
| `[3]`,`[4]` | ptr, len | len ∈ **4 distinct values**, 0x50 … 0xbc |
| `[5]`,`[6]` | ptr, len | len variable 0x180 … 0x4a40 |
| `[7]`,`[8]` | ptr, len | len variable 0x70 … 0x5b0 |
| `[9]`,`[10]` | ptr, len | len variable 0x140 … 0x2c0 |
| `[11]`,`[12]` | ptr, len | len variable 0x30 … 0x2f0 |
| `[13]`–`[15]` | ptr, len, ptr | **zero in 15 of 16 records** — an optional trailing blob |

All lengths are multiples of 4; the large ones are multiples of 0x40.

## 4. Reading `[inf]`

- **The two slots are genuinely different methods with different descriptors**,
  which is consistent with leonida treating them as two separate unknowns.
- **`0x1c8` carries six `(ptr,len)` blobs plus an optional seventh.** Six is the
  number of programmable stages a D3D12 graphics pipeline can carry on this
  platform (vertex/pixel/domain/hull/geometry plus mesh/amplification on the
  Xbox profile). Two of its six lengths take only four distinct values each,
  which reads as small fixed-size structures (an input layout, a root signature
  or stream descriptor) rather than bytecode, while `[6]` ranges widely like real
  bytecode. **Working hypothesis: a graphics-pipeline creation call.**
- **`0x218` carries two constant-size blobs (28 B and 20 B), one large variable
  blob, a 64-bit high-entropy key and a zero field.** The constant 28/20-byte
  blobs look like fixed descriptors; the high-entropy word is almost certainly a
  **pipeline hash** (a cache key the title computes). **Working hypothesis: a
  cached/library pipeline lookup-or-create call** — which would also explain the
  much higher call volume on `0x1c8` versus `0x218`.
- The host pointer at `[0]` dereferences to a block whose first word is a title
  code address (`0x140f764b8` = `title+0xf764b8`) followed by what disassembles
  as x86-64 (`c5 f8 …` VEX, `48 89 …`, `e8 …` call) — i.e. `[0]` is not part of
  the descriptor payload but a `this`/stub/thunk the title passes alongside.

## 5. What would finish this

1. **Read the blobs, not just their sizes.** The stub already has the pointers;
   extending it to dump the first 16–32 bytes of each blob would settle the
   biggest question immediately: does a blob begin with `DXBC` (0x43425844)?
   One `DXBC` magic confirms the whole structure is a pipeline-state descriptor
   carrying shader bytecode, and the small fixed-size blobs become identifiable
   by elimination. This is a few lines in `unknown_pipeline` and needs no game
   knowledge.
2. **Check the 28/20-byte constants against known Xbox descriptor sizes.**
   A 28-byte and a 20-byte fixed structure are small enough to brute-force
   against candidate layouts once their bytes are visible.
3. **Decompile the two title call sites** (`title+0x2477578`, `title+0x24800d5`)
   to recover the descriptor type from the construction code. *(This overlaps the
   rendering-logic decompilation workstream — coordinate before duplicating.)*
4. Only then: implement the two methods and measure what returns to the picture.

## 6. Why it matters

Pipelines the title cannot create are draws it cannot issue. Combined with the
d3dcompiler finding, this is the second confirmed mechanism by which this port
silently renders less than the game asked for — and it is invisible unless
someone reads the log. Any Linux **or Windows** user is affected: unlike the
compiler problem, this one is platform-independent.

> **Note on measurement, again:** like everything else measured before
> 2026-12-04, call volumes here were recorded in a session whose frame was
> already incomplete. The counts are valid (the calls happen regardless) but
> their *rendering* impact should be judged after the frame is otherwise whole.
