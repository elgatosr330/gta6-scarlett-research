# Benign `rundll32.exe` + native-dxgi Page Fault at Launch (Wine 11)

**Date:** 2026-12-04
**Status:** diagnosed — **benign**, no action required for gameplay
**Confidence:** high on "not fatal" (direct log evidence); medium on root cause (inferred)

## Symptom

Wine prints a crash dump at launch:

```
Unhandled exception: page fault on write access to 0x0000000140000000 in 64-bit code
rip: dxgi+0x8841   (movq $0, (%r8))   r8 = 0x140000000
Backtrace:
 =>0 dxgi (+0x8841)
   1 dxgi (+0xa564)
   2 rundll32 (+0x251c)
Process: (D) C:\windows\system32\rundll32.exe
```

Module list shows the faulting `dxgi` as a **native PE** (`PE … dxgi`, not
`PE-Wine`) — i.e. leonida's own DXGI→Vulkan bridge, loaded because the launch
config sets `WINEDLLOVERRIDES="dxgi=n;…"`.

## Why it is benign (observed)

1. **The crashing process is a helper, not the game.** The dump is from
   `rundll32.exe`. The launcher (`mandy/scripts/play-linux.sh`) does *not* spawn
   rundll32 — its only exec is `wine leonida.exe run <game> --execute`. So
   leonida itself spawns this helper (a DXGI probe in a separate process).
2. **The game session runs and exits cleanly.** The most recent full run log ends
   with the normal shutdown sequence (`window closed: suspending the title` →
   `title suspended; ending the title`) — no fault, no abort.
3. **No dxgi page fault appears in any leonida/wine game log** (grepped across all
   recent logs). The crash is confined to the helper process's own dump.

## Root cause (inferred)

`r8 = 0x140000000` is the standard 64-bit PE image base appearing where a data
pointer should be. That signature — writing `0` through an "address" that equals
a module base — indicates an **uninitialized object field** in the native dxgi
bridge on the helper's code path (factory/adapter query), not a game-binary bug.
The helper dies; leonida tolerates the missing probe result and continues with
its own device creation inside the game process.

## Recommendation

- **Do nothing for gameplay.** The world renders and the session lifecycle is
  unaffected (verified across multiple runs).
- If the crash dump is noisy in console output, it can be suppressed by keeping
  `WINEDEBUG=-all` in the launch environment (already set for `wineboot`; the
  game env inherits quiet logging via leonida's own log capture).
- **Do not** "fix" this by swapping dxgi back to Wine's builtin (`dxgi=b`) — that
  removes leonida's bridge and breaks device creation entirely.

## Cross-references

- `docs/research/wine-d3dcompiler-black-world.md` — the *other* native-DLL launch
  requirement (Microsoft d3dcompiler_47.dll)
- `docs/run/linux-windows-run-pipeline.md` — full launch chain
