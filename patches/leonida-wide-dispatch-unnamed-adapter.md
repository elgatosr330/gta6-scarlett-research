# Patch: ask the card about wide dispatches even when DXGI cannot name it

**File:** `leonida-wide-dispatch-unnamed-adapter.patch` (against `f37c4a87d`;
applies cleanly to the live tree)
**Target:** upstream leonida. Affects every multi-GPU and most Wine/Proton users.

## The defect

`indirect.rs::widest()` decides the largest indirect dispatch the card will be
given. Anything above it is **cut to 65,535 groups in x**. leonida's own comment
measures the cost of being wrong: on an RTX 4060 Ti the first list at a test
save asked for 85,856–86,544 groups, so its last 20,300 — *2,540 tiles, a sixth
of the picture, its lower left behind a stepped edge* — **got no final gather in
any frame**.

`widest()` grants the wide limit if `amd(device) || runs_wide(device)`. Both go
through `adapter_of(device)`, which resolves the adapter by calling DXGI's
`EnumAdapterByLuid` with the LUID of the **Direct3D 12** device. And
`runs_wide` opened with:

```rust
let Some(adapter) = adapter_of(device) else {
    return false;          // <- silent
};
```

So when DXGI cannot match the LUID, leonida concludes *the card does not run
wide dispatches* — **with nothing logged at all**, since both early returns sit
above the `tracing::info!`. A capability the runtime could have measured
directly is instead denied on the strength of a failed name lookup.

That lookup is fragile exactly where this project runs. It has to match a LUID
produced by one implementation (vkd3d-proton's D3D12) against another's adapter
list (DXGI, which this launcher forces to native with `dxgi=n`), and this
machine has **three** adapters — an RTX 5060 Ti, an RTX 2080 Ti and the 7700X's
iGPU — enumerated twice over.

## Evidence it is firing here [obs]

In the 2026-12-04 post-fix run (`game_run_tuned.log`) there is **not one
`leonida_gpu::indirect` line at any level**, yet the argument clamp demonstrably
works (0 indirect executions dropped, world visible). The clamp only exists
because `make_from` ran, and `make_from` composes `#define WIDEST {}u` by
calling `widest()` — which calls `amd()` and then `runs_wide()`, both of which
call `adapter_of()`. If `adapter_of` had succeeded, `runs_wide` would have
reached its `tracing::info!` and logged the question and the answer.

The only path that produces the clamp *and* no log line is `adapter_of`
returning `None`. So on this machine `WIDEST` is 65,535 — not because the card
was asked and said no, but because it was never asked.

**Not yet confirmed by a positive observation** (that needs a run with this
patch, where the new line names the card or says it could not be named). Stated
as the only reading consistent with the evidence, not as a measurement.

## The fix

Take the LUID from the device itself — `ID3D12Device::GetAdapterLuid`, which
always answers — and use DXGI only for what it is actually good for:

- **cache key**: now the device's own LUID, so it works unnamed.
- **software-adapter skip**: now only when an adapter *was* identified and is
  flagged software (`is_some_and`), so WARP is still skipped and an unnamed card
  is no longer mistaken for one.
- **log**: names the card when known, otherwise says so.
- **the question itself**: now always asked. The probe is the ground truth.

Net effect where DXGI names the adapter: unchanged. Where it does not: the card
gets asked instead of silently downgraded, and the run says which happened.

## Verification performed

- `cargo check --target x86_64-pc-windows-msvc --locked -p leonida-gpu
  --features diagnostics` → **clean**, in an isolated `git worktree` at
  `f37c4a87d` (the live tree, which another agent is editing, was not touched).
  The one `unused variable: batched` warning is pre-existing.
- Applies cleanly to the current working tree.

Not verified: the existing unit test
`a_card_is_asked_whether_it_runs_wide_dispatches` asserts a software adapter is
not asked. The patch preserves that path (WARP is identified, flagged software,
returns false before the probe), but the test needs Windows/WARP to run and was
not executed here. **Run it before upstreaming.**

Also not verified: that this card actually *does* run wide dispatches. The patch
makes it be asked; the answer could still be no. The next run's new log line
settles both questions at once — grep for
`the card was asked whether it runs an indirect dispatch`.

## Why it matters for this project

This is the **third** silent false-negative found on 2026-12-04, after the two
in [wine-shader-audit.md](../docs/research/wine-shader-audit.md) (`wide-probe`'s
own compile failure, which reached the same wrong conclusion by a different
route, and `inplace-sum`, which blames the driver). The pattern is consistent
and worth stating plainly: **this runtime repeatedly converts an environment
failure into a confident, wrong, and silent statement about the hardware.**
Those are the most expensive bugs here, because they get believed and designed
around.
