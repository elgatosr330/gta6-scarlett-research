# PRIMARY LEAD: console RECTLIST emulation (2026-12-08)

Found by deep dive into larp's source after nine other candidates were
eliminated. **Not yet tested.** This is the first mechanism found that is
about rectangles *literally*, involves lighting, and was untouched by every
elimination so far.

## The mechanism

The Xbox Series console has a primitive topology the PC host does not:
a **rectangle list** (list topology 17, pipeline topology type 19). Three
vertices give three corners of a screen-aligned rectangle and **the hardware
completes the fourth**, continuing every vertex-shader output linearly into
it (`crates/larp-gpu/src/primitive.rs:1-6`,
`crates/larp-shader/src/emit/rect.rs:1-9`).

larp must synthesise that fourth corner. Two paths:

- **GPU path** - a geometry stage, `larp_shader::emit::rect_list_gs`
  (`crates/larp-shader/src/emit/rect.rs`), built per pipeline. **This is the
  path actually used in our sessions.**
- **CPU path** - `primitive::expand_rects`, used only "for a pipeline that
  could not get that stage".

### The CPU path is NOT involved — checked, not assumed

Failure to build the geometry stage logs
`"rectangle geometry stage: not made, the draws fall back"`
(`crates/larp-gpu/src/pipeline/host.rs:971`). Across all three preserved
session logs (including the full mission run): **zero occurrences.** So the
CPU path's three documented approximations - fourth vertex from vertex
*inputs* rather than vertex-shader *outputs*, unknown formats keeping v0's
value, components past the end of the vertex keeping v0's value - never
applied. That sub-hypothesis is dead.

## Why this matters: the title draws its LIGHTING as rectangle lists

From `emit/rect.rs:11-14`, larp's own observation:

> Which vertex is the corner between the other two **varies**: the title's
> full-screen rectangles come as top left, bottom left, bottom right (the
> second), **its tiled lighting as top left, bottom left, top right (the
> first)**.

So tiled lighting is drawn through this path, and the corner position is not
fixed - larp has to **infer** it.

## The fragility: exact float equality

`emit/rect.rs:158-173` picks the corner as "the first vertex that shares x
with one of the others and y with the other". `same()` is:

    /// Two floats are equal.
    fn same(s: &mut Shader, a: V, b: V) -> V {
        s.m.cmp(entry, pred::OEQ, a, b)        // exact, no tolerance
    }

and the whole test is gated on `plain` (`rect.rs:140-156`):

- `w[0] > 0`
- **all three w exactly equal** (`same`, OEQ)
- no two vertices coincident

When the test fails, `rect.rs:181-183`:

> The fourth vertex: `a + b - corner`. Integers (flat), and **three vertices
> without a corner, keep the first vertex's value; the second triangle of the
> latter is then empty.**

i.e. the rectangle degenerates to **one triangle - half the rectangle is not
drawn**. If instead the test matches the *wrong* vertex (several can satisfy
"shares x with one and y with the other" for squares or degenerate cases, and
the loop takes the first), the fourth corner is computed as `a + b - corner`
about the wrong vertex, putting the quad **somewhere else entirely**.

These are clip-space coordinates after the translated vertex shader. Any
rounding difference between RDNA2 and NVIDIA in that shader - which larp
emulates but does not guarantee bit-exactly - breaks an OEQ comparison.

## A second, self-declared unknown in the same file

`emit/rect.rs:26-28`:

> **shortcut:** that the console takes a rectangle's flat values from its
> first vertex follows from the hardware's provoking-vertex setting for
> triangles; **it is not measured on a rectangle.**

Flat-interpolated attributes on rectangles are therefore an *assumption*. If
the console provokes from a different vertex, every flat value on every
rectangle - light indices, tile ids, material codes - comes from the wrong
corner.

## Also inconsistent between the two files

`primitive.rs:3` states the hardware adds the fourth vertex at a fixed
`v0 + v2 - v1` (v1 the corner). `rect.rs:11-16` says the corner *varies* and
must be detected. Both cannot be right. If the hardware is in fact
unconditional, the geometry stage's inference can disagree with it precisely
for the tiled-lighting layout (where larp detects v0 as the corner, not v1),
and a disagreement means a differently-shaped quad.

## Why this survives all nine eliminations

It is a **topology** fault, not a shader, setting, upscaler, wave, descriptor
or tile-grid fault:

- not a replacement (`LARP_SHADER_REPLACE=0` leaves the GS path untouched)
- not a title lighting/shadow setting (those change sample counts, not topology)
- not DLSS, not the wave lowering, not the view heap
- not tile-aligned: a misplaced or halved lighting rectangle lands wherever
  the title's rect happened to be - **unquantised, varied size**, exactly what
  was measured (heights 4..27, widths 12..52, no grid)
- **bright**: it is the *lighting* path
- **every surface class**: lighting composites over everything
- **load-independent**: a 139-draw cutscene draws lighting rectangles too
- **flickering**: an OEQ comparison on computed coordinates can flip frame to
  frame

## The test

No runtime switch exists. The cheap decisive test is a **diagnostic build**:
add a counter in `rect_list_gs`'s generated code (or a CPU-side equivalent)
recording how often `plain` is false or no corner matches, then play the scene
where blocks appear. A non-zero count on frames with artifacts would confirm
it; zero would eliminate it.

A blunter confirmation, needing no rebuild: force the CPU path (which uses a
different and *fixed* rule) and see whether the artifact changes character.
There is no env var for that today, so it also needs a patch.

## Status

**Hypothesis, not a finding.** Nothing above has been measured in a running
game. It is recorded here because it is the first candidate that explains
brightness, unalignment, varied size, universality across surfaces, flicker
and load-independence *together*, and because it was invisible to every test
run so far.

---

## REFUTED sub-hypothesis: `expand_rects` wrong-corner (CPU path) — 2026-12-07

A candidate re-proposed the **CPU path** (`primitive::expand_rects`, hard-coded
`v0 + v2 - v1`) as the cause, on the grounds that larp's own `rect.rs:11-15`
says the tiled lighting's corner is the *first* vertex, not the second.
The upstream citation is genuine (Scarlight PR #182, merged 2026-11-25,
"GPU: a rectangle's fourth corner goes opposite the right angle, wherever it
is", with `VICTORY_RECT_ANY_CORNER=0`). The mechanism nonetheless fails here,
on four independent grounds:

1. **`expand_rects` is structurally unreachable for the tiled lighting.**
   `crates/larp-gpu/src/draw.rs:6779-6784`: "Indirect rectangles (the title's
   tiled lighting, 256 indirect draws a frame, makes their corners from the
   vertex number) are completed by the pipeline's geometry stage... **They
   cannot be expanded on the CPU, which does not know their count.**"
   The CPU expansion exists only in the direct `draw()` path
   (`draw.rs:6384`). ExecuteIndirect never reaches it.

2. **The tiled lighting has no per-vertex inputs to corrupt.** Corners come
   from `SV_VertexID` (same comment; confirmed by the `made_rects` test at
   `draw.rs:6788`, which keys on `!p.inputs.iter().any(|e| !e.per_instance)`).
   `rectangles()` (`draw.rs:6565-6571`) collects per-vertex layout elements
   per slot and `continue`s when empty — so `expand_rects` is called **zero
   times** and the `get(0)+get(2)-get(1)` arithmetic never touches a position.

3. **The GS path never fell back — re-verified independently.** The GS is
   attempted for *every* RECTANGLES pipeline (`pipeline/host.rs:964-971`);
   failure logs `"rectangle geometry stage: not made, the draws fall back"`.
   Occurrences in `~/.local/share/larp/logs/play-20261207-2223-clean.log`
   and `play-20261207-2223-mission-complete.log` (6.5 MB, full mission): **0**.
   Occurrences of any `"rectangles:"` refusal diagnostic: **0**.

4. **The geometry is wrong even on the candidate's own arithmetic.** With
   TL=(x0,y0), BL=(x0,y1), TR=(x1,y0), `expand_rects` emits a fourth vertex
   at `TL+TR-BL = (x1, 2*y0-y1)`. The spurious second triangle is therefore
   (TL, TR, (x1, y0-h)) — a **right triangle with a diagonal hypotenuse**,
   one tile-height above the row. The artifact is axis-aligned rectangles
   with flat interiors and hard horizontal edges, and the under-covered BR
   half would read *dark*, not bright. A uniform tile grid would also
   mis-draw **every** tile (14,400+ at 1440p with 16x16 tiles), with edges
   **on** the tile grid — against the measured 43 components and the measured
   absence of any mod-4/8/16/32/64 enrichment.

The **GS path's** fragilities (exact-OEQ corner detection, the unmeasured
provoking-vertex shortcut) remain untested and are NOT refuted by this. Only
the CPU `expand_rects` sub-hypothesis is dead — as this document already said
at line 24 before the re-proposal.

---

## REFUTED sub-hypothesis: GS-path exact-OEQ corner test broken by NVIDIA float lowering — 2026-12-07

A candidate re-proposed the **GS path's** `same()`/OEQ corner detection as the
cause, with `LARP_HOST_FLOAT`'s NVIDIA float forms (native `FMax`/`FMin`,
`legacy_mul`, `med3` clamp) named as the source of the 1-ULP divergence that
would break the equality test and halve every rectangle.

The code citations are accurate. `rect.rs:261-265` is an exact `pred::OEQ`; the
select chain at `:181-201` with no corner found does emit `(p0,p1,p2)` and the
degenerate `(p0,p0,p1)` — re-traced independently, the candidate's trace is
right. `Scarlight` PR #182 is genuine and does use a longest-side test with
NaN/tie fallback. The hypothesis still fails, on five grounds:

1. **The named knob was measurably OFF in the sessions that show the artifact.**
   `host.rs:3157` logs `"NVIDIA float forms enabled (LARP_HOST_FLOAT: ...)"`
   iff `nvidia && host_float_bits() != 0`. Both preserved logs show
   `vendor=0x10de` (so `nvidia` is true) and the adjacent **unconditional**
   `tracing::info!("host device: D3D12 device made")` once each — so INFO from
   `larp_gpu::host` is captured. Occurrences of the float-forms line:
   **0 in both**. With `nvidia` true, that forces `host_float_bits() == 0`
   (`lower.rs:2286-2311`, default `0`). The FMax/FMin, legacy_mul and med3
   paths were never applied.
2. **The supporting research doc is about the wrong runtime.**
   `docs/research/shader-translation-nvidia.md` (`HOST_FLOAT_DEFAULT =
   HOST_FLOAT_ALL`, the `hideNvidiaGpu = False` fix) describes **leonida**.
   `BASELINE.md:1-6` retired that baseline on 2026-12-07. The "lineage
   defaulted it ON" argument does not transfer to CNF-larp.
3. **"1 ULP between two vertices" is not a mechanism.** The OEQ compares two
   outputs of the *same* compiled vertex shader. FMA contraction and
   reassociation rewrite the **program**, so they apply identically to all
   three vertices; equality is preserved whenever the two vertices reach the
   shared coordinate through the same expression. `draw.rs:6779-6782` states
   the tiled lighting "makes their corners from the **vertex number**" with no
   per-vertex inputs (`made_rects` keys on
   `!p.inputs.iter().any(|e| !e.per_instance)`). Breaking OEQ needs the two
   vertices to reach one coordinate by *different* instruction sequences; no
   such shader was shown.
4. **The predicted geometry is the one the measurement excludes — and the
   cited PR says so.** A failing OEQ fails for *every* rect that pipeline
   draws (one shader, one vertex arithmetic): ~14,400 tiles at 1440p/16x16,
   on the tile grid, edges at mod-16. Measured: 43 components, no
   mod-4/8/16/32/64 enrichment. PR #182's own symptom was "**half of every
   tile** drew, and the other half of the tile before it" — every tile,
   grid-aligned. The citation argues against the claimed fit. For full-screen
   rects the lost half is a half-screen triangle, not a 12x17 px block.
5. **Shape and sign are both wrong, and flicker is unexplained.** The lost
   half is a right triangle with a diagonal hypotenuse filling 50% of its
   bounding box; the measurement's rule is **>=60% filled**
   (`square-lighting-artifacts.md:29`), so the candidate concedes it predicts
   nothing among the 43 components. The degenerate triangle *adds* nothing —
   the first triangle still draws — so the uncovered half keeps the target's
   prior value, which on an accumulating lighting pass reads **dark**, the
   wrong sign (the same argument that killed the CPU variant above). The
   "occlusion mask cleared to 1.0" rescue has no citation in larp or the
   decompile. And rect positions are pure functions of vertex/tile number in
   screen space, so the OEQ outcome is deterministic frame to frame — the
   mechanism predicts no flicker.

The OEQ test's **fragility** remains real and untested, and HOST_FLOAT being
off does not rule out every ULP source. But as an explanation of *these*
measured rectangles it is refuted: wrong alignment, wrong shape, wrong sign,
no flicker, and its named trigger measurably off.

---

## REFUTED sub-hypothesis: indirect-rect fallback paths (`made_rects` half-triangle / `State::rectangles` decommit race) — 2026-12-07

A candidate re-proposed the rectangle path a third time, now naming two
*specific* failure paths rather than the corner arithmetic:
(a) if the geometry stage is not made, `made_rects` draws only the first
triangle of each rectangle; (b) the CPU fallback `State::rectangles` reads the
title's rect vertices at **submission** time via `defer_host_read`, over memory
`crate::pager` may have decommitted in between.

**Every citation is genuine and accurately quoted** — re-read line by line:
`draw.rs:6780-6790` (the tiled-lighting comment and the `made_rects` test),
`draw.rs:6384-6385`, `draw.rs:6566-6668` (`State::rectangles`, the slot loop,
`list.defer_host_read`), `draw.rs:6627-6631` (the decommit-ordering comment,
verbatim), `pipeline/host.rs:960-1078` (`rect_gs`, `rects: rect_gs.is_some()`,
RECTANGLES→TRIANGLE topology type). The evidence is not fabricated. The
mechanism still fails, on six independent grounds.

1. **Both named paths are gated on the geometry stage being absent, and it
   never was.** (a) requires `!p.rects` (`draw.rs:6788`); (b) requires
   `!self.completes_rects()` (`draw.rs:6384`), and `completes_rects()` is
   literally `host_pipeline(...).is_some_and(|p| p.rects)` (`draw.rs:6460-6462`).
   `p.rects` is `rect_gs.is_some()` (`host.rs:1076`), set for **every**
   RECTANGLES pipeline unless `rect_list_gs` errors (`host.rs:964-971`,
   `tracing::warn!` "rectangle geometry stage: not made, the draws fall back")
   or the host refuses the PSO with it (`host.rs:1035`, "refused with the
   rectangle geometry stage, made again without it"). Counts in
   `play-20261207-2223-clean.log` and `play-20261207-2223-mission-complete.log`:
   **0 and 0** for both lines, 0 for any `"rectangles:"` diagnostic.
   *Absence verified meaningful this time*: after stripping ANSI, the two logs
   carry 7 and 9 WARN records, and `once!` is `tracing::warn!`
   (`draw.rs:2193-2198`). All 16 WARNs were enumerated — controls.ini,
   `antilag2`, rpcrt4.dll, XInput pads, the view-heap null slot, the
   `LARP_WINE_NO_SPARSE` banner, the one UAV refusal, `Present 0x087a0001`,
   audio. **None is rect-related.** With the stage made, path (a)'s
   `made_rects` is false and path (b) is never entered.

2. **Path (b) is unreachable twice over even with the stage gone.**
   `self.rectangles(` has exactly **one** call site in the whole crate —
   `draw.rs:6385`, inside the direct `draw()`. `ExecuteIndirect`
   (`list.rs:2395+`) never reaches it, as `draw.rs:6782-6784` states outright
   ("They cannot be expanded on the CPU, which does not know their count").
   And the tiled lighting has no per-vertex inputs (the `made_rects` test keys
   on `!p.inputs.iter().any(|e| !e.per_instance)`), so `rectangles()`'s
   per-slot loop hits `if elements.is_empty() { continue; }`
   (`draw.rs:6576-6579`) on all 32 slots and returns `true` having bound
   nothing — **`defer_host_read` is never called, `expand_rects` is never
   called.** The decommit race the candidate names has no draw to corrupt.

3. **The coded outcome of that race is the wrong sign.** Granting reachability:
   `draw.rs:6643-6654` copies the system copy with `safecopy::copy_known`,
   "a read that fails instead of faulting"; on failure `dst.fill(0)` and
   `pieces::rects_gone()`. The comment states the result — "every vertex the
   same, triangles of no area, **nothing drawn**". Missing light, i.e. *dark*.
   Same wrong sign as path (a)'s lost half, and the same wrong sign that
   killed the two earlier rectangle sub-hypotheses.

4. **The candidate's own citation refutes its "unquantised by design" claim.**
   The CLAIMED FIT asserts corners are "arbitrary floats from the title's own
   light/tile data". `draw.rs:6780-6782` — the line it cites — says the
   opposite: the indirect rectangles "make their corners **from the vertex
   number**", and the `made_rects` test confirms there are no per-vertex
   inputs at all. Corners computed in the VS from the tile/vertex index are a
   **grid**. That is elimination #9, and the measurement (no mod-4/8/16/32/64
   enrichment) excludes it. The claim that "the title's lighting primitive IS
   an unquantised axis-aligned rectangle" is unsupported by the code cited for
   it.

5. **No light-adding path is ever described.** The artifact is brighter.
   Both concrete paths subtract. The asserted adders — "a stale host copy of
   the rect/light buffer, a wrong host copy, a wrong vertex count" — have no
   code citation, and for this pass there is **no vertex buffer to go stale**
   (ground 2). `heapfeed` mirrors the graphics *descriptor* heap, not rect
   vertices.

6. **Determinism and count.** A fault in one compiled pipeline applies to every
   rectangle it draws — thousands of tiles at 1440p, grid-aligned, every frame.
   Measured: **43** connected components, unaligned, flickering. The candidate
   offers nothing that selects 43 of thousands or flips between frames.
   Secondary tension: `ExecuteIndirect` increments the frame draw counter
   **once** per call (`list.rs:2401-2402`), so if "256 indirect draws a frame"
   means 256 `ExecuteIndirect` calls, the 139-draw cutscene frame that shows
   the artifact cannot contain that pass at all.

Also note: a flat near-white interior on skin, cloth, foliage, deck boards and
water alike is not what a misplaced *lighting* rectangle produces. Its interior
is shaded per pixel against the g-buffer — light colour, distance falloff,
surface normal, albedo — so a wrong rect reads as a tinted gradient modulated
by the material under it, not a flat overexposed block with hard edges.

**Status: refuted.** All three rectangle sub-hypotheses (CPU `expand_rects`
corner, GS OEQ corner detection, indirect-rect fallback paths) are now dead.
The parent lead's remaining untested fragility is narrower than this document
originally claimed: the GS path's unmeasured provoking-vertex shortcut
(`rect.rs:26-28`) affects *flat* attributes only, not geometry, and would also
apply uniformly to every rectangle.
