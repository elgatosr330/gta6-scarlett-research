#!/usr/bin/env python3
# focus_scan.py — full-corpus focus-subsystem scanner (DMCA-safe, path-agnostic).
#
# Single pass over every decompiled .c file in a corpus dir. For each function it
# records size + call-graph degree and scores it against all mapped subsystems
# (the five priority areas plus the remaining major systems) using strong API-identifier hits
# plus weak string-literal keyword hits. Emits <out>/focus_all.tsv and prints a
# ranked top-N per area. No decompiled source is stored or printed -- only
# addresses, sizes, degrees and the literal/API tokens that fired.
#
# Usage:  python3 focus_scan.py [CORPUS_DIR] [OUT_DIR]
#   CORPUS_DIR defaults to ./work/decomp_full ; OUT_DIR defaults to ./work/focus
import os, re, sys, json
from collections import defaultdict

CORPUS = sys.argv[1] if len(sys.argv) > 1 else "work/decomp_full"
OUT    = sys.argv[2] if len(sys.argv) > 2 else "work/focus"
os.makedirs(OUT, exist_ok=True)

STR    = re.compile(r'"((?:[^"\\]|\\.)*)"')
FUNREF = re.compile(r'\bFUN_([0-9a-fA-F]{6,})\b')
HDR    = re.compile(r'size=(\d+)')

# area -> (case-sensitive identifier/API regexes [strong], case-insensitive literal keywords [weak])
AREA_ID = {
 "audio":    [re.compile(r'XAudio2?\w*'), re.compile(r'\bIAudio\w*'), re.compile(r'\bXAudio\w*')],
 "cutscene": [],
 "rendering":[re.compile(r'ID3D12\w*'), re.compile(r'\bD3D12\w*'), re.compile(r'IDXGI\w*'), re.compile(r'\bDXGI\w*')],
 "memory":   [re.compile(r'XMem\w*'), re.compile(r'\bVirtualAlloc\w*'), re.compile(r'\bHeapAlloc\w*'), re.compile(r'\bVirtualDecommit\w*')],
 "fps":      [],
 "networking":[re.compile(r'XNet\w*'), re.compile(r'\bWSA\w*')],
 "ui_scripting":[re.compile(r'\bIDWrite\w*'), re.compile(r'\bDirectWrite\w*')],
 "animation":[],
 "physics":  [],
 "ai_gameplay":[],
 "vehicles": [],
 "weapons":  [],
 "world_streaming":[],
}
AREA_STR = {
 "audio":    ["audio","sound","voice","mixer","sample","waveform","frequency","channel","speaker","reverb","dsp","loudness","attenuat"],
 "cutscene": ["cutscene","cinematic","movie","video","playback","intro","skip","subtitle","letterbox","film","trailer","skippable","cinema"],
 "rendering":["shader","texture","render","draw","viewport","depth","stencil","raytrace","bvh","cull","taa","denoise","upscale","geometry","mesh","pixel","vertex","light","shadow","postprocess","composite","resolve"],
 "memory":   ["heap","alloc","free","arena","pool","page","commit","reserve","virtual","unified","uma","memory","mmap","decommit","slab"],
 "fps":      ["frame","fps","tick","present","vsync","sleep","timing","budget","frametime","update","60hz","30hz","throttle"],
 "networking":["network","online","multiplayer","session","lobby","matchmaking","peer","packet","socket","connect","disconnect","bandwidth","latency","spectate","server"],
 "ui_scripting":["menu","hud","widget","dialog","prompt","tooltip","cursor","keybind","gamepad","controller","button","script","lua","binding"],
 "animation":["anim","skeleton","bone","joint","blendshape","morph","inversekinematics","pose","skinning","keyframe","timeline","locomotion"],
 "physics":  ["physic","collision","collider","rigidbody","gravity","velocity","acceleration","impulse","friction","inertia","raycast","broadphase","narrowphase","constraint"],
 "ai_gameplay":["agent","behavior","behaviortree","blackboard","pathfinding","navmesh","waypoint","utility","perception","patrol","alert","combat","threat","fsm"],
 "vehicles": ["vehicle","truck","motorcycle","helicopter","wheel","tire","engine","gearbox","transmission","suspension","drivetrain","handling","traction","brake","throttle","steering"],
 "weapons":  ["weapon","gun","firearm","blade","knife","ammo","bullet","projectile","muzzle","recoil","magazine","reload","ballistic","explosive","grenade","melee"],
 "world_streaming":["streaming","chunk","tile","cell","sector","region","levelofdetail","popin","popout","frustum","occlusion","persistent","transient"],
}
AREAS = list(AREA_ID.keys())

in_deg = defaultdict(int)
rows   = []
nfiles = 0

for fn in os.listdir(CORPUS):
    if not fn.endswith(".c"):
        continue
    addr = fn[:-2]
    try:
        with open(os.path.join(CORPUS, fn), "r", errors="ignore") as f:
            txt = f.read()
    except Exception:
        continue
    nfiles += 1

    m = HDR.search(txt[:80])
    size = int(m.group(1)) if m else 0

    refs   = set(FUNREF.findall(txt))
    outdeg = len(refs)
    for r in refs:
        in_deg[r.lower()] += 1

    scores, evid = {}, {}
    litset = list({s.lower() for s in STR.findall(txt) if 3 <= len(s) <= 48})
    for a in AREAS:
        sc, ev = 0, []
        for rx in AREA_ID[a]:
            mm = rx.findall(txt)
            if mm:
                sc += 3 * min(len(mm), 6); ev.append(mm[0])
        kcount  = sum(1 for s in litset for kw in AREA_STR[a] if kw in s)
        hitstrs = [k for k in litset if any(kw in k for kw in AREA_STR[a])]
        sc += min(kcount, 20)
        if hitstrs: ev.extend(hitstrs[:4])
        scores[a], evid[a] = sc, ev[:8]

    rows.append((addr.lower(), size, outdeg, in_deg.get(addr.lower(), 0), scores, evid))
    if nfiles % 50000 == 0:
        print(f"scanned {nfiles} files...", file=sys.stderr)

with open(os.path.join(OUT, "focus_all.tsv"), "w") as f:
    f.write("addr\tsize\toutdeg\tindeg\t" + "\t".join(AREAS) + "\tevidence\n")
    for addr, size, od, idg, sc, ev in rows:
        evs = ";".join(f"{a}:{','.join(ev[a])}" for a in AREAS if ev.get(a))
        f.write(f"{addr}\t{size}\t{od}\t{idg}\t" + "\t".join(str(sc[a]) for a in AREAS) + f"\t{evs}\n")

def rank(area, n=25):
    cand = [r for r in rows if r[4][area] > 0]
    cand.sort(key=lambda r: (r[4][area], r[3]+r[2]), reverse=True)
    return cand[:n]

summary = {}
for a in AREAS:
    top = rank(a); summary[a] = len([r for r in rows if r[4][a] > 0])
    print(f"\n===== {a.upper()} : {summary[a]} functions scored > 0 ; top {len(top)} =====")
    for addr, size, od, idg, sc, ev in top:
        print(f"  0x{addr}  size={size:>7}  in={idg:<5} out={od:<4} score={sc[a]:<4}  {','.join(ev.get(a,[])[:6])}")

with open(os.path.join(OUT, "summary.json"), "w") as f:
    json.dump({"files": nfiles, "area_counts": summary}, f, indent=2)

topdump = {a: [ {"addr":"0x"+r[0],"size":r[1],"outdeg":r[2],"indeg":r[3],"score":r[4][a],
                 "evidence":r[5].get(a,[])} for r in rank(a) ] for a in AREAS }
with open(os.path.join(OUT, "focus_top.json"), "w") as f:
    json.dump(topdump, f, indent=2)
print(f"\nDONE: {nfiles} files scanned -> {OUT}/focus_all.tsv (+ focus_top.json)", file=sys.stderr)
