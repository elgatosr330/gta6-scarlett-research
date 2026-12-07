#!/bin/bash
# Pre-launch cleanup. Sourced/run by the launchers.
#
# WHY THIS EXISTS (2026-12-04): two launches in one session died at startup with
#   error: Failed to write file "/run/user/1000/.flatpak/<id>/info.XXXXXX":
#   write() failed: No space left on device
# while df showed /run/user/1000 at 100% (6.2G) but du showed only 244K. That
# gap means deleted-but-still-open files, i.e. a previous run's processes were
# still alive holding them. Confirmed: start.exe, services.exe, winedevice.exe,
# plugplay.exe, bwrap and xdg-dbus-proxy from the killed run were still running
# 8 minutes later, still holding a 446 MB deleted log. The space freed once they
# were reaped. (The deleted log itself was on /home, so it was not the thing
# filling the tmpfs -- the exact holder was already released by the time it was
# measured. Treat "stale run holds the tmpfs" as the working explanation, not a
# proven one. Either way, reaping the stale run is the fix.)
#
# NOTE: /proc comm is truncated to 15 chars, so game_scarlett_master.exe must
# be matched as 'game_scarlett_m'. pgrep -x against the full name matches
# nothing and warns.
#
# SAFETY: selects by AGE, never by name pattern. The user runs other Flatpak
# apps under bwrap (aged days); only processes younger than STALE_MAX_SECS are
# touched. Do NOT reintroduce `pkill -f` here -- the pattern matches this very
# script's own command line and kills the caller (happened 4x this session).
STALE_MAX_SECS="${STALE_MAX_SECS:-1200}"

preflight_reap() {
    local me=$$ victims="" p secs
    for p in $(pgrep -x bwrap; pgrep -x xdg-dbus-proxy; pgrep -x wineserver; \
               pgrep -x winedevice.exe; pgrep -x services.exe; pgrep -x plugplay.exe; \
               pgrep -x start.exe; pgrep -x explorer.exe; pgrep -x rpcss.exe; \
               pgrep -x svchost.exe; pgrep -x leonida.exe; \
               pgrep -x game_scarlett_m); do
        [ "$p" = "$me" ] && continue
        secs=$(ps -o etimes= -p "$p" 2>/dev/null | tr -d ' ')
        [ -z "$secs" ] && continue
        [ "$secs" -lt "$STALE_MAX_SECS" ] && victims="$victims $p"
    done
    if [ -n "$victims" ]; then
        echo "  preflight: reaping stale run pids:$victims"
        kill -9 $victims 2>/dev/null
        sleep 2
    else
        echo "  preflight: no stale run processes"
    fi
}

preflight_space() {
    local pct avail
    pct=$(df --output=pcent /run/user/1000 2>/dev/null | tail -1 | tr -dc '0-9')
    avail=$(df -h --output=avail /run/user/1000 2>/dev/null | tail -1 | tr -d ' ')
    echo "  preflight: /run/user/1000 ${pct:-?}% used, ${avail:-?} free"
    if [ -n "$pct" ] && [ "$pct" -ge 90 ]; then
        echo "  preflight: WARNING tmpfs >=90% full. Launch will likely fail with ENOSPC." >&2
        echo "             Deleted-but-open files are the usual cause; log out/in frees them." >&2
    fi
}

# The game's own process is named `main` (it is wine-preloader with the title
# loaded), which no name-based list catches. When it survives, it keeps the
# wineserver section files -- /tmp/.wine-1000/server-*/tmpmap-* -- open after
# deletion, and those are backed by the /run/user tmpfs. Measured 2026-12-07:
# one orphan held 6,236 MB + 710 MB + 185 MB of deleted tmpmaps, filling the
# 6.2 G tmpfs completely and making the next launch die on ENOSPC.
#
# So reap by WHAT A PROCESS HOLDS rather than by its name: any process with a
# deleted wine tmpmap open is a leftover of a run that did not exit. This is
# precise (nothing else opens those paths) and needs no name list.
preflight_reap_tmpmaps() {
    local victims="" pid seen
    for fd in /proc/[0-9]*/fd/*; do
        local tgt
        tgt=$(readlink "$fd" 2>/dev/null) || continue
        case "$tgt" in
            */.wine-*/server-*/tmpmap-*"(deleted)"*)
                pid=${fd#/proc/}; pid=${pid%%/*}
                [ "$pid" = "$$" ] && continue
                case " $victims " in *" $pid "*) ;; *) victims="$victims $pid";; esac
                ;;
        esac
    done
    if [ -n "$victims" ]; then
        echo "  preflight: reaping run(s) holding deleted wine tmpmaps:$victims"
        kill $victims 2>/dev/null
        sleep 3
        for pid in $victims; do kill -0 "$pid" 2>/dev/null && kill -9 "$pid" 2>/dev/null; done
        sleep 1
    fi
}

preflight_reap
preflight_reap_tmpmaps
preflight_space
