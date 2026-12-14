"""Before the long render: no subtitle may cover slide content, on a full page or in a zoom.

usage: python3 zoom_check.py <project.json> [--rect SLIDE:x,y,w,h ...]   (--rect overrides a zoom target, for trying one)

For every zoom target (events "zooms": [t0, [x, y, w, h]] in slide pixels, shown full screen), takes each subtitle
whose time overlaps the hold (t0 .. next zoom entry + zoom_len), maps that subtitle's box (the alpha bounding box of
its telop PNG from make_telops.py, plus MARGIN px) back into slide pixels, and counts ink there: pixels farther than
INK_DIST (RGB distance) from the strip's most common colour. Ink above INK_FRAC of the strip fails the check, with the
slide, the rect and the nearest shifted rect (same size, moved down so the content rises) that leaves the strip clean.
Full pages: the same count for every subtitle shown while a page ("pages") is on screen and not zoomed, with the
slide's full-screen view as the rect; a failure there has no shifted rect to offer - zoom that page, or lay the slide
out with a free band at the bottom.
Not covered: interjection captions, the face inset and the heading; the frames of the 0.6 s zoom-in and zoom-out;
and whether a suggested rect still frames what the zoom was meant to show (check that by eye).
Exit 0 when every page and zoom is clean, 1 otherwise. Needs work/events.json and work/telops/manifest.json (run it after
resolve_events.py and make_telops.py; build_all.py runs it as the "zoomcheck" stage before the insert render).
"""

import argparse
import json
import sys

import numpy as np
from PIL import Image

from common import Project

W, H = 1920, 1080
MARGIN = 4
INK_DIST = 60
INK_FRAC = 0.002
STEP = 4


def ink_fraction(slide, rect, box):
    x, y, w, h = rect
    bx0, by0, bx1, by1 = box
    sx0, sx1 = x + (bx0 - MARGIN) * w / W, x + (bx1 + MARGIN) * w / W
    sy0, sy1 = y + (by0 - MARGIN) * h / H, y + (by1 + MARGIN) * h / H
    sx0, sy0 = max(0, int(sx0)), max(0, int(sy0))
    sx1, sy1 = min(slide.shape[1], int(np.ceil(sx1))), min(slide.shape[0], int(np.ceil(sy1)))
    if sx1 <= sx0 or sy1 <= sy0:
        return 0.0
    strip = slide[sy0:sy1, sx0:sx1].reshape(-1, 3).astype(np.int32)
    colors, counts = np.unique(strip, axis=0, return_counts=True)
    bg = colors[counts.argmax()]
    return float((np.sqrt(((strip - bg) ** 2).sum(axis=1)) > INK_DIST).mean())


def suggest(slide, rect, boxes):
    x, y, w, h = rect
    for dy in range(STEP, slide.shape[0], STEP):
        for cand in ((x, y + dy, w, h), (x, y - dy, w, h)):
            if 0 <= cand[1] and cand[1] + h <= slide.shape[0] and all(ink_fraction(slide, cand, b) <= INK_FRAC for b in boxes):
                return list(cand)
    return None


def zoomed_spans(entries, zoom_len):
    """Spans a slide is not at its full view: from the first target to the zoom-out that ends a chain of targets."""
    spans, start = [], None
    for t0, target in entries:
        if target is not None and start is None:
            start = t0
        elif target is None and start is not None:
            spans.append((start, t0 + zoom_len))
            start = None
    return spans + ([(start, float("inf"))] if start is not None else [])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--rect", action="append", default=[])
    a = ap.parse_args()
    pj = Project(a.project)
    ev = pj.events
    zoom_len = ev.get("zoom_len", 0.6)
    zooms = {int(k): v for k, v in ev.get("zooms", {}).items()}
    for spec in a.rect:
        sl, r = spec.split(":")
        zooms[int(sl)] = [[t0, [int(v) for v in r.split(",")] if tgt else None] for t0, tgt in zooms[int(sl)]]
    rows = json.load(open(pj.p(pj.get("work_dir", "work") + "/telops/manifest.json"), encoding="utf-8"))
    subs = [(r["start"], r["end"], Image.open(r["png"]).getchannel("A").getbbox(), r["id"])
            for r in rows if r["id"] in {s["id"] for s in json.load(open(pj.p(pj.get("narration.timeline")),
                                                                         encoding="utf-8"))["segs"]}]
    bad = 0
    for sl, entries in sorted(zooms.items()):
        slide = np.asarray(Image.open(pj.p(pj.get("slides")[sl - 1])).convert("RGB"))
        for i, (t0, target) in enumerate(entries):
            if target is None:
                continue
            t1 = entries[i + 1][0] + zoom_len if i + 1 < len(entries) else float("inf")
            hits = [(sid, box) for s, e, box, sid in subs if s < t1 and e > t0]
            worst = max(((ink_fraction(slide, target, box), sid) for sid, box in hits), default=(0.0, None))
            if worst[0] > INK_FRAC:
                bad += 1
                fix = suggest(slide, target, [box for _, box in hits])
                print(f"FAIL slide {sl} zoom {target} at {t0:.2f}s: subtitle {worst[1]} covers slide content "
                      f"({worst[0]:.1%} ink under its box); try {fix}")
            else:
                print(f"OK   slide {sl} zoom {target} at {t0:.2f}s ({len(hits)} subtitles, ink {worst[0]:.2%})")
    holds = {sl: zoomed_spans(entries, zoom_len) for sl, entries in zooms.items()}
    for sl, p0, p1 in ev["pages"]:
        slide = np.asarray(Image.open(pj.p(pj.get("slides")[sl - 1])).convert("RGB"))
        sh_, sw_ = slide.shape[:2]
        k = min(W / sw_, H / sh_)
        full = ((sw_ - W / k) / 2, (sh_ - H / k) / 2, W / k, H / k)
        hits = [(sid, box) for s, e, box, sid in subs if s < p1 and e > p0
                and not any(h0 <= max(s, p0) and min(e, p1) <= h1 for h0, h1 in holds.get(sl, []))]
        worst = max(((ink_fraction(slide, full, box), sid) for sid, box in hits), default=(0.0, None))
        if worst[0] > INK_FRAC:
            bad += 1
            print(f"FAIL slide {sl} full page {p0:.2f}-{p1:.2f}s: subtitle {worst[1]} covers slide content "
                  f"({worst[0]:.1%} ink under its box); zoom this page or leave a free band at the bottom of the slide")
        else:
            print(f"OK   slide {sl} full page {p0:.2f}-{p1:.2f}s ({len(hits)} subtitles, ink {worst[0]:.2%})")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
