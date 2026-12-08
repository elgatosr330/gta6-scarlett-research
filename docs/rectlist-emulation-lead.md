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
