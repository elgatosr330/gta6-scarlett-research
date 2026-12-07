# Focus analysis — item #2: the audio thread chain

**Status:** complete. **Confidence:** HIGH on the core finding; MEDIUM on the exact
thread-launch mechanism (see §6).

Target: `game_scarlett_master.exe` v1.0.2.1, image base `0x140000000`.
Corpus: `work/decomp_full/<addr>.c` (364,127 functions). All addresses below are
RVA-from-image-base as used in the corpus filenames.

## 0. The answer up front

The APU pump does **not** run on the main render/frame thread. It runs on a
**dedicated, self-paced audio thread** whose main loop is `0x141e95040`. That loop
paces itself with `QueryPerformanceCounter` + `Sleep` (and, in one mode, a pure
CPU spin-wait), and calls the per-frame audio tick on its own schedule.

This **refutes** the earlier "frame-paced mixer" hypothesis carried in the handoff:
the chain from `apu_submit_pending_queue` upward terminates at a dedicated thread
main loop, not at the game's frame update. Consequence for the leonida runtime:
leonida decodes Opus inline on *this* audio thread. A blocked render frame does not
by itself stall music; music stalls only if **this** thread blocks (full queue, GPU
sync wait, or job-system starvation). The observed "music dies, SFX continue"
symptom therefore points at the streamed-Opus/music path on this thread blocking
while SFX take a separate, shorter-lived path.

## 1. The chain (bottom → top)

```
audio_thread_main      0x141e95040   (dedicated audio thread loop; QPC + Sleep pacing)
        |  two dispatch paths:
        |-- audio_tick_sleep_wrapper  0x1443ae230   (Sleep(interval) then tick)
        |-- audio_tick_job_worker     0x14537f810   (job-system worker; seq-gated; SetEvent on last ref)
        |            both converge:
audio_system_tick      0x1406d8da0   (per-frame audio system update)
apu_process_frame      0x144f20630   (per-frame APU pump; stream ring + AVX2 compaction)
apu_pump_queues        0x144f20950   (drains the two pending queues)
apu_submit_pending_queue 0x144f20990 (walks pending work, stride 0x28; gate per item)
```

## 2. Per-function detail (required format)

### `0x144f20990` — `apu_submit_pending_queue`  *(already solved in the brief)*
- **Purpose:** walks a pending-work queue (item stride `0x28`); calls the slot gate
  per item; on a `0` return **breaks** and `memmove`s the remainder to the front.
- **Callees:** `apu_slot_acquire` (`0x144f20a60`).
- (See brief table for the full APU set.)

### `0x144f20950` — `apu_pump_queues`  (size 59 B)
- **Purpose:** drains **two** pending queues in order.
- **Body (observed):** `FUN_144f20990(&DAT_149ae8c70, 0)`; then if
  `g_apu_free_count` (`DAT_149ae8c6c`) != 0 →
  `FUN_144f20990(&DAT_149ae8c80, DAT_149ae8c6c < DAT_149ae8c84)`.
- **Callers:** `apu_process_frame` (`0x144f20630`).
- **Constants / globals:** queue heads at `DAT_149ae8c70` (unconditional) and
  `DAT_149ae8c80` (gated by free-slot count); `DAT_149ae8c6c` = free count;
  `DAT_149ae8c84` = a limit compared against the free count.
- **Queue-globals note (resolves the handoff discrepancy):** the brief's "pending
  work stride `0x28`, slot table `DAT_149ae8c98`" describes the *item* layout and the
  per-stream slot map used inside submit/enqueue. The two *queue heads* are at
  `c70`/`c80`. Both statements are consistent: `c70`/`c80` = queue heads,
  `c98`+ = per-stream slot/state maps. No contradiction.

### `0x144f20630` — `apu_process_frame`  (size 682 B)
- **Purpose:** the per-frame APU pump.
- **Body (observed):** (1) calls `apu_pump_queues`; (2) iterates a ring of stream
  objects — count = u16 `DAT_149ae8950`, pointer array at `DAT_149ae8948` — per
  stream: vtable check `obj+0x70` vs `FUN_1456e7ce0`, then method at `vtable+0x10`
  (special-cased: `FUN_144f20900` = `apu_enqueue_deactivate`, and `FUN_140092580`);
  (3) state transitions on `vtable[0]` (`FUN_145e136d0` → swap to vtable
  `PTR_FUN_1465f4730`, free internal buffer, `FUN_144f208f0(obj)`; `FUN_145f0b8a0`
  → swap to `PTR_FUN_1465f4fc0`; else `vtable[0](obj, 0)`); (4)
  `FUN_140093420(DAT_149ae8938, obj)` = arena/registry vtable[2] dispatch; (5)
  LOCK/UNLOCK decrement of `DAT_149ae8930` (active-stream count); (6) **AVX2 ring
  compaction** (`vpmaskmovq`, 4 qwords/iter) shifting remaining entries down after
  removal.
- **Callers:** `audio_system_tick` (`0x1406d8da0`).
- **Constants / globals:** stream-ring count `DAT_149ae8950` (u16), ring array
  `DAT_149ae8948`, active count `DAT_149ae8930`, registry `DAT_149ae8938`.

### `0x1406d8da0` — `audio_system_tick`  (size 980 B)
- **Purpose:** per-frame audio-system update; takes the large audio-system object
  (`param_1`, ≥ ~`0x3ce00` bytes).
- **Body (observed):** `FUN_1455945b0()`; loop over N objects of stride **`0x820`**
  (count at `param+0x14`) calling `FUN_144d9f630`; `FUN_1443a6b40(param)`; gated on
  byte `param+0x79bf & 1 == 0`: per-sub-object loop stride **`0x600`** (count at
  `param+0x2a8`) with state check `(4 < uVar6) || ((0x19U >> (uVar6 & 0x1f)) & 1) == 0`
  → `FUN_144da9500`; **calls `thunk_FUN_144eaa840()` = `apu_drain_results`** (from the
  brief's solved table); `FUN_144da42e0()`; more `0x600`-stride loops with per-slot
  counters at `param+0x1230` and index tables at `param+0x240` / `param+0x12d8`;
  stride-`0x820` loop calling `FUN_144e59680`. Tail: for each of count@`0x14` objects,
  copy field `0x7dc` → `0x30 + i*4` and call `FUN_144e4c8a0`; if byte `param+0x2a8 != 0`,
  loop stride `0x600` (count @ `param+0x2a8`) calling `FUN_144e94fd0`; increment
  `param+0x2a9` (frame counter); `FUN_145148d00(param)`; `FUN_144ecea30(param+0x2cc)`;
  **`FUN_144f20630()` = `apu_process_frame`**; store accumulator → `param+0x2aa`;
  vtable dispatch `(**(code**)(*param_1 + 0x80))(param_1)`. Else-branch: zero
  `0x400 × (count @ param+0x1544)` bytes via `FUN_1443a6d50(param+0x2a3)`. Finally
  `FUN_1455945c0()`.
- **Callers:** `audio_tick_sleep_wrapper` (`0x1443ae230`) and
  `audio_tick_job_worker` (`0x14537f810`).
- **Constants / object layout:** sub-object stride `0x820` (count @ `+0x14`);
  stream stride `0x600` (count @ `+0x2a8`, a byte); frame counter `+0x2a9`;
  per-slot counters `+0x1230`; index tables `+0x240` / `+0x12d8`; zero-table count
  `+0x1544` (set to `0x10` at init → 256 slots × `0x400` = `0x40000` B); state byte
  `+0x79bf`.

### `0x1443ae230` — `audio_tick_sleep_wrapper`  (size 215 B)
- **Purpose:** sleep-for-interval then run one audio tick (the direct-thread path).
- **Body (observed):** vtable+`0x70` pre-hook on the audio object; one-shot setup —
  link a small struct at `&DAT_149ae9988` into a list, set in-use flag
  `DAT_149ae9a04 = 1`, LOCK counter++ UNLOCK (`DAT_149ae9a00`), store the object at
  `_DAT_149ae99b8`, `FUN_1450f6bb0(&DAT_149ae9990)`, **`Sleep(DAT_149ae9988)`**;
  cancellation check (if counter changed → cleanup `FUN_1401784d0(DAT_149ae9a10)`,
  skip the tick); else **`FUN_1406d8da0(param_1)`**; vtable+`0x78` post-hook.
- **Callers:** `audio_thread_main` (`0x141e95040`).
- **Constants / globals:** sleep interval `DAT_149ae9988` (set to `2` at init, §3);
  in-use flag `DAT_149ae9a04`; generation counter `DAT_149ae9a00`; refcount
  `DAT_149ae9a08`.

### `0x14537f810` — `audio_tick_job_worker`  (size 80 B)
- **Purpose:** job-system worker that runs the audio tick with sequence gating and
  completion signaling (the scheduled-job path).
- **Body (observed):** `param_1` = job descriptor (`+0x20` owner object, `+0x28`
  audio object, `+0x30` sequence number); LOCK: if `seq == *(owner+0x78)` (expected)
  → `*(owner+0x78)++`; UNLOCK; if matched → **`FUN_1406d8da0(audio_obj)`**; clear flag
  `owner+0x7c = 0`; LOCK: read refcount `*(owner+0x80)`, decrement; if it was
  `0x80000001` (sentinel for "last reference") → **`SetEvent(owner+0x88)`**; UNLOCK.
- **Callers:** none as a direct call — **registered by address** in the audio-system
  init (`0x1443a6420`, §3): `_DAT_149ae9990 = FUN_14537f810`.
- **Constants:** refcount sentinel `0x80000001`; expected-seq field `owner+0x78`;
  completion event `owner+0x88`.

### `0x141e95040` — `audio_thread_main`  (size 1561 B)  ← the thread entry
- **Purpose:** the dedicated audio-thread main loop; self-paced.
- **Body (observed):** sets running flag `param+0x3ce98 = 1`; takes a QPC reading;
  loops **while `(param+0x3ce99) & 1`** with several pacing modes selected by flags at
  `param+0x3cea8 / 0x3cebb / 0x3cdfa / 0x3dd84 / 0x3cdf9` and globals
  `DAT_149aea330 / DAT_149aea331`:
  - **Mode A** (`param+0x3cea8 & 1`): gate `FUN_145594650(lVar2)` → tick; sleep =
    `clamp(QPC_delta × DAT_14615a160 × DAT_149e4f5c4 + DAT_14617ce18, 0, DAT_14617cdf8)`.
  - **Mode B** (`param+0x3cebb & 1 == 0`): sub-modes —
    - `local_f1 == 1`: one-shot tick;
    - `param+0x3cdfa == 1`: tick with a `200` ms cap (`*(int*)(param+0x3dd7c) = 200`);
    - `param+0x3dd84 == 1`: **pure CPU spin-wait**
      `for (; DAT_145fc6ed0 <= dVar11; dVar11 += DAT_14615f378) {}` then tick, no Sleep;
    - `param+0x3cdf9 == 1`: periodic — wait until elapsed ≥ `DAT_14617ce00`, tick, clamped sleep;
    - default: **frame-interval cap** — if `(now − _DAT_149aea4d0) × DAT_149e4f5c4 <= DAT_14615aa90`
      skip the tick (i.e. tick at most every `DAT_14615aa90` s); else decrement
      `param+0x3dd7c`, gate `FUN_1443ae580(lVar1)` → tick, `FUN_1443ae7b0(param)`, clamped sleep.
  - **Mode C** (`param+0x3cebb & 1`): unconditional tick every iteration + state reset.
  - `Sleep(dwMilliseconds)` at the end of most paths; clears running flag on exit.
- **Callers:** none visible in the corpus (no call sites, no address references in any
  `.c` file — only its own outgoing edges in `_edges.tsv`). See §6.
- **Constants / globals:** QPC→seconds scale `DAT_149e4f5c4`; max-sleep clamp
  `DAT_14617cdf8`; min-tick interval `DAT_14615aa90`; spin-wait params
  `DAT_14617ce00` (start) / `DAT_145fc6ed0` (threshold) / `DAT_14615f378` (increment);
  sleep scale `DAT_14615a160`, offset `DAT_14617ce18`; ms-cap counter `param+0x3dd7c`
  (`200`); running flags `param+0x3ce98 / 0x3ce99`; last-tick QPC stamps
  `_DAT_149aea4c8 / _DAT_149aea4d0`.

## 3. Audio-system init — `0x1443a6420` (size 510 B)

Where the two dispatch paths are wired up:
- Reads driver setting **`"driverSettings_NumFrameBuffers_Gen9"`** via
  `FUN_14580f960`, default **`300`**; buffer size = `NumFrameBuffers + 0xdc`
  (or `+ 0xc4` if `DAT_14aa31c56 == 0`) → `FUN_1420cd810(param+0x29e, size)`.
- **`DAT_149ae9988 = 2`** (the sleep interval used by the wrapper),
  **`_DAT_149ae9990 = FUN_14537f810`** (registers the job worker as the callback),
  `_DAT_149ae999c = 0x1006`, `_DAT_149ae9998 = 0x3000000`.
- Allocates a `0x4000` (16 KB) zeroed buffer + a `0x60`-byte object;
  `FUN_144ee9870` / `FUN_144ee9ae0(lVar4, buf, 0x4000, 1, 1)` — ring/event-queue setup;
  stored at `DAT_149ae9948`.
- `param+0x2a8 = stream count` (the `param_2` argument);
  `*(uint*)(param+0x1544) = 0x10` (→ the 256-slot × `0x400` zero-table in the tick's
  else-branch); `param+0x1555 = 1` (enabled flag).

## 4. Thread-pool factory — `0x1455e86a0` (size 1104 B)

General-purpose worker-thread creation (context for how the audio thread is launched):
- `CreateThread(NULL, 0x10000 /*64 KB stack*/, FUN_1455e8b00, param_1, 0, out_tid)` —
  **worker entry point is `FUN_1455e8b00`**.
- Crash-dump support: `LoadLibraryW("dbghelp.dll")` → `MiniDumpWriteDump`;
  `LoadLibraryW("rpcrt4.dll")` → `UuidCreate`.
- Two `CreateSemaphoreW(0, 1)` handles stored at `param+0x23 / +0x24`.

## 5. Why this matters for the leonida runtime (the actual problem)

- leonida decodes Opus **inline on whatever thread calls it**. We have now established
  that caller is a **dedicated, self-paced audio thread** (`0x141e95040`), not the
  render/frame thread. So a slow/blocked *render* frame does not directly starve music.
- Music therefore stalls only if **this** thread blocks: a full APU slot pool (the
  `g_apu_free_count == 0` gate in `apu_pump_queues`), a GPU-sync wait, or job-system
  starvation of the `0x14537f810` worker. The "music dies, SFX continue" symptom is
  consistent with the streamed-Opus/music path on this thread blocking while SFX take a
  separate shorter-lived path.
- The spin-wait mode (`param+0x3dd84 == 1`) burns CPU to hit an exact cadence — under
  leonida's heavy per-frame cost, if the audio thread is ever scheduled onto a starved
  core, that mode amplifies the stall. Worth a runtime probe of which mode is active.

## 6. Confidence and open items

- **HIGH:** there is a dedicated self-paced audio thread; the pump chain terminates at
  `0x141e95040`, not the frame loop. The loop shape (running flags, QPC + Sleep,
  spin-wait mode) is unambiguous.
- **MEDIUM:** the exact launch mechanism for `0x141e95040`. It has no visible call
  sites and no address references in any decompiled `.c` file, so it is registered as a
  worker task / thread entry via a data pointer table (or indirect dispatch) that Ghidra
  did not surface as a constant. The pool factory `0x1455e86a0 → FUN_1455e8b00` is the
  likely vehicle, but the specific registration row was not located in this pass.
- **Open (feeds item #3):** confirm whether the WASAPI mixer (`GetBuffer` /
  `ReleaseBuffer`) is fed from *this* audio thread or from the render thread — that
  decides whether the frame-interval cap (`DAT_14615aa90`) can indirectly pace audio.

## 7. Method note

Traced strictly upward by grepping the corpus for each function's address as a call
(`grep -rl "FUN_<addr>(" .`), reading every file in full, and cross-checking
`_edges.tsv` / `_data.tsv`. No decompiled source text is reproduced here — addresses,
sizes, constants, and inferred roles only (DMCA-safe).
