# Handle-state table — `DAT_147c331c8` (2-bit per-handle state machine)

**Target:** `game_scarlett_master.exe` v1.0.2.1, image base `0x140000000`.
**Method:** data-ref census — `grep -rl DAT_147c331c8 work/decomp_full` returns exactly **10** functions
(the complete accessor family). Each was read directly; names below are operation-level (the *semantic*
meaning of the 2 bits is **undetermined** — see Open questions). No game content reproduced.

## What the structure is

`DAT_147c331c8` is a **base pointer to a byte-array state table**. Every accessor masks the caller's
argument with `0x1ffff` (a **17-bit handle index**, max `0x1FFFF` = 131,071 slots) and treats `0x1ffff`
as an **invalid/sentinel handle** (all readers/writers early-out when `handle == 0x1ffff`). Each table
slot is **1 byte**; the low **2 bits** are a state field (values 0–3).

A **second parallel byte table** hangs off `DAT_147c331d8` (6 refs; see below). The clear function
(`handle_state_clear_pair`) zeroes *both* tables at the same handle index, so they are a matched pair —
likely two state planes (e.g. "state" + "dirty/owned") or two generations of the same table. Exact
relationship is an open question.

The `0x1ffff` mask is **not** unique to this table — it appears in 28,174 corpus files as the generic
handle-index mask for the whole title. What makes *this* family distinct is the single shared base
`DAT_147c331c8` and the 2-bit state field.

## The 10 accessors (complete family)

| address | name | operation on `t = table[handle & 0x1ffff]` | callers | conf |
|---|---|---|---|---|
| `0x144da28f0` | `handle_state_test_eq2` | returns `(t & 3) == 2` | **1,604** | observed |
| `0x140605a00` | `handle_state_test_eq2` *(dup)* | identical body to `0x144da28f0` | 4 | observed |
| `0x144e238f0` | `handle_state_get_bit1` | returns `(t & 2) >> 1` | **1,502** | observed |
| `0x140fdfc60` | `handle_state_get_bit1` *(dup)* | identical body to `0x144e238f0` | 4 | observed |
| `0x143855c40` | `handle_state_get_bit1_guarded` | `(t & 2) >> 1`, but returns 0 when `(arg3 == 8 && arg2 == 2)` | 1 | observed |
| `0x142db3b00` | `handle_state_set_bit0` | `t = (t & 0xFE) \| (arg & 1)` — writes bit 0 | 1 | observed |
| `0x1456f0cd0` | `handle_state_set_bit1` | `t = (arg * 2) \| (t & 0xFD)` — writes bit 1 | 1 | observed |
| `0x14094d4f0` | `handle_state_clear_pair` | zeroes `tableA[h]` **and** `tableB[h]` (both `DAT_147c331c8`/`DAT_147c331d8`) | 1 | observed |
| `0x142d756f0` | `handle_table_destroy` | frees the table (`thunk_FUN_140003ab0`), clears `DAT_147c331c0/c4/c8` | 1 | observed |
| `0x142db2cc0` | `handle_table_construct` | 17,250 B fully-unrolled initializer (builds the table + companion) | 1 | observed |

Notes:
- The two **hot** readers (`test_eq2` @1,604, `get_bit1` @1,502) each have a byte-identical low-usage
  twin (`0x140605a00`, `0x140fdfc60`, 4 callers each). Duplicate helper functions across compilation
  units are normal in a title this size; the hot one is the one the codebase actually calls.
- `handle_state_test_eq2` tests **state == 2** (bit1 set, bit0 clear). `handle_state_get_bit1` reads
  **bit 1** alone. These are the only two read shapes; everything else writes.
- The guarded variant `0x143855c40` adds a caller-specific early-out (`arg3==8 && arg2==2 → 0`), i.e.
  one call site special-cases a particular (8, 2) argument pair before consulting the table.

## Companion table `DAT_147c331d8`

6 refs: `0x14094d4f0` (clear_pair), `0x140b4af30`, `0x142d75730` (sits beside destroy `0x142d756f0`),
`0x142db2cc0` (construct), `0x144e23940`/`0x144e23950` (sit beside hot reader `0x144e238f0`). The
tight address clustering (`…8f0/940/950`, `…6f0/730`) suggests these are co-located helpers for the same
table pair — candidates for the next naming pass, but not yet read.

## Open questions (logged, not blocking)

1. **Semantic meaning of the 2 bits.** State values 0–3 are read/written but their meaning (e.g.
   free/allocated/pending/invalid) is not yet established. Needs the consumers of the two hot readers.
2. **Relationship of the companion table** `DAT_147c331d8` to the primary (parallel plane? second
   generation? different granularity?).
3. **Table capacity.** The 17-bit mask implies ≤131,071 slots, but the allocated size is set by
   `handle_table_construct` (`0x142db2cc0`, unrolled) — not yet measured.

## Why this matters for the port goal

This is a **handle-validity / lifecycle state machine**, not a UMA-specific structure — so it is not a
direct patch target for the unified-memory→discrete-GPU work. It is recorded here because (a) it was a
named target in the handoff, (b) the family-naming method (census one shared data ref → read all
accessors → name by operation) is repeatable across the corpus, and (c) handle tables of this shape are
how the title tracks object lifetimes, which the streaming/refresh path ultimately depends on.