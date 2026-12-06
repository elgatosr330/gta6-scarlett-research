# FPS / frame pacing — focus analysis

**52 functions** score > 0, but the anchor is noisy: the keyword `tick` substring-matches `ticket`/`scs-ticket`
(session/network tickets) and `frame` matches many unrelated strings. The *real* pacing functions are the ones
anchored on **frame lifecycle + present + throttle** tokens; the rest of the list is false positive and should be
discarded.

## Real frame-pacing functions (observed)

| Address | size | deg (in/out) | What it does |
|---------|-----:|--------------|--------------|
| `0x145e57da0` | 1237 | 1 / 5 | **Frame lifecycle**: `enterframe`, `frameconstructed`, `exitframe`, `update`. The per-frame enter/construct/exit bracket. |
| `0x141bce860` | 546 | 2 / 2 | **Frame present/tick**: `enterframe`, `frameconstructed`, `exitframe`, **`userpresent`** — wraps the Present call at frame end. |
| `0x1456329c0` | 1315 | 2 / 13 | **Throttling**: logs `"was throttled"` — the frame-rate governor that caps/paces when over budget. |
| `0x1443a6420` | 510 | 2 / 17 | **Framebuffer count** (`driversettings_numframebuffers_gen9`) — sets triple/N-buffering depth. |
| `0x1423c1290` | 308 | 2 / 12 | **FPS counter asset** (`persistent_assets/fps_counter`). |
| `0x1425a57b0` | 440 | 2 / 14 | **Audio frame timer** (shared with [audio.md](audio.md)) — couples audio clock to the frame loop. |
| `0x145c0af10` | 2398 | 1 / 47 | **MetaDataStore timer updater** (`updateTimersInOldLocation`) — high-degree hub that refreshes internal timers in a legacy data location. Frame-adjacent (runs on the update tick) but not core pacing; listed so it isn't re-investigated. Low confidence as an FPS lever. |

## Known false positives (discard)

`ticket`, `scs-ticket`, `ros-sessionticket`, `playerticket` (matched `tick`); `stickerpack_*`,
`standard_glass_breakable*` (loose `frame`/`update` matches). These are networking/UI, not pacing.

## Architecture summary (inferred)

The frame loop is a clean **enter → construct → update → present → exit** bracket (`0x145e57da0` /
`0x141bce860`), with a **throttle governor** (`0x1456329c0`) that paces when the frame exceeds budget, and an
N-buffered swap chain sized by `numframebuffers`. For the PC port this is where a frame-budget cap / vsync /
frame-limit would hook in. The pacing logic itself is cheap; the *reason* frames exceed budget on discrete
hardware is upstream — the UMA copy cost (see [memory-xmem.md](memory-xmem.md)) and renderer load
([rendering.md](rendering.md)). So FPS work is mostly about reducing per-frame cost, not changing the loop.
