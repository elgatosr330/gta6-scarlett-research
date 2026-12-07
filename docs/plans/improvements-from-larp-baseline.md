# Improvements from the larp baseline

**Date:** 2026-12-07. Written after the first real gameplay measurement.

## The one fact that decides everything below

```
24-27 fps   40-43 ms/frame   ~2,900 draws/frame
GPU 14.9 GB used of 16.3     GPU 94% BUSY
```

**We are GPU-bound.** That is a completely different regime from mandy, which
sat at 5-13% GPU while the CPU drowned in Wine page-tracking syscalls. Every
CPU-side optimisation that dominated the old plan is now irrelevant, and
anything that reduces GPU work or raises GPU throughput pays directly.

It also means **the old performance plan is void** and should not be worked
from. See [performance-plan-20261205.md](performance-plan-20261205.md) for what
it said and why it no longer applies.

## Tier 1 — already armed, costs nothing, just needs a run

### 1.1 DLSS upscaling  *(highest expected value)*

Installed **after** the 24-27 fps sample was taken, so **that baseline is
without it**. DLSS renders at a lower internal resolution and AI-upscales --
precisely the right lever for a 94%-GPU workload.

- Already enabled for the next launch via `~/.config/larp/linux.env`.
- **Measure:** one run at the same place, `balanced` vs `LARP_UPSCALER=""`.
- Expected: large. This is the single biggest item on the list.

### 1.2 Upscaler scale

`LARP_UPSCALER_SCALE` takes `quality | balanced | performance`. We default to
`balanced`. If 1.1 lands well, `quality` buys sharpness back; if it does not,
`performance` buys more frames.

## Tier 2 — needs root, one command each, measurable

### 2.1 GPU power limit: 180 W -> 220 W

```
power.limit 180.00 W     power.max_limit 220.00 W
```

**22% of the card's power budget is unused** on a workload that is GPU-bound at
94%. This is the cleanest hardware-side win available.

```sh
sudo nvidia-smi -i 0 -pl 220
```

Not persistent across reboot by itself; needs a systemd unit or `nvidia-smi -pm 1`
plus a boot-time hook to stick. **Measure:** same scene, fps before/after, and
watch `power.draw` actually rise -- if it does not reach the new ceiling the
card is limited by something else (thermal or voltage) and the change is moot.

### 2.2 Memory speed (EXPO/XMP)

`dmidecode -t 17` needs root, so this is **unverified**. If the DDR5 is running
at JEDEC 4800 rather than its EXPO profile, that is 20-25% of memory bandwidth
left on the table, and it is a BIOS setting rather than a software one.

```sh
sudo dmidecode -t 17 | grep -E "Speed|Configured"
```

Worth one check. If `Configured Memory Speed` is well below `Speed`, EXPO is off.

## Tier 3 — hardware arrangement

### 3.1 The idle RTX 2080 Ti is probably halving the 5060 Ti's PCIe lanes

```
RTX 5060 Ti   pcie.link.width.max 16   current 8     <- half
RTX 2080 Ti   gen1 x2, idle, 11 GB
```

On consumer boards, populating a second slot commonly splits the primary x16
into x8/x8. The 2080 Ti is doing nothing for this game -- it **cannot** run it,
because the title used 14.9 GB and the 2080 Ti has 11 GB.

**Honest expectation: small.** PCIe gen4 x8 is ~16 GB/s and this workload is
GPU-compute-bound, not transfer-bound; for gaming the usual difference between
x8 and x16 on gen4 is low single-digit percent. Worth doing if the machine is
open anyway, not worth doing for this alone.

(Keep in mind the x8 reading was taken at idle. Confirm under load before
treating it as fixed.)

## Tier 4 — larp's own knobs, documented upstream, unverified here

Each has an upstream measurement behind it and none has been tested on this
card. One run each, same scene.

| knob | what upstream claims |
|---|---|
| `nv-profile --mb 2048` | NVAPI shader heap sizing; larp ships the tool. `--mb 1024` for 8 GB cards, 2048 for 16 GB |
| `LARP_HOST_FLOAT` | NVIDIA-specific float forms. Upstream measured a gather of local lights **5.0 -> 1.2 ms**, a tiled lighting pass **4.1 -> 0.2 ms** on a 4070 SUPER |
| `series-s` vs `series-x` | the console profile; `series-s` targets 1080p output and lower budgets. At 14.9/16.3 GB VRAM we are close to full, so this may matter more than it looks |

## Tier 5 — keep current

larp landed **60 commits in the single day** after our clone, with issue numbers
in the thousands. Several were performance fixes (`skip submitting untouched
empty command lists`, `deduplicate redundant fixed-function state calls`).
**Updating is itself an optimisation**, and it costs a download.

```sh
cd ~/tools/CNF-larp && git fetch origin main   # watch what lands
```

Caveat from their own README: a release that changes the shader translator
**rebuilds the whole pipeline cache** on first run, which is tens of minutes.
Update deliberately, not mid-session.

## What NOT to spend time on

- **Page-tracking, write-watch, readback.** All were real on mandy and are not
  the shape of this problem. 94% GPU says so.
- **Frame generation.** Deliberately off: at a ~24 fps base, interpolation adds
  latency and artefacts for little felt benefit. Revisit only if DLSS lifts the
  base well above 40.
- **Porting anything from mandy.** The architectural gap (`sites.rs` + `rt.rs`,
  ~8,300 lines) is why larp is faster; nothing we patched into mandy approaches it.

## Suggested order

1. **Play one session with DLSS** as configured (free, already armed).
2. Measure the same scene with `LARP_UPSCALER=""` to size the DLSS win honestly.
3. `sudo nvidia-smi -i 0 -pl 220`, measure again.
4. `sudo dmidecode -t 17` -- one look, possibly a BIOS change.
5. Then the Tier 4 knobs, one run each.

Do them one at a time with the same scene, or the numbers will not separate.
