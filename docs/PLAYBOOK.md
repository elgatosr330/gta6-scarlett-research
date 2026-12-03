# GTA VI — Playbook (while Bionic session is ejected)

## Right now
1. **Eject/unload the LM Studio model** (or switch it to CPU backend). It is eating ~13 GB of the 5060 Ti's VRAM and that is why the game crawls at 0.5–1 FPS with a black world.
2. The running game should recover on its own within ~1–2 min as VRAM frees (its residency manager re-claims textures). Watch for the world to appear behind the "Vice City 2 Years Ago" card.

## Check state
```sh
nvidia-smi --query-gpu=index,memory.used,utilization.gpu --format=csv,noheader   # GPU0 should drop to ~1–3 GB when AI is unloaded
tail -f /home/cj/leonida-tools/game_run_tuned.log | grep -E 'refused|err:'       # "askings refused" = still starved
```

## If the game did NOT recover — relaunch (one line)
```sh
for pid in $(pgrep -f 'leonida[.]exe'); do kill -9 "$pid"; done; sleep 2
bash /home/cj/leonida-tools/launch_tuned.sh
```
Then: boot (~2 min) → account picker → **press Enter** to pick the profile → world load.

## Controls (keyboard = Xbox pad)
- Arrow keys = d-pad, **Enter = A**, Backspace = B, Esc = Menu, Tab = View
- W/A/S/D = left stick, mouse = right stick, LMB = RT, RMB = LT

## Key facts
- vkd3d-proton 3.2.0 (GE-Proton11-16 build) fixed the world-load crash — do NOT revert to v3.1.
- `--series-x` is required on NVIDIA (series-s two-plane mode = black screen).
- Log: `/home/cj/leonida-tools/game_run_tuned.log`
- Repo: `/home/cj/Documents/gta6-scarlett-research`
