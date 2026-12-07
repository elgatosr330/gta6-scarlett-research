# Paged (WC) Arena — vtable resolution, slot `+0x30`

**Resolves the handoff blocker.** The prior session flagged that the virtual method dispatched by
`uma_arena_alloc_worker` (`0x142219620`) lived at vtable slot `+0x30`, and that this "blocks safe
slot-targeted patching" because the target address had no decompile file. This note resolves it:
the slot is a **cheap state-guard**, not an allocator, so (a) it does not block patching and (b) it
proves the arena alloc path is *not* where per-frame cost lives.

All addresses are `game_scarlett_master.exe` v1.0.2.1, image base `0x140000000`. Evidence: raw PE
bytes read directly from the binary (vtable + code) and cross-checked against the decompile corpus
(`work/decomp_full/<addr>.c`). No game content reproduced here.

## 1. Why this address had no `.c` file

Ghidra did **not** carve `0x14221a690` as a function start:

- `_index.tsv` has functions at `…14221a620`, `…14221a6b0`, `…14221a6e0` — **nothing at `…14221a690`**.
- `FUN_14221a620` is only **108 bytes** (`0x14221a620..0x14221a68C`).
- So `0x14221a690` sits in a **28-byte uncarved gap** (`0x14221a68C..0x14221a6AF`) between two carved
  functions. The vtable points into the middle of that gap — Ghidra treated it as a label, not a start.

Reading the raw bytes at that address (capstone x86-64) yields a clean, self-contained routine ending
in `ret` + `int3` padding, which is why it was never carved: its prologue is not the MSVC pattern Ghidra
anchored on in this region.

## 2. The vtable (proven — raw bytes at VA `0x1461883a0`, raw offset `0x61871a0`)

The paged-arena vtable stores **absolute VAs** (not RVAs). This is the same class installed by
`uma_arena_paged_ctor` (`0x145b1a7d0`) for the **write-combined streaming arena** `&DAT_1471c2808`
(see [wc-heap-consumers.md](wc-heap-consumers.md)).

| slot | target VA | resolved role |
|---:|---|---|
| `+0x00` | `0x14221a620` | **`arena_alloc`** — the real allocator (returns a pointer) |
| `+0x08` | `0x140bb7060` | (not resolved this pass) |
| `+0x10` | `0x1453ea000` | (not resolved this pass) |
| `+0x18` | `0x140004380` | (not resolved this pass) |
| `+0x20` | `0x140004810` | (shared with `+0x58`) |
| `+0x28` | `0x14005a0f0` | (not resolved this pass) |
| **`+0x30`** | **`0x14221a690`** | **`arena_state_guard`** — predicate, `int3` on failure |
| `+0x38` | `0x1422106a0` | (not resolved this pass) |
| `+0x40` | `0x14221a6b0` | (not resolved this pass) |
| `+0x48` | `0x145092470` | (not resolved this pass) |
| `+0x50` | `0x1413a42b0` | (not resolved this pass) |
| `+0x58` | `0x140004810` | (same as `+0x20`) |

## 3. Slot `+0x30` = `arena_state_guard` (proven — full disasm of `0x14221a690`)

```
0x14221a690:  mov   eax, dword ptr [rcx + 0x4c]        ; N = this->field_4c (u32 index/count)
0x14221a693:  test  rax, rax
0x14221a696:  je    FAIL                                ; if N == 0            -> int3
0x14221a698:  mov   rcx, qword ptr [rcx + 0x40]         ; base = this->field_40 (page/slot array)
0x14221a69c:  lea   rax, [rax + rax*4]                  ; rax = N * 5
0x14221a6a0:  test  dword ptr [rcx + rax*4 + 8], 0x3ffffff  ; (base[N].word@+8) & 0x3fffff f
0x14221a6a8:  je    FAIL                                ; if that 22-bit field == 0 -> int3
0x14221a6aa:  ret                                       ; success (no trap)
FAIL(0x14221a6ab): int3                                 ; compiled-in debug-break on failure
```

Decoded semantics (`this` = `rcx`, the arena object):

- Reads a u32 index/count `N = [this+0x4c]`; **fails if `N == 0`**.
- Reads an array base `[this+0x40]`; element stride is **20 bytes** (offset computed as `N*5*4 + 8`).
- Fails unless the dword at `base[N]+8`, masked to its low **22 bits** (`0x3ffffff`), is non-zero.
- On success it simply returns; on failure it hits a **compiled-in `int3`** (a debug assertion that
  ships in this build).

So slot `+0x30` is a **state validator / guard**, not an allocator: it takes no size/alignment that
produces memory, returns nothing usable, and traps if the arena's page table looks wrong. Cost is a
couple of loads + a test — negligible per call.

## 4. Slot `+0x00` = `arena_alloc` (proven — full disasm of `0x14221a620`)

This is the method that actually hands out memory:

```
EnterCriticalSection(&DAT_1471bfa88)                    ; call 0x140004b40
r8 = (param_3 ? param_3 : 0x10)                         ; size, default 0x10
rdi = max(1, param_2)                                   ; align/count, min 1
rax = FUN_1410ca6d0(this + 0x38, rdi, r8)               ; core paged/bump alloc (offset or -1)
result = (rax == -1) ? 0 : ([this+0x20] + rax)          ; base pointer + offset
LeaveCriticalSection(&DAT_1471bfa88)                    ; call 0x144d9dab0
return result
```

- Inner allocator object at `this+0x38`; region base at `this+0x20`.
- Core work is `FUN_1410ca6d0` (the paged/bump body); the vtable slot only adds a lock and the
  base-offset→pointer conversion. Returns `0` on the `-1` failure sentinel.

## 5. The worker `uma_arena_alloc_worker` (`0x142219620`) — what it really does (proven)

Raw disasm (Ghidra's decomp mis-rendered the tail as a bogus `swi(3)` indirect call; the bytes are clean):

```
push r14/rsi/rdi/rbx ; sub rsp, 0x28
lea  r14, [rip+0x4fa4fa8]        ; &DAT_1471be5d8 (lock object)
mov  rbx, rcx                    ; this
mov  rsi, r8                     ; arg3
mov  rdi, rdx                    ; arg2
call 0x140004b40                 ; EnterCriticalSection(&DAT_1471be5d8)
mov  rax, [rbx]                  ; vtable
call [rax + 0x30]                ; arena_state_guard(this, arg2, arg3)   == 0x14221a690
int3                             ; <- Ghidra stopped here; epilogue not carved
```

So the worker is a **guarded dispatch of slot `+0x30`** under lock `DAT_1471be5d8` — it validates arena
state, it does *not* itself allocate. Two caveats:

- **Ghidra truncated this function at the trailing `int3`** (carved size 49). There is no visible
  `LeaveCriticalSection`/epilogue in the carved body, so the true function almost certainly continues
  past `0x142219650`; the unlock lives in the un-carved tail. (Same bad-carve pattern as §1.)
- The name `uma_arena_alloc_worker` is therefore a **misnomer** carried from the prior session: it is
  better read as *"call paged-arena method `+0x30` under lock"*, i.e. a guarded state check, not an
  allocation entry point.

## 6. Why this matters for the perf goal (inferred, high confidence)

1. **The arena alloc path is cheap.** Both relevant slots are a handful of loads/stores plus one core
   call (`+0x00`) or nothing at all (`+0x30`). Neither explains ~5 GB/frame of watched traffic or the
   66–106 ms frame time. This **reinforces** the standing conclusion (see [memory-xmem.md](memory-xmem.md),
   [streaming-refresh-consumers.md](streaming-refresh-consumers.md)) that the per-frame cost is
   **leonida-side page/write-tracking**, not a title-binary allocation defect.
2. **Slot-targeted patching is unblocked.** We now know exactly what each of the two load-bearing slots
   does, so any future patch can target `+0x00` (alloc) vs `+0x30` (guard) deliberately instead of
   guessing at an unknown virtual method.
3. **The guard is a no-op in practice.** Because it only ever `int3`s on an invariant that the game
   maintains, patching it out would buy nothing; the interesting lever remains *coarsening what leonida
   tracks* for the WC heap base (`DAT_1471c2808`), a runtime policy change, not a title patch.

## 7. The shared page-descriptor array (observed — `arena_core_alloc` `0x1410ca6d0`)

Reading the core allocator body (`FUN_1410ca6d0`, 1280 B, called by slot `+0x00`) shows it and the
guard operate on **the same data structure**:

- An array of **20-byte (0x14) page/block descriptors** at `this+0x8` (`param_1[1]`).
- Each descriptor's dword at **+8** packs a low-**22-bit** field (`& 0x3ffffff`) that serves as both a
  **size/length** and a **next-free pointer**; **bit 26** (`>> 0x1a & 1`) is the free/allocated flag.
- `arena_core_alloc` is a **best-fit free-list search**: it walks the chain via those low-22-bit
  next-pointers, alignment-rounds the request as `(size + align - 1) & ~(align - 1)` with
  `align = max(4, param_3)`, keeps the best fit, takes an exact-fit fast path, and returns `-1`
  (`0xffffffff`) on failure. `this+0x30` caches the smallest block size seen.
- The guard's check — `([this+0x40][N] + 8) & 0x3ffffff != 0` — is validating **exactly this**
  descriptor array (same stride, same offset, same mask). So slot `+0x30` asserts the free-list
  invariant before/around an allocation; it is a consistency check, not memory movement.

This confirms the arena's per-allocation cost is a short best-fit walk over a small descriptor list —
cheap. It does **not** account for the ~5 GB/frame of watched traffic; that remains a leonida-side
page-tracking cost (see §6).

## 8. Confidence + DMCA

- **Observed:** vtable slot map (§2); full disassembly of `0x14221a690`, `0x14221a620`, `0x142219620`
  (§3–5); the uncarved-gap fact (§1). All read directly from binary bytes.
- **Inferred:** role names (`arena_alloc`, `arena_state_guard`), the "worker is a misnomer" reading, and
  §6's perf attribution (consistent with, but not independently re-measured here).
- **DMCA-safe:** addresses, sizes, byte patterns, API/lock-object names only. No game content, no
  binaries, no decompiled C source committed.
