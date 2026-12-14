"""Pitch shape of one key word in TTS takes, and cutting that word out of a take said inside a sentence.

usage: <asr-venv>/bin/python word_tools.py shape <out.json> --spellings 機能追加,キノーツイカ,キノウツイカ,昨日追加
                                                  --pattern LHHHLL [--isolated] [--one-phrase --max-rerise 1.5]
                                                  <wav>...
       <asr-venv>/bin/python word_tools.py extract <outdir> --spellings ... <wav>...

shape: finds the word in the whisper transcript (any listed spelling), splits its span into len(pattern) equal
  morae, measures the median pitch per mora in semitones relative to the first, and reports
  rise   = second mora minus first (the jump that marks the accent),
  spread = range of the moras marked H (a fall inside the high part, or a re-rise read as a new phrase),
  corr   = correlation with the L/H pattern; ok = rise >= 1 and spread <= 2 semitones.
  --one-phrase: the homophone test instead: a compound said as one accent phrase rises, holds and falls once
  (機能追加 キノーツ↓イカ, LHHHLL), while the homophone split into two phrases dips after its first peak and rises
  again (昨日|追加 キノ↓ウ|ツ↑イカ). rerise = the highest mora after the lowest of the inner morae (after the peak
  on mora 2-3, before the last) minus that lowest one; ok when rerise <= --max-rerise. The pattern only sets the
  mora count. Measured on one run (4 pass / 3 distinct fail): correct takes 1.08 at most, homophone takes 2.05 at
  least.
  --isolated: the take is the word (a cut from extract): its whole voiced span is measured. With --one-phrase, a
  pause of 80 ms or more inside it (voiced blips under 30 ms count as silence) is a phrase break and fails.
extract: cuts the word (its first .. last character, each edge snapped to the quietest 10 ms within +-60 ms,
  never before the voice onset, and starting no earlier than the voice after the last 80 ms pause before the word) to <outdir>/<basename>; check the cut by ear or by transcribing it; said inside a sentence the word keeps natural pace and shape, which a lone
  word often does not (lone words came out slow and with a fall in the wrong place).
"""

import argparse
import json
import os
import re

import numpy as np
import pyworld
import soundfile as sf

from score import asr, clamp_to_onset, level_db, load_mono

PAUSE_FRAMES = 8  # 80 ms of 10 ms frames: a pause this long separates words
BLIP_FRAMES = 3  # voiced runs shorter than 30 ms are ignored
START_SLACK = 0.30  # s: a 昨日|追加 phrase break ended 0.42 s or more into the cut, the pause before a word 0.28 s


def char_times(words):
    chars = []
    for w in words:
        n = len(w["word"])
        for k, c in enumerate(w["word"]):
            chars.append((c, w["start"] + (w["end"] - w["start"]) * k / n, w["start"] + (w["end"] - w["start"]) * (k + 1) / n))
    return chars


def find(chars, spellings):
    text = "".join(c for c, _, _ in chars)
    m = re.search("|".join(map(re.escape, spellings)), text)
    return (chars[m.start()][1], chars[m.end() - 1][2]) if m else None


def voiced_runs(audio, sr, min_pause=PAUSE_FRAMES):
    """Voiced stretches (10 ms frames above -40 dB) as [start, end) seconds, split at pauses of min_pause frames or
    more; a voiced blip under BLIP_FRAMES inside a pause counts as silence."""
    on = level_db(audio, sr) > -40
    i = 0
    while i < len(on):  # a voiced blip under 30 ms inside a pause is noise, not speech
        j = i
        while j < len(on) and on[j] == on[i]:
            j += 1
        if on[i] and j - i < BLIP_FRAMES:
            on[i:j] = False
        i = j
    runs, start, gap = [], None, 0
    for i, v in enumerate(on):
        if v:
            if start is None:
                start = i
            gap, last = 0, i
        elif start is not None:
            gap += 1
            if gap >= min_pause:
                runs.append((start, last + 1))
                start = None
    if start is not None:
        runs.append((start, last + 1))
    return [(a / 100, b / 100) for a, b in runs]


def shape(path, spellings, pattern, isolated, one_phrase=False, max_rerise=1.5):
    audio, sr = load_mono(path)
    text, words = asr(path)
    clamp_to_onset(words, audio, sr)
    runs = voiced_runs(audio, sr)
    span = ((runs[0][0], runs[-1][1]) if runs else None) if isolated else find(char_times(words), spellings)
    if span is None:
        return {"file": path, "asr_text": text, "found": False, "ok": False}
    n = len(pattern)
    d = (span[1] - span[0]) / n
    f0, tt = pyworld.harvest(audio, sr, frame_period=5.0)
    st = []
    for k in range(n):
        seg = f0[(tt >= span[0] + k * d) & (tt < span[0] + (k + 1) * d) & (f0 > 0)]
        st.append(float(12 * np.log2(np.median(seg))) if len(seg) else None)
    base = next((x for x in st if x is not None), None)
    rel = [None if x is None or base is None else round(x - base, 2) for x in st]
    highs = [v for v, p in zip(rel, pattern) if p == "H" and v is not None]
    if rel[0] is None or rel[1] is None or len(highs) < 2:
        return {"file": path, "asr_text": text, "found": True, "ok": False, "st": rel, "note": "pitch not measurable"}
    rise, spread = rel[1] - rel[0], max(highs) - min(highs)
    pairs = [(1.0 if p == "H" else 0.0, v) for v, p in zip(rel, pattern) if v is not None]
    corr = float(np.corrcoef(*zip(*pairs))[0, 1]) if len({p for p, _ in pairs}) > 1 else None
    res = {"file": path, "asr_text": text, "found": True, "ok": bool(rise >= 1.0 and spread <= 2.0), "rise": round(rise, 2),
           "spread": round(spread, 2), "corr": None if corr is None or not np.isfinite(corr) else round(corr, 3), "st": rel}
    if one_phrase:
        if isolated and len(runs) > 1:
            return {**res, "ok": False, "note": f"pause of 80 ms or more inside the word ({len(runs)} voiced runs)"}
        if any(v is None for v in rel):
            return {**res, "ok": False, "note": "pitch not measurable on every mora"}
        peak = 1 + int(np.argmax(rel[1:3]))
        dip = peak + 1 + int(np.argmin(rel[peak + 1: len(rel) - 1]))
        res["rerise"] = round(max(rel[dip + 1:]) - rel[dip], 2)
        res["ok"] = bool(res["rerise"] <= max_rerise)
    return res


def quietest(lvl, t, reach=0.06):
    """The quietest 10 ms frame within +-reach of t (whisper's word edges are only roughly placed)."""
    lo, hi = max(0, int((t - reach) * 100)), min(len(lvl), int((t + reach) * 100))
    return (lo + int(np.argmin(lvl[lo:hi]))) / 100 if hi > lo else t


def extract(path, spellings, outdir):
    audio, sr = sf.read(path)
    mono = audio.mean(axis=1) if audio.ndim > 1 else audio
    text, words = asr(path)
    span = find(char_times(words), spellings)
    if span is None:
        print(path, "word not found:", text)
        return
    lvl = level_db(mono.astype(np.float64), sr)
    on = np.where(lvl > -40)[0]
    onset = max(0, on[0] - 2) / 100 if len(on) else 0.0
    # never start inside the previous word: begin at the voice after the last pause of 80 ms or more that ends before
    # the word. whisper puts word starts early (0.28 s into the previous word, measured), so a pause ending up to
    # START_SLACK after its start still counts; a later pause lies inside the word and stays in the cut
    before = [a for a, _ in voiced_runs(mono.astype(np.float64), sr) if a <= span[0] + START_SLACK]
    start, cut = max(onset, quietest(lvl, span[0]), before[-1] if before else 0.0), quietest(lvl, span[1])
    out = os.path.join(outdir, os.path.basename(path))
    sf.write(out, audio[int(start * sr): int(cut * sr)].astype(np.float32), sr, subtype="PCM_16")
    print(out, f"{cut - start:.2f}s", "take:", text, "| cut heard as:", asr(out)[0])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["shape", "extract"])
    ap.add_argument("out")
    ap.add_argument("wavs", nargs="+")
    ap.add_argument("--spellings", required=True)
    ap.add_argument("--pattern", default="")
    ap.add_argument("--isolated", action="store_true")
    ap.add_argument("--one-phrase", action="store_true")
    ap.add_argument("--max-rerise", type=float, default=1.5)
    a = ap.parse_args()
    spellings = a.spellings.split(",")
    if a.mode == "extract":
        os.makedirs(a.out, exist_ok=True)
        for p in a.wavs:
            extract(p, spellings, a.out)
        return
    res = json.load(open(a.out, encoding="utf-8")) if os.path.exists(a.out) else {}
    for p in a.wavs:
        if p not in res:
            res[p] = shape(p, spellings, a.pattern, a.isolated, a.one_phrase, a.max_rerise)
            print(json.dumps(res[p], ensure_ascii=False), flush=True)
            json.dump(res, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
