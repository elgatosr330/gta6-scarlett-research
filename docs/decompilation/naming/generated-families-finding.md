# Finding: generated code families — data-reference clustering of the unnamed batch

**Date:** 2026-12-08 · **Method:** `tools/data_ref_clusters.py` over `_data.tsv`
(174,940 functions with data refs; 180 clusters ≥ 50 members covering 44,703
functions) + manual sampling of member bodies.

## Headline

A large fraction of the 247k unnamed functions are **compiler/codegen-generated
families**: identical function bodies emitted once per module or per arena,
differing only in which global they reference or which one callee they tail-call.
They cannot be named by unique-signature clustering (every member has a
different callee set because each calls its own module-local helper), but they
*can* be named in bulk by family: name the shared helpers once, then derive
`<family>_<module>` names from cluster membership.

## Corpus-wide constants (observed)

| constant | meaning | files containing it |
|---|---|---|
| `0x1ffff` / `0x20000` | 131,072 = the arena/slot count. `(idx & 0x1ffff)` masks a slot index; `idx \| 0x20000` sets a "flagged/invalid" bit | 28,174 |
| `-0x5ededf00` (0xA0212100) | a sentinel handle value compared against before dispatch | 47 |
| `0x3e0000 == 0x60000` | handle tag bits checked by the typed-handle resolver | (in resolver) |

The `0x1ffff` mask is the single most common structural constant in the binary.
Every "ring buffer index" family below is built on it.

## Families identified (sampled, observed)

### F1 — TLS context guard (cluster: 234 members, global `DAT_149f13f20`)

Each member is a 99-byte generated wrapper: alloca a 32 KB scratch buffer →
`tls_ctx_acquire` → call the module's own function → `tls_flag_set` →
`tls_ctx_release`. The five shared helpers:

| address | proposed name | role | conf |
|---|---|---|---|
| `0x144e52aa0` | `tls_ctx_acquire` | acquires per-thread context; stores at TLS+`0x10e0`; resolves module index via registry scan; sets ctx+`0x28` = index or -1 | observed |
| `0x144e52970` | `tls_flag_set` | sets TLS byte at +`0x7ae` if different; returns whether it changed | observed |
| `0x144e52950` | `tls_flag_finalize` | sets TLS byte +`0x7ae` = 2 when the flag was set | observed |
| `0x144e529a0` | `tls_ctx_release` | clears TLS+`0x10e0`; runs destructor via `thunk_FUN_144e52a00` | observed |
| `0x144e52b80` | `module_index_lookup` | linear scan of module registry (array `DAT_149ae9950`, count `DAT_149ae9958`); matches field +`0xc0` against module id; -1 if absent | observed |

299 files reference `tls_ctx_acquire`; 157/158 reference the flag pair. The
module registry (`DAT_149ae9950/958`) is the master list of modules — naming
its entries would name every F1 wrapper by module.

### F2 — ring-buffer index thunks (clusters: 270 + 143 + others, globals `DAT_14a945390`, `DAT_1499aad98`, …)

Body: `(param - *desc) / stride(desc) & mask`, sometimes `| 0x20000`. The
descriptor global is a struct `{void *base; u32 stride; …}`. Two shapes:
209-byte full accessors (F2a, one per module) and 29-byte tail-call thunks
(F2b, e.g. `0x1401bcc70` → `thunk_FUN_140054d50`). Naming the descriptor
globals (`g_ringbuf_desc_<module>`) names the whole family mechanically.

### F3 — registered-object list walkers (clusters: 260 + 230, globals `DAT_148568a78`, `DAT_149e38458`)

Body: `if (list == 0 || *(int*)(list+0xc) == (int)list[2]) return;` then a
do-while over `list[4]` (next pointer) comparing `iVar4 == 0xfffffe` sentinels.
These are "walk the registry of N objects of type T" loops, one generated copy
per object type. The `0xfffffe` sentinel terminates the walk.

### F4 — handle validity checks (cluster: 185, global `DAT_149c3b738`)

Body: `(param ^ table[param & 0x1ffff]) < 0x20000 && (table[idx] & mask) == mask`
→ generation-tag validity check for a 128K-slot handle table. This is the
" is this handle live in this arena" predicate.

### F5 — typed-handle resolver (16 callers, `0x144fca320`)

`handle_resolve_typed`: validates tag bits (`param & 0x3e0000 == 0x60000`),
extracts slot (`& 0x1ffff`), looks up a u16 slot table (`DAT_14abbeed8`,
stride `DAT_14abbeecc`), computes `base + slot*stride + 0x1068 + tag*8`
against `DAT_14abbeee8`. The `14abbee*` globals form a handle-table
subsystem also used by the vtable-dispatch cluster (144 members).

### F6 — sentinel-compare predicates (cluster: 110, global `DAT_14a922bd8`)

Body compares two ids against `-0x5ededf00` and each other, then calls
`FUN_141046ed0` and inverts the result. A generated "are these two handles
distinct and non-sentinel" predicate.

## Why this matters for the 247k unnamed batch

`unnamed-batch-profile.md` concluded the hard core (108,529 functions) needs
semantic analysis. Data-ref clustering shows a large slice of that core is
actually F1–F6 style generated code: unique *callee* sets (so signature
clustering fails) but identical *structure* and a shared data-ref signature.
The scalable naming path is:

1. name the shared helpers/globals once (this doc: 6 functions + 2 globals);
2. group remaining unnamed functions by data-ref signature (done: 180 clusters);
3. emit `<family>_<nnn>` names for cluster members, keyed by the global they
   reference — the global's own name (once known) becomes the family name.

### F1 addendum — the module registry is fully mapped (2026-12-08)

The registry (`DAT_149ae9950` array, `DAT_149ae9958` count, `DAT_149ae9960`
capacity) is a growable pointer array of 0xd8-byte module descriptors:

| address | proposed name | role | conf |
|---|---|---|---|
| `0x141d1b800` | `module_registry_register` | idempotent register(module_id): dedups via `module_index_lookup`; allocates 0xd8 descriptor; links it into two lists; stores id at +`0xc0`; grows array; appends | observed |
| `0x145e13890` | `module_registry_resize` | realloc + memcpy of the registry array; updates capacity `DAT_149ae9960` | observed |
| `0x144dcbc10` | `module_registry_get` | `descriptor + *(u32*)(desc+0xc8) * 0x28` — returns the module's ring base | observed |
| `0x1403e1500` | `module_ring_push` | pushes a 0x28-byte entry onto the module's ring; bumps count at +`0xc8` and a second counter at +`0xcc` | observed |
| `0x141d0b7a0` | `module_registry_shutdown` | zeroes array pointer + count | observed |
| `0x1443a53a0` / `0x1443a6b40` / `0x1443afc30` | `module_registry_iterate_a/b/c` | walk the registry array (TLS on-demand init in variant a) | observed |

Descriptor layout (0xd8 bytes): list nodes at +`0x00`/`+0x28`/`+0x50`/`+0x88`,
module id (u32) at +`0xc0`, ring-entry count at +`0xc8`, second counter at
+`0xcc`. The ring entries are 0x28 bytes — **the same stride as the APU pending
queue** (`apu_submit_pending_queue` walks stride 0x28), i.e. a shared job-entry
structure reused across subsystems.

Registration call sites (only 4 — the registry is closed):

| caller | module id | ring size hint | note |
|---|---|---|---|
| `0x1459c2710` (+thunk `0x1459c2700`) | `0xc0520aea` | `0x48000` (288 KB) | stores registry index at TLS+`0x10dc` |
| `0x145a9fc40` | `0xf0a244ef` | `0x18000` (96 KB) | stores index at `DAT_14aa31c48` |
| `0x145ccabb0` | dynamic (read from `DAT_149f13f20`+`0x1128`) | `0x10000` (64 KB) | stores index at param+`0x112c` |

The module ids are opaque 32-bit values — **not** RPF9 joaat hashes (verified:
`decode_hash.py` against the 1,016,449-entry dictionary returns unknown for
both). They are internal build-assigned ids; the registry is the only
name<->id authority and it lives in memory at runtime.

This also explains F1's structure: `DAT_149f13f20` is the current-module
context structure whose +`0x1128` field holds the module id; the 234 generated
wrappers each read it and pass it to `tls_ctx_acquire`.

## Open items

- ~~The module registry at `DAT_149ae9950` (F1) is the highest-leverage single
  data structure: its entries name every F1 wrapper. Find its initializer.~~
  **Done** — see F1 addendum above. The registry is closed (4 registration
  sites); module ids are opaque, so F1 wrappers can only be named by their
  ring/queue role, not by a decoded module name.
- F2 descriptor globals: confirm the `{base, stride}` layout by reading the
  initializer of one (e.g. `DAT_14a945390`).
- The 52 zero-named clusters total only 4,756 functions; the *partially* named
  big clusters (6,580 / 2,801 / 2,656 / 2,548 members) are where bulk naming
  pays off — their named members give the family name for free.