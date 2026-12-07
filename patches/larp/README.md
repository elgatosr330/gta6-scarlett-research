# Local diagnostic patches against larp (CNF-larp)

Applied to a larp checkout at `~/tools/CNF-larp` to answer specific
questions. Neither is a fix; both are instruments. larp is GPL-3.0-or-later
(`larpcity/larp`) and these diffs are against its sources.

Build with `tools/build-larp.sh`.

## 0001-no-local-waves-switch.patch

Adds `LARP_NO_LOCAL_WAVES=1`, which makes `with_local_waves` and
`with_local_waves_any` no-ops so every console wave64 compute program takes
the form where its two host waves exchange through group memory rather than
each standing alone.

Written to test whether the square block artifact came from `wave_local`'s
documented `v_readfirstlane` shortcut (the upper host wave broadcasting its
own lane 32 where the console broadcast lane 0 of 64). **It did not** - see
`docs/square-lighting-artifacts.md`. Kept because the switch is a cheap way
to re-test anything in that family, and because it is off unless the variable
is set, so the build stays usable for normal play.

Costs ~3.8 ms of GPU wait and some frames; three shadow programs stop
translating with it on.

## 0002-ray-query-census.patch

Logs programs that keep software BVH walks instead of being converted to host
ray queries (`NOT LISTED: {n} node tests stay as software walks`), to size
the remaining conversion gap. Known limitation: it reports already-replaced
programs as NOT LISTED, so its count is an upper bound. See
`docs/ray-query-coverage-census.md`.
