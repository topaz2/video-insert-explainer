"""Mechanical QA of the final mp4: frame count, A/V offset against the source, loudness, black/frozen stretches.

usage: python3 check_output.py <project.json> <final.mp4> [--sync 30,200,400] [--dialogue START,DUR]

- frames: output frame count must equal base_frames - skipped source frames + every insert's frames.
- sync: for each source time t (seconds, outside the inserts and the stretches they skip), cross-correlates 2 s
  of source audio with the same stretch of the output (mapped across every insert before it) and prints the lag
  in ms; anything but ~0 is a drift. With several inserts, give at least one time in every source piece between
  them, with its 2 s window inside the piece, or a drift after a later insert goes unseen: with several inserts
  a piece without one is NG, with one insert a warning.
- loudness: whole output, each insert alone, and a source dialogue window (--dialogue) for comparison.
- blackdetect / freezedetect stretches are printed with their output times; compare them with the source
  before calling one a defect (the source may contain them too, and a held slide is frozen by design).
Pick sync times inside speech or other non-periodic sound: a steady tone correlates at many lags and
reports a false offset. Exits 1 if the frame count or any sync lag (> 1 frame) is off, or, with several inserts, a piece between them
(2 s or longer) has no sync time.
"""

import argparse
import re
import subprocess

import numpy as np

from common import Project, ff
from loudness import measure


def pcm(path, start, dur, sr=16000):
    raw = subprocess.run([ff(), "-hide_banner", "-loglevel", "error", "-ss", f"{start:.4f}", "-t", f"{dur:.4f}", "-i", path,
                          "-vn", "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"], check=True, capture_output=True).stdout
    return np.frombuffer(raw, np.float32)


def lag_ms(a, b, sr=16000, max_ms=200):
    m = int(sr * max_ms / 1000)
    a = (a - a.mean()) / (a.std() + 1e-9)
    b = (b - b.mean()) / (b.std() + 1e-9)
    n = min(len(a), len(b)) - 2 * m
    best = max(range(-m, m + 1), key=lambda k: float(np.dot(a[m: m + n], b[m + k: m + k + n])))
    return best * 1000 / sr


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("final")
    ap.add_argument("--sync", default="")
    ap.add_argument("--dialogue", default="")
    a = ap.parse_args()
    pj = Project(a.project)
    bad = 0
    got = int(subprocess.run([ff("ffprobe"), "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                              "stream=nb_read_packets", "-of", "csv=p=0", a.final], capture_output=True, text=True).stdout.strip())
    want = pj.out_frames
    print(f"frames {got} (expected {want})", "OK" if got == want else "NG")
    bad += got != want
    times = [float(tok) for tok in filter(None, a.sync.split(","))]
    edges = [0] + [x for i in pj.inserts for x in (i.cut_frame, i.resume_frame)] + [pj.base_frames]
    for k in range(0, len(edges), 2):
        if edges[k + 1] - edges[k] < round(2.0 * pj.fps):
            print(f"WARNING source piece {edges[k] / pj.fps:.2f}-{edges[k + 1] / pj.fps:.2f}s is shorter than the "
                  "2 s sync window: not checked")
            continue
        if not any(edges[k] <= round(t * pj.fps) and round((t + 2.0) * pj.fps) <= edges[k + 1] for t in times):
            multi = len(pj.inserts) > 1  # a later insert's length error shows only in the pieces after it
            bad += multi
            print(f"{'NG' if multi else 'WARNING'} no sync time in source piece "
                  f"{edges[k] / pj.fps:.2f}-{edges[k + 1] / pj.fps:.2f}s")
    for t in times:
        out_t = t + (pj.out_frame("o", t) - round(t * pj.fps)) / pj.fps
        lag = lag_ms(pcm(pj.base, t, 2.0), pcm(a.final, out_t, 2.0))
        ok = abs(lag) <= 1000 / pj.fps
        bad += not ok
        print(f"sync src {t:.2f}s -> out {out_t:.2f}s: lag {lag:+.1f} ms", "OK" if ok else "NG")
    print("loudness whole", measure(a.final))
    for n, ins in enumerate(pj.inserts, start=1):
        print(f"loudness insert {n}", measure(a.final, pj.insert_start(n) / pj.fps, ins.insert_frames / pj.fps))
    if a.dialogue:
        s, d = map(float, a.dialogue.split(","))
        print(f"loudness source dialogue {s}+{d}", measure(pj.base, s, d))
    err = subprocess.run([ff(), "-hide_banner", "-nostats", "-i", a.final, "-vf", "blackdetect=d=0.1:pix_th=0.05,freezedetect=n=0.003:d=0.5",
                          "-an", "-f", "null", "-"], capture_output=True, text=True).stderr
    for m in re.finditer(r"(black_start:\S+ black_end:\S+|freeze_start: \S+|freeze_end: \S+)", err):
        print("detect", m.group(1))
    raise SystemExit(1 if bad else 0)


if __name__ == "__main__":
    main()
