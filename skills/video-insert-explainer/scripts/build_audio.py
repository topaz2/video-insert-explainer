"""Assemble the full soundtrack (before loudnorm) at sample_rate stereo float: the source with word/line
replacements (anywhere on the source timeline, before or after a cut), split into source pieces with each insert
(narration, sound effects, interjections) between them.

usage: python3 build_audio.py <project.json> <out.wav> [--extra-db X]

Boundaries are whole video frames (spf = sample_rate / fps samples each), so audio and video cannot drift:
  source [0, cut_1) | insert 1 | source [resume_1, cut_2) | insert 2 | ... | source [resume_n, base_frames);
  resume = cut unless the insert skips source frames. One insert: source [0, cut) | insert | source [resume, end).
Each insert's narration, events and narration gain come from its own (derived) config, so qa.dialogue and
audio.narration_gain_db can differ per insert (a different speaker each time).
Config "audio":
  narration_gain_db  gain for the placed narration, or "auto" (the default when absent): the integrated loudness of
                     the source dialogue window (config qa.dialogue [start, dur] on the work copy) minus that of
                     narration_full.wav, so the insert matches the dialogue before the cut; the value is printed
  extra_db           added to narration AND sound effects, keeping their gap (CLI --extra-db overrides)
  replacements       [{"type": "word", "file", "start"|"end", "xfade": 0.02}  -> mute the source under the clip
                      {"type": "line", "file", "start", "xfade": 0.03}]      -> clip already contains the source
                                                                              context (line_replace.py); swap it in
Sound effects and interjection sounds come from the resolved events ("sfx", "interjections").
Interjections cut from the source keep their original level.
"""

import subprocess
import sys

import numpy as np
import soundfile as sf

from common import Project, ff
from loudness import measure


def load(path, sr):
    a, r = sf.read(path, dtype="float32", always_2d=True)
    if r != sr:
        raise SystemExit(f"{path}: {r} Hz, expected {sr}")
    return np.repeat(a, 2, axis=1) if a.shape[1] == 1 else a[:, :2]


def base_audio(path, sr):
    raw = subprocess.run([ff(), "-hide_banner", "-loglevel", "error", "-i", path, "-vn", "-f", "f32le", "-ac", "2",
                          "-ar", str(sr), "-"], check=True, capture_output=True).stdout
    return np.frombuffer(raw, dtype=np.float32).reshape(-1, 2).copy()


def ramp(n, up):
    r = np.linspace(0.0, 1.0, n, dtype=np.float32)[:, None]
    return r if up else 1.0 - r


def add(dst, clip, start, gain_db=0.0):
    end = min(len(dst), start + len(clip))
    if end > start:
        dst[start:end] += clip[: end - start] * 10 ** (gain_db / 20)


def narration_gain(pj, cfg):
    gain = cfg.get("narration_gain_db", "auto")
    if gain != "auto":
        return float(gain)
    window = pj.get("qa.dialogue")
    if not window:
        raise SystemExit('audio.narration_gain_db "auto" needs qa.dialogue [start, dur] (source dialogue near the cut)')
    dialogue = measure(pj.base, window[0], window[1])["I"]
    narration = measure(pj.p(pj.get("narration.full")))["I"]
    gain = round(dialogue - narration, 1)
    print(f"narration_gain_db auto: dialogue {dialogue} LUFS ({window[0]}+{window[1]} s) - narration {narration} LUFS "
          f"= {gain:+.1f} dB")
    return gain


def insert_audio(ins, extra, sr):
    """The soundtrack of one insert: narration at its gain, sound effects and interjections from its events."""
    cfg = ins.get("audio", {})
    at = lambda t: round(t * sr)  # noqa: E731
    out = np.zeros((ins.insert_frames * ins.spf, 2), np.float32)
    add(out, load(ins.p(ins.get("narration.full")), sr), 0, narration_gain(ins, cfg) + extra)
    for fx in ins.events.get("sfx", []):
        clip = load(ins.p(fx["file"]), sr)
        for t in fx["times"]:
            add(out, clip, at(t), fx.get("gain_db", 0.0) + extra)
    for ij in ins.events.get("interjections", []):
        if ij.get("sound"):
            add(out, load(ins.p(ij["sound"]), sr), at(ij["t"]))
    return out


def main():
    pj = Project(sys.argv[1])
    out = sys.argv[2]
    cfg = pj.get("audio", {})
    extra = float(sys.argv[sys.argv.index("--extra-db") + 1]) if "--extra-db" in sys.argv else cfg.get("extra_db", 0.0)
    sr, spf = pj.sr, pj.spf
    at = lambda t: round(t * sr)  # noqa: E731
    orig = base_audio(pj.base, sr)
    total = pj.base_frames * spf
    if len(orig) < total:
        orig = np.concatenate([orig, np.zeros((total - len(orig), 2), np.float32)])
    # source stretches the inserts replace: [cut, resume), as sample ranges (empty when nothing is skipped)
    gaps = [(i.cut_frame * spf, i.resume_frame * spf) for i in pj.inserts]

    # replacements work on the whole source timeline (before the split), like the plates
    src = orig[:total].copy()
    for rp in cfg.get("replacements", []):
        clip = load(pj.p(rp["file"]), sr)
        if rp["type"] == "line":
            # the clip covers [start, start+len) on the source timeline; cross-fade both edges into the source
            xf, s0 = at(rp.get("xfade", 0.03)), at(rp["start"])
            e0 = s0 + len(clip)
            seg = clip.copy()
            seg[:xf] = src[s0: s0 + xf] * ramp(xf, False) + seg[:xf] * ramp(xf, True)
            seg[-xf:] = seg[-xf:] * ramp(xf, False) + src[e0 - xf: e0] * ramp(xf, True)
            src[s0:e0] = seg
        else:
            # mute the source under the new word with fades centred on its edges (no gap of full silence)
            xf = at(rp.get("xfade", 0.02))
            hx = xf // 2
            s0 = at(rp["start"]) if "start" in rp else at(rp["end"]) - len(clip)
            e0 = s0 + len(clip)
            m0, m1 = s0 - hx, e0 - hx
            src[m0: m0 + xf] *= ramp(xf, False)
            src[m0 + xf: m1] = 0
            src[m1: m1 + xf] *= ramp(xf, True)
            add(src, clip, s0)
        if any(s0 < g1 and g0 < e0 for g0, g1 in gaps):
            print(f'WARNING replacement {rp["file"]} straddles a cut or a skipped stretch; move the cut or the replacement')

    fade = at(pj.get("audio.fade_at_cut", 0.05))
    parts, report, start = [], [], 0
    for n, ins in enumerate(pj.inserts, start=1):
        piece = src[start: ins.cut_frame * spf].copy()
        f = min(fade, len(piece) // 2)  # a piece between two close inserts can be shorter than both fades
        if start and f:
            piece[:f] *= ramp(f, True)
        if f:
            piece[-f:] *= ramp(f, False)
        ia = insert_audio(ins, extra, sr)
        parts += [piece, ia]
        report.append(f"source {start / sr:.3f}-{ins.cut_frame * spf / sr:.3f} + insert {n} {len(ia) / sr:.3f}")
        start = ins.resume_frame * spf
    tail = src[start:].copy()
    f = min(fade, len(tail))
    if f:
        tail[:f] *= ramp(f, True)
    parts.append(tail)
    report.append(f"source {start / sr:.3f}-{total / sr:.3f}")
    full = np.concatenate(parts)
    sf.write(out, full, sr, subtype="FLOAT")
    print(f"{out}: {len(full) / sr:.4f} s ({'; '.join(report)}); peak {20 * np.log10(np.abs(full).max() + 1e-12):.1f} dBFS")


if __name__ == "__main__":
    main()
