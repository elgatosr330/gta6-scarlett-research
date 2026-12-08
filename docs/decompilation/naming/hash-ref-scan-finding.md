# Finding: RPF9 name hashes appear as immediates in the decompilation

**Date:** 2026-12-08 · **Tool:** `tools/hash_ref_scan.py` · **Dictionary:** 1,016,449 unique 32-bit joaat name hashes (built from the community `ArchiveItems.txt` list via `tools/make_name_dict.py`; dictionary kept local, not published — it is game-derived content).

## Method

Scanned all 364,130 `<addr>.c` files in `work/decomp_full/` for hex immediates,
normalized each to 8 hex digits, and checked membership against the name
dictionary. Results: `hash_refs.tsv` (address, hash, name, occurrences) and
`hash_ref_funcs.tsv` (address, distinct-hash count, sample names), both
published here.

## Result

- **809 functions** reference at least one known resource-name hash; **949**
  (function, hash) pairs total.
- The multi-hit functions are semantically coherent, which proves these are
  real references and not random dictionary collisions:
  - `0x141e7e330` → `fishing | parachute | water | melee | phone` (a category enum)
  - `0x1404fbb70` → `weapon | prop | bicycle | vehicle | boat`
  - `0x140cdbbe0` / `0x1422ac960` → `hud/screens/hud | hud/screens/reticle | hud/screens/compass_host`
  - `0x141233500` → `upperbodyadditivebodyblend | taskmotionhuman...` (animation task names)
  - `0x1425f3a60` → `bil_pent_outro_003..009` (cutscene asset family)
- Hit-count distribution: 723 functions × 1 hash, 60 × 2, 12 × 3, 9 × 4,
  2 × 6, 1 × 7, 1 × 8. Single-hit functions are a mix of real references and
  random collisions (a random 32-bit constant hits the dictionary with
  probability ≈ 1M / 2³² ≈ 0.023%); the multi-hit ones are certainly real.

## Why this matters

1. **It confirms the hashed-name lookup path end-to-end**: the title embeds
   32-bit joaat hashes of archive resource names directly as instruction
   immediates, exactly as `docs/formats/rpf9-name-hashes.md` predicts.
2. **It gives a naming signal for free**: any function referencing a known
   hash can be labeled with the resource family (e.g. the `hud/screens/*`
   functions are HUD screen registration code).
3. **It bounds the hashed-name surface**: only ~809 functions embed these
   hashes as immediates. Most name resolution happens at runtime through the
   lookup functions (`0x14056ec70`, `0x14056f130` per the format doc), not as
   constants — so the dictionary is far more useful for decoding *runtime*
   lookups (traced) than for static scanning.

## Caveats

- The dictionary is case-sensitive joaat with no lowercasing (verified per
  `docs/formats/rpf9-name-hashes.md`). Hashes computed by a different variant
  would not match.
- 64-bit name hashes (u64 descriptor type, `0x73bcb72dce74f11f` family) are
  not covered by this scan; the dictionary is 32-bit only.