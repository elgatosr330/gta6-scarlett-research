# Patch: say so when the system's shader compiler is incomplete

**File:** `leonida-incomplete-compiler-canary.patch` (against `f37c4a87d`;
applies cleanly to a tree with the Port #8 / instrumentation work in it)
**Target:** upstream leonida — this helps every Linux user, not just us.

## What it fixes

leonida compiles helper shaders at runtime with `D3DCompile`. Under Wine or
Proton that is a vkd3d-derived reimplementation of Microsoft's HLSL compiler
which is materially incomplete. **21 of leonida's 56 runtime shader
target/entry pairs fail to compile under it** — eleven on the default play path
— while all 56 compile under Microsoft's `d3dcompiler_47.dll`. See
[wine-shader-audit.md](../docs/research/wine-shader-audit.md).

A failed compile is deliberately non-fatal: the work that shader gated is
dropped and the run continues. That is a reasonable design, but it makes this
failure mode nearly invisible, for three compounding reasons found during the
audit:

1. The only trace is a `WARN` per shader — and one call site passes `None` for
   the error blob, so for that shader there is **no error text in any log at
   all**.
2. Where several shaders are built with `?` in one function, **only the first
   failure is ever logged**; the rest are never handed to the compiler. Four of
   the twenty-one have never appeared in any log and could not have been found
   by reading one.
3. Two probes **convert the compile failure into a false statement about the
   machine** — "this card does not run wide dispatches" and "the driver cannot
   write through a host-opened heap". Those read as hardware facts and get
   designed around.

The cost in practice: the entire world rendered black (no argument clamp → every
indirect execution refused), no indirect-light stand-in, no card-resident
copies, no pipeline library on NVIDIA, and a silently-disabled upscaler.

## What it does

Adds a canary to `crate::host` — a four-line shader using only
`RWByteAddressBuffer`'s `Load` and `InterlockedAdd`, which every complete
compiler accepts and the Wine/Proton one refuses:

```hlsl
RWByteAddressBuffer b : register(u0);
[numthreads(1, 1, 1)]
void main() { uint was; b.InterlockedAdd(0, 1, was); b.Store(4, b.Load(0)); }
```

`say_if_compiler_is_incomplete()` runs **once, lazily, only after some shader of
ours has already failed**. If the canary compiles, the failure was that shader's
own problem and nothing is said. If the canary fails too, it logs one
`tracing::error!` naming the missing methods, the subsystems that go dark, and
the fix (Microsoft's DLL in the prefix + `WINEDLLOVERRIDES=d3dcompiler_47=n`).

Hooked into both compile paths: the shared `host::compile` wrapper (which
funnels 15 call sites) and `indirect::make_from`, which calls `D3DCompile`
directly.

**Cost when everything is fine: zero.** No startup work, no extra compile — the
canary is only reached after a failure has already happened.

## Correctness notes

- **Reentrancy.** The canary is compiled *through* `host::compile`, which calls
  the canary function on failure. A `std::sync::Once` re-entered on its own
  thread does not return, so a `TRYING` flag makes the nested call step aside.
  This is the one real hazard in the patch and it is handled explicitly.
- **Wording.** The message follows leonida's house style (plain words, no jargon
  shorthand) rather than the usual terse-error register.

## Verification performed

- `cargo check --target x86_64-pc-windows-msvc --locked -p leonida-gpu
  --features diagnostics` → **clean** (built in an isolated `git worktree` at
  `f37c4a87d` so the live tree was not touched; the single
  `unused variable: batched` warning is pre-existing residue of an unrelated
  revert, not from this patch).
- **The canary discriminates**, compiled as `cs_5_1` through both DLLs with the
  audit harness:
  - Microsoft `d3dcompiler_47.dll` → `OK`
  - Wine 11.0 builtin → `FAIL … E5005: Method 'InterlockedAdd' is not defined on
    type 'RWByteAddressBuffer'`
- Applies cleanly to the current working tree.

Not verified: the message appearing in a live run (that needs a run with the
builtin DLL restored, which would deliberately re-break rendering).
