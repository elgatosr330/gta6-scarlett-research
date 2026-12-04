# Upstream patch: PR #2756 broke non-Windows builds (cfg gates)

**Status:** applied locally in `~/tools/mandy` (uncommitted, on top of the shallow
clone at `f37c4a87d`). `cargo check -p leonida-gpu` passes on Linux x86_64 after it.
Not built or deployed — the known-good runtime binary predates this pull and stays as is.

## Problem

Merge commit `f37c4a87d` ("Merge pull request #2756 from IgorAntunes66/pr/seriesx-dlss-black-world",
2026-12-02) added new call sites in `leonida-gpu` that reference Windows-only items
without `#[cfg(windows)]` gates. On Linux the crate fails to compile with 6 errors:

| Site | Missing item | Why it is Windows-only |
|---|---|---|
| `queue.rs` `alias_behind()` | `line_on()`, `crate::toggled!` | both defined under `#[cfg(windows)]` (queue.rs, switch.rs) |
| `queue.rs` page-mapping tail | `behind::alias_later` | `mod behind;` is `#[cfg(windows)]` in queue.rs |
| `list.rs` `holds()` | `crate::texture::committed`, `crate::host::read_into` | `mod texture;` / `mod host;` are `#[cfg(windows)]` in lib.rs |
| `resource.rs` `view_format()` | `host_resource` | defined under `#[cfg(windows)]` in resource.rs |

The new items themselves were gated correctly; only the call sites were not.

## Fix (see `linux-cfg-gates-pr2756.patch`)

Four minimal gates, each with an off-Windows fallback that preserves pre-PR behavior:

1. `queue.rs`: gate the `behind::alias_later(...)` call — off-Windows the pages are
   mapped in-call by the loop above (the feature simply does not exist).
2. `queue.rs` `alias_behind()`: `#[cfg(windows)]` body + `#[cfg(not(windows))]` stub returning `false`.
3. `list.rs` `holds()`: gate the read block; off-Windows return `true` (wait met),
   matching the function's own convention for every failed read.
4. `resource.rs` `view_format()`: `#[cfg(windows)]` body + `#[cfg(not(windows))]` stub returning `None`
   (no typeless host copies off-Windows, so no stand-in format is ever needed). Its only caller
   (`descriptor.rs` `host_desc`) was already Windows-gated.

No behavior change on Windows; Linux builds compile again with the feature set simply absent.

## Verification

- Before: `cargo check -p leonida-gpu` → 6 errors (E0425/E0433) as listed above.
- After: `cargo check -p leonida-gpu` → finishes clean (warnings only).
- No rebuild/deploy of the runtime binary was performed.
