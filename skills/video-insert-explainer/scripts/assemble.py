"""Final assembly: plates on the source timeline, the source cut at each insert's cut_frame, the rendered insert
in between, the source again from its resume_frame; the mastered soundtrack; H.264 crf 18 / AAC stereo.

usage: python3 assemble.py <project.json> <insert.mp4>[,<insert2.mp4>...] <audio.wav> <out.mp4> [--preset medium|slow|...]

One rendered insert per insert of the config, comma-separated, in insert order.

x264 preset: --preset, else config "master.preset", else medium (measured on an 8.8 min 1080p30 source: 103 s
against 140 s for slow, at the same crf 18).

Plates go on BEFORE the cut, on the source timeline, so their measured times stay valid after the insert.
The white flash rises at the end of the insert (build_insert.py) and falls on the first source frames here.
"""

import argparse
import json
import os
import subprocess
import sys

from common import FLASH_HALF, Project, ff
from filter_template import build


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("insert")
    ap.add_argument("audio")
    ap.add_argument("out")
    ap.add_argument("--preset", default="")
    a = ap.parse_args()
    pj = Project(a.project)
    insert, audio, out = a.insert, a.audio, a.out
    preset = a.preset or pj.get("master.preset", "medium")
    if os.path.exists(out):
        raise SystemExit(f"{out} exists; not overwriting")
    work = pj.p(pj.get("work_dir", "work"))
    manifest = os.path.join(work, "plates", "manifest.json")
    rows = json.load(open(manifest, encoding="utf-8")) if os.path.exists(manifest) else []
    plate_inputs, chain = build(rows, fps=pj.fps)
    inserts = insert.split(",")
    if len(inserts) != len(pj.inserts):
        raise SystemExit(f"{len(inserts)} insert files for {len(pj.inserts)} inserts")
    i_aud = len(rows) + 1 + len(inserts)
    n = len(pj.inserts)
    chain = chain.replace("[vout]", "[plated]")
    chain += f";\n[plated]split={n + 1}" + "".join(f"[p{k}]" for k in range(n + 1))
    order, start = [], 0
    for k, ins in enumerate(pj.inserts):
        # the source piece before insert k; every piece after an insert fades in from its white flash
        flash = f",fade=t=in:st=0:d={FLASH_HALF}:color=white" if k else ""
        chain += (f";\n[p{k}]trim=start_frame={start}:end_frame={ins.cut_frame},setpts=PTS-STARTPTS,setsar=1{flash}[s{k}]"
                  f";\n[{len(rows) + 1 + k}:v]setpts=PTS-STARTPTS,format=yuv420p,setsar=1[i{k}]")
        order += [f"[s{k}]", f"[i{k}]"]
        start = ins.resume_frame
    chain += (f";\n[p{n}]trim=start_frame={start},setpts=PTS-STARTPTS,setsar=1,fade=t=in:st=0:d={FLASH_HALF}:color=white[s{n}]"
              f";\n{''.join(order)}[s{n}]concat=n={2 * n + 1}:v=1:a=0[v]")
    script = os.path.join(work, "assemble_filter.txt")
    with open(script, "w") as f:
        f.write(chain + "\n")
    cmd = [ff(), "-hide_banner", "-y", "-i", pj.base, *plate_inputs, *[x for f in inserts for x in ("-i", f)], "-i", audio,
           "-filter_complex_script", script, "-map", "[v]", "-map", f"{i_aud}:a",
           "-c:v", "libx264", "-crf", "18", "-preset", preset, "-pix_fmt", "yuv420p", "-r", str(pj.fps),
           "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
           "-c:a", "aac", "-b:a", "192k", "-ar", str(pj.sr), "-ac", "2", "-movflags", "+faststart", out]
    sys.exit(subprocess.run(cmd).returncode)


if __name__ == "__main__":
    main()
