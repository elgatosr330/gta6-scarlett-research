# Verifying CNF's heap-event hooks against our decompile

**Date:** 2026-12-06. **Status: verified.** No runs, no GPU — analysis only.

Prerequisite for porting `heapfeed` (see
[heapfeed-the-frame-time-target.md](heapfeed-the-frame-time-target.md)). The
feed replaces page-guard diffing with **the title's own announcements that a
range was written**, delivered by 18 detours into title code. Those detours are
per-build RVAs — `crates/larp-game/src/hooks.rs:1` says *"Offsets are for one
exact executable"* — so before porting anything, the addresses had to be checked
against the executable we actually run.

## Check 1 — same build

| | blake3 |
|---|---|
| CNF (`hooks.rs:1210`, `lib.rs:26`, `mips.rs:262`) | `b99f876b74d4a77f03af5f878223b27bd647b5c35a79d5decd9f716504239e93` |
| mandy (`leonida-loader/src/hooks.rs:14`) | `b99f876b74d4a77f` |

Same prefix, same executable.

## Check 2 — every RVA is a function start in our decompile

`VA = RVA + 0x140000000`, checked against `work/decomp_full/<va>.c`:

| hook | RVA | VA | decompiled size |
|---|---|---|---|
| `writeback` | `0x4e4b670` | `0x144e4b670` | 272 B |
| `flip` | `0x26784b0` | `0x1426784b0` | 1,525 B |
| `enqueue_lists` | `0x2a42d0` | `0x1402a42d0` | 5,740 B |
| `enqueue_batch` | `0x607530` | `0x140607530` | 4,166 B |
| `discard_batch` | `0x1f6130` | `0x1401f6130` | 3,867 B |
| `kick` | `0x57300` | `0x140057300` | 3,180 B |
| `kick_async` | `0x94460` | `0x140094460` | 3,300 B |
| `end_phase_submit` | `0x60780` | `0x140060780` | 335 B |
| `material_create` | `0x4f966a0` | `0x144f966a0` | 2,400 B |
| `material_set_param` | `0x4f96890` | `0x144f96890` | 2,666 B |
| `material_copy_param` | `0x12808c0` | `0x1412808c0` | 2,945 B |
| `material_set_texture` | `0x4f669b0` | `0x144f669b0` | 1,641 B |
| `material_rebuild_textures` | `0x249a790` | `0x14249a790` | 3,598 B |
| `material_bind` | `0x4da8bd0` | `0x144da8bd0` | 2,960 B |
| `hit_record` | `0x4ee0570` | `0x144ee0570` | 17,838 B |
| `record_rebuild` | `0x4f3f640` | `0x144f3f640` | 2,939 B |
| `drawpacket_build` | `0x35a3b80` | `0x1435a3b80` | 25,746 B |
| `view_finish` | `0x31890` | `0x140031890` | 1,951 B |
| `prepare` | `0x200e050` | `0x14200e050` | 971 B |
| `line_play` | `0x1aa9bb0` | `0x141aa9bb0` | 14,468 B |
| `prepare_sound` | `0x2a9b810` | `0x142a9b810` | 1,127 B |
| `prepare_with_dsp` | `0x2a9c100` | `0x142a9c100` | 2,573 B |
| `select` | `0x8317a0` | `0x1408317a0` | 1,689 B |

**23 of 23 land exactly on a function boundary.** Our decompile enumerates
364,127 functions; on a different build most of these would land mid-function or
nowhere. (The last few rows come from neighbouring hook tables caught by the
same scan — `heap_events` itself installs 18, per `ORIGINALS: [AtomicUsize; 18]`
in `apps/larp/src/heap_events.rs`. They are listed because they verified too.)

## Check 3 — the code does what CNF says it does

### `writeback` @ `0x144e4b670`

CNF: *"`xmem_cache_writeback_range(address, len) -> u64`: the only cache
write-back form for R4; [address, address + len) is final at the call (**a len
of 0 still writes one line back: empty**)."*

```c
void FUN_144e4b670(ulonglong param_1, longlong param_2) {   // (address, len)
  uVar1 = param_1 & 0xffffffffffffffc0;         // align down to a 64 B cache line
  do {
    xsaveopt(uVar1, 0x200);                     // Ghidra's mis-mnemonic for CLWB
    uVar1 = uVar1 + 0x40;                       // one cache line per step
  } while (uVar1 <= param_2 + -1 + param_1);    // through address + len - 1
}
```

Three separate confirmations in thirty bytes:

1. It is a cache write-back over exactly `[address, address+len)`.
2. The **do/while** means a `len` of 0 flushes one line — the subtle behaviour
   CNF documents, which nobody writes down without having read this function.
3. CNF's published entry bytes `48 8D 44 0A FF` decode to
   `lea rax,[rdx+rcx-1]` — the `param_2 - 1 + param_1` end address in the loop
   condition.

(`xsaveopt` is a Ghidra mnemonic error: `CLWB` is `66 0F AE /6` and `XSAVEOPT`
is `0F AE /6`, the same opcode group distinguished by a prefix.)

### `flip` @ `0x1426784b0`

CNF: *"`frameheap_flip()`: moves each frame heap to its next buffer (new base,
cursors reset)."*

```c
uVar2 = (DAT_1477ae304 + 1) % DAT_1477ae280;           // index = (index+1) % count
DAT_1477ae304 = (char)uVar2;
_DAT_1477ae310 = *(u64 *)(&DAT_1477ae1d0 + uVar2 * 8); // new base from a table
```

repeated for byte indices `0x1477ae304`..`0x1477ae309` — **six frame heaps**,
each with its own index, buffer count, base table and live base. Round-robin to
the next buffer, new base installed. Matches, and is consistent with CNF's
`cards_own` referring to "the title's frame heaps 4 and 5".

Entry bytes `0F B6 05 4D 5E 13 05` = `movzx eax, byte [rip+0x05135E4D]`, the
byte index load that opens the function. Matches.

## Globals this names, for the labelling pass

| symbol | meaning |
|---|---|
| `DAT_1477ae304`..`309` | `g_frameheap_index[0..6]` — current buffer index, one byte each |
| `DAT_1477ae280`,`284`,`288`,`28c`,`290`,`294` | `g_frameheap_buffer_count[0..6]` |
| `DAT_1477ae1d0`,`1e8`,`200`,`218`,`230` | `g_frameheap_base_table[n]` — base per buffer |
| `DAT_1477ae310`,`318`,`320`,`328`,`330` | `g_frameheap_base[n]` — the live base |

## Verdict

The hook set is **valid for our executable** and its documentation is
**accurate to the code**. CNF's authors read the same functions we can now read.
The port is therefore a software-engineering task, not a reverse-engineering one.

What is still unverified: the remaining 16 hooks' semantics (two were spot
checked), and whether leonida's own structures can accept the feed without
wider surgery. Neither needs a GPU to establish.
