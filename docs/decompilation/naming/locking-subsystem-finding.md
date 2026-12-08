# Finding: scale of the title's spinlock subsystem — 13,476 lock-guarded accessors over 516+ lock objects

**Date:** 2026-12-08 · **Status:** observed (read directly from decompilation) · **Confidence:** high

## What this is

The acquire/release spinlock pair is **already named** in the ledger
(`spinlock_enter_reentrant` @ `0x140004b40`, `spinlock_leave_reentrant` @
`0x144d9dab0` — see [`naming-ledger.md`](../naming-ledger.md), "Locks / low-level
helpers"). This finding adds the **scale** of the subsystem and characterises the
large population of lock-guarded accessor functions that wrap the pair — new
evidence gathered this session.

| address | ledger name | role | evidence |
|---|---|---|---|
| `0x140004b40` | `spinlock_enter_reentrant` | acquire | reads `ThreadLocalStoragePointer`, caches owner thread id at TLS+0x1454 via `GetCurrentThreadId()`; if caller already owns it, bumps the recursive counter; else spins on `LOCK()` |
| `0x144d9dab0` | `spinlock_leave_reentrant` | release | decrements the recursive counter; when it hits 0, runs the release body under `LOCK()`/`UNLOCK()` (CAS loop on the owner word) |

## Scale (observed)

- **13,476** functions in the corpus call `spinlock_enter_reentrant` (`FUN_140004b40`).
- Those callers reference at least **516 distinct lock-object globals** (sampled from the
  first 2,000 callers; the true count is higher). The busiest single lock object,
  `DAT_14aad44e0`, guards **6,480** accessor functions.
- Top lock objects by reference count (sample): `DAT_14abbf350` (230),
  `DAT_14ab7f9a0` (64), `DAT_149df78b0` (55), `DAT_149a434f0` (31).

## The lock-guarded accessor pattern

The 6,480 functions guarding `DAT_14aad44e0` (and the analogous populations for the
other 515+ lock objects) all share this shape:

```
void FUN_xxx(undefined8 *param_1)
{
  if (*(int *)(param_1 + 2) < 0) {          // guard/canary check
    *(undefined8 *)*param_1 = <64-bit constant>;
  }
  spinlock_enter_reentrant(&DAT_<lock>);       // FUN_140004b40
  <body: operate on *param_1, often calling one inner function>
  spinlock_leave_reentrant(&DAT_<lock>);       // FUN_144d9dab0
  return;
}
```

These are **per-field / per-resource accessors** for a lock-protected structure. The
individual semantic name of each accessor depends on its body (which field it touches),
so they are a semantic-analysis batch, not a single mechanical name.

## Why this matters

1. **It is a high-value hub pair.** `spinlock_enter_reentrant`/`spinlock_leave_reentrant` are called by ~13.5k
   functions; naming them correctly disambiguates a large fraction of the corpus.
2. **It is a coherent naming batch.** The lock-guarded accessors cluster cleanly by
   which lock object they reference (data-ref clustering), giving ready-made batches
   for semantic analysis — one batch per lock object / protected structure.
3. **It is relevant to the UMA/discrete-GPU goal.** Critical sections around shared
   memory are exactly the kind of synchronization that behaves differently when the
   unified-memory assumption (single coherent pool) is replaced by separate VRAM+RAM.

## Method / reproducibility

- Acquire/release pair identified by reading `140004b40.c` and `144d9dab0.c` in
  `work/decomp_full/` (TLS owner-id + recursive counter + `LOCK()`/`UNLOCK()`).
- Caller population counted with `grep -rl FUN_140004b40 --include=*.c`.
- Lock-object globals extracted with a regex over the acquire call sites.

## DMCA note

Addresses, names, sizes, and API/`LOCK()`/`UNLOCK()` identifiers only. No decompiled
source, no game content, no binaries.