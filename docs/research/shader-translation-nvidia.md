# Do we need to decompile and recompile the shaders for NVIDIA?

**Short answer: leonida already does, and our DXVK vendor fix switched on the
NVIDIA-optimised variant — which upstream measured at up to 4x on some passes.**

## It is already a decompile-recompile

`leonida-shader/src/lib.rs`:

> Xbox Series shaders to host shaders. An Xbox Series shader is a standard DXBC
> container. Its `DXIL` part may carry Xbox additions around the LLVM bitcode:
> an `XDAT` table indexing blobs after it, among them `xbop` (compiler options)
> and the **GFX10 code**, zlib-compressed or stored as is. The bitcode may use
> console-only intrinsics, so **the GFX10 code is translated in general**.

GFX10 is RDNA2 — the Xbox Series GPU ISA. leonida lifts that and emits host
shaders. There is no separate decompile-recompile step to add.

## There is an NVIDIA-specific lowering, and it is measured

`emit/mod.rs:368-382` — on an NVIDIA host, several RDNA float forms are emitted
differently, each kept only where it still gives the console's bit-exact result:

> on an **RTX 4070 SUPER**, replays of the night drive where some programs ran
> several times slower in the spelled-out forms (**a gather of local lights
> 5.0 -> 1.2 ms, a tiled lighting pass 4.1 -> 0.2 ms, the title's pipelines
> 50.7 -> 40.3 ms** in one replay); on an **RTX 3090 Ti 33.3 -> 33.9 fps**
> standing and **28.3 -> 28.9** walking.

(Lineage: KyleS98/VIctory-Neo e23accf, from readmet3xt-lab/foxhound 9b11fac5,
GPL-3.0.)

Note the shape of those numbers: large on individual compute passes, small on
whole-frame fps. The pass-level wins are real; they are not a 4x frame-rate
claim.

## The gate, and why it was off for us

```rust
// leonida-gpu/src/host.rs:1540
leonida_shader::emit::set_host_nvidia(crate::pipeline::places::nvidia(&device));

// leonida-gpu/src/pipeline/places.rs:1088
pub(crate) fn nvidia(device: &ID3D12Device) -> bool {
    … EnumAdapterByLuid(device.GetAdapterLuid()) … d.VendorId == 0x10DE
}
```

It turns on a plain DXGI vendor-id check. **DXVK reports NVIDIA GPUs with AMD's
vendor id (0x1002) by design**, so on this machine `nvidia()` returned false and
every shader was emitted in the generic forms.

`DXVK_CONFIG="dxgi.hideNvidiaGpu = False"` — in
[`tools/play.sh`](../../tools/play.sh) — restores the honest id. Confirmed in
the running log (`hideNvidiaGpu = False`, `card="NVIDIA GeForce RTX 5060 Ti"`,
host wave lanes 32/32), and `HOST_FLOAT_DEFAULT = HOST_FLOAT_ALL`, so once the
flag is true every fast form is enabled without further configuration.

This is worth restating because it was under-credited when the vendor fix went
in: it was logged as "enables NVIDIA shader lowering", without knowing the
lowering had measured per-pass gains attached.

## Knobs, if ever needed

| switch | effect |
|---|---|
| `LEONIDA_HOST_FLOAT` | set of `rdna::` bits used on an NVIDIA host. Unset = `HOST_FLOAT_ALL`. `0` = the spelled-out forms, i.e. the old behaviour |
| `LEONIDA_RDNA_FLOAT` | the equivalent for an actual AMD RDNA host |

The shader cache keys on this (`host_settings`), so flipping it re-translates
rather than reusing stale blobs.

## So: is more shader work worth doing?

Not as "decompile and recompile for NVIDIA" — that is the existing pipeline.
The open questions are narrower:

1. **Verify the gain here.** Upstream measured on a 4070 SUPER and a 3090 Ti.
   `LEONIDA_HOST_FLOAT=0` reproduces the old forms, so an A/B on this card is
   one toggle. Worth doing once the GPU is free.
2. **Wave width.** The host reports `wave lanes min=32 max=32`; RDNA2 is 32/64.
   Shaders written assuming wave64 semantics are an obvious source of either
   correctness fixes or missed throughput, and `set_host_max_wave` exists.
   Unexamined.
3. **Shader compilation cost** is a separate problem from shader *quality* —
   see the ahead-of-time compilation plan in
   [launcher-and-shader-precompile.md](../plans/launcher-and-shader-precompile.md).
