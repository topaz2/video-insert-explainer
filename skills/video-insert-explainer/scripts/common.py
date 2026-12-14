"""Shared helpers: project config, frame math, ffmpeg, fonts, colors, easing.

Every script takes the project config (see project.example.json). Relative paths in the config are resolved
against the config file's directory (or its "_root", which derived insert configs carry). Frame math lives only
here so the video and audio sides cannot drift:

  cut_frame     the freeze frame is cut_frame - 1; the insert starts after it
  resume_frame  first source frame shown AFTER the insert: cut_frame, or later when "cut.resume" skips source
                frames (a replaced stretch, such as a news report whose words the insert takes over)
  insert_frames round(insert_len * fps), insert_len from the resolved events JSON
  base_frames   frame count of the work copy (ffprobe)
  spf           audio samples per video frame (sample_rate / fps, must be an integer)

One insert: "cut": {"time": t, "resume": t2 (optional)}. Several: "inserts": [{"id", "cut", "resume", ...}], each
entry overriding the top-level keys it names (slides, narration, tts, events_template, events, work_dir, qa, ...),
deep-merged. insert_configs() writes one derived single-insert config per entry to <work>/inserts/<id>.json, and
every per-insert script (build_narration, resolve_events, make_telops, build_insert, preview, ...) runs on that
file unchanged. The whole-video scripts (plates, build_audio, assemble, check_output, verify_frames) take the main
config and walk the inserts in order through Project.inserts.
"""

import copy
import json
import math
import os
import shutil
import subprocess

from PIL import ImageFont

W, H = 1920, 1080


def ff(name="ffmpeg"):
    path = os.environ.get(name.upper()) or shutil.which(name)
    if not path:
        raise SystemExit(f"{name} not found (set ${name.upper()})")
    return path


class Project:
    def __init__(self, path):
        self.path = os.path.abspath(path)
        with open(self.path, encoding="utf-8") as f:
            self.cfg = json.load(f)
        self.root = self.cfg.get("_root") or os.path.dirname(self.path)
        self.fps = int(self.cfg.get("fps", 30))
        self.sr = int(self.cfg.get("sample_rate", 48000))
        if self.sr % self.fps:
            raise SystemExit(f"sample_rate {self.sr} is not a multiple of fps {self.fps}")
        self.spf = self.sr // self.fps
        self.source_fps = float(self.cfg["source"].get("measured_fps", self.fps))
        self._base_frames = None
        self._events = None
        self._inserts = None
        if "inserts" in self.cfg:
            self.cut_frame = self.resume_frame = None  # per insert: see .inserts
        else:
            self.cut_frame = self.frame_at(self.cfg["cut"]["time"])
            self.resume_frame = self.frame_at(self.cfg["cut"].get("resume", self.cfg["cut"]["time"]))
            if self.resume_frame < self.cut_frame:
                raise SystemExit("cut.resume is before cut.time")

    def frame_at(self, t):
        """First frame at or after time t (a cut at t keeps every frame that starts before t)."""
        return math.ceil(t * self.fps - 1e-6)

    def p(self, rel):
        """Config-relative path -> absolute path."""
        return rel if os.path.isabs(rel) else os.path.join(self.root, rel)

    def get(self, dotted, default=None):
        cur = self.cfg
        for k in dotted.split("."):
            if not isinstance(cur, dict) or k not in cur:
                return default
            cur = cur[k]
        return cur

    @property
    def base(self):
        return self.p(self.cfg["source"]["work_copy"])

    @property
    def base_frames(self):
        if self._base_frames is None:
            out = subprocess.run([ff("ffprobe"), "-v", "error", "-select_streams", "v:0", "-count_packets",
                                  "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", self.base],
                                 check=True, capture_output=True, text=True).stdout.strip()
            self._base_frames = int(out.split(",")[0])
        return self._base_frames

    @property
    def events(self):
        if self._events is None:
            with open(self.p(self.cfg["events"]), encoding="utf-8") as f:
                self._events = json.load(f)
        return self._events

    @property
    def insert_frames(self):
        return round(self.events["insert_len"] * self.fps)

    def insert_configs(self):
        """Write one derived single-insert config per "inserts" entry; return their paths in insert order."""
        if "inserts" not in self.cfg:
            return [self.path]
        out_dir = self.p(os.path.join(self.get("work_dir", "work"), "inserts"))
        os.makedirs(out_dir, exist_ok=True)
        cfgs, prev_resume = [], None
        for ins in self.cfg["inserts"]:
            if prev_resume is not None and self.frame_at(ins["cut"]) <= self.frame_at(prev_resume):
                raise SystemExit(f'insert {ins["id"]}: cut {ins["cut"]} must come after the previous resume {prev_resume}')
            prev_resume = ins.get("resume", ins["cut"])
            cfg = deep_merge({k: v for k, v in self.cfg.items() if k not in ("inserts", "checks", "plates")},
                             {k: v for k, v in ins.items() if k not in ("id", "cut", "resume")})
            cfg["cut"] = {"time": ins["cut"], "resume": prev_resume}
            if "work_dir" not in ins:  # freeze frame, telops and renders of each insert need their own folder
                cfg["work_dir"] = os.path.join(self.get("work_dir", "work"), ins["id"])
            cfg["insert_id"] = ins["id"]
            cfg["_root"] = self.root
            cfgs.append(cfg)
        owner = {}  # two inserts writing one file would overwrite each other in the parallel stages
        for cfg in cfgs:
            nar = cfg.get("narration", {})
            for key, rel in (("id", cfg["insert_id"]), ("work_dir", cfg["work_dir"]), ("events", cfg.get("events")),
                             ("narration.clips_dir", nar.get("clips_dir", DEFAULT_CLIPS_DIR)),
                             *((f"narration.{k}", nar.get(k)) for k in ("timeline", "full"))):
                if rel is None:
                    continue
                spot = (key, rel if key == "id" else os.path.normpath(self.p(rel)))
                if spot in owner:
                    raise SystemExit(f'inserts {owner[spot]} and {cfg["insert_id"]} share {key} {rel}: '
                                     "give each insert its own")
                owner[spot] = cfg["insert_id"]
        paths = []
        for cfg in cfgs:
            path = os.path.join(out_dir, f'{cfg["insert_id"]}.json')
            text = json.dumps(cfg, ensure_ascii=False, indent=1)
            if not os.path.exists(path) or open(path, encoding="utf-8").read() != text:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(text)
            paths.append(path)
        return paths

    @property
    def inserts(self):
        """[Project] of every insert in order (just [self] for a single-insert config)."""
        if self._inserts is None:
            self._inserts = [self] if "inserts" not in self.cfg else [Project(p) for p in self.insert_configs()]
            for ins in self._inserts:
                ins._base_frames = ins._base_frames or self._base_frames
        return self._inserts

    @property
    def out_frames(self):
        """Frame count of the final video: the source minus every skipped stretch, plus every insert."""
        return self.base_frames + sum(i.insert_frames - (i.resume_frame - i.cut_frame) for i in self.inserts)

    def insert_start(self, n=1):
        """Output frame where insert n (1-based) starts."""
        out = 0
        prev = 0
        for k, ins in enumerate(self.inserts, start=1):
            out += ins.cut_frame - prev
            if k == n:
                return out
            out += ins.insert_frames
            prev = ins.resume_frame
        raise SystemExit(f"no insert {n}")

    def out_frame(self, axis, t):
        """Output frame for a time on the source axis ('o') or on insert n's axis ('T' = 'T1', 'T2', ...)."""
        if axis.startswith("T"):
            return self.insert_start(int(axis[1:] or 1)) + round(t * self.fps)
        k = round(t * self.fps)
        shift = 0
        for ins in self.inserts:
            if k < ins.cut_frame:
                break
            if k < ins.resume_frame:
                raise SystemExit(f"source time {t} falls in the stretch skipped by an insert "
                                 f"({ins.cut_frame / self.fps:.3f}-{ins.resume_frame / self.fps:.3f})")
            shift += ins.insert_frames - (ins.resume_frame - ins.cut_frame)
        return k + shift


def deep_merge(base, over):
    out = copy.deepcopy(base)
    for k, v in over.items():
        out[k] = deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else copy.deepcopy(v)
    return out


DEFAULT_CLIPS_DIR = "work/narration/clips"
FLASH_HALF = 0.08  # white flash: rises over the last 0.08 s of the insert, falls over the first 0.08 s after it

_fonts = {}


def font(project_or_pattern, weight, size):
    pattern = project_or_pattern if isinstance(project_or_pattern, str) else \
        project_or_pattern.get("style.font_pattern", "/System/Library/Fonts/ヒラギノ角ゴシック W{}.ttc")
    key = (pattern, weight, size)
    if key not in _fonts:
        _fonts[key] = ImageFont.truetype(pattern.format(weight), size)
    return _fonts[key]


def hexrgb(h, a=255):
    h = h.lstrip("#")
    return tuple(int(h[i: i + 2], 16) for i in (0, 2, 4)) + (a,)


def clamp01(x):
    return max(0.0, min(1.0, x))


def ease_in_out(x):
    x = clamp01(x)
    return 3 * x * x - 2 * x * x * x


def ease_out(x):
    return 1 - (1 - clamp01(x)) ** 3


def ease_in(x):
    return clamp01(x) ** 3


def back(c1):
    c3 = c1 + 1
    return lambda x: 1 + c3 * (clamp01(x) - 1) ** 3 + c1 * (clamp01(x) - 1) ** 2


def back_with_overshoot(target):
    """ease-out-back whose peak overshoots by `target` (e.g. 0.06 = 6%)."""
    lo, hi = 0.0, 3.0
    for _ in range(60):
        mid = (lo + hi) / 2
        peak = max(back(mid)(i / 1000) for i in range(1001))
        lo, hi = (mid, hi) if peak < 1 + target else (lo, mid)
    return back(lo)


def lerp(a, b, r):
    return a + (b - a) * r


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, **kw)


if __name__ == "__main__":
    import sys
    # python3 common.py <project.json>: write the derived per-insert configs and print their paths
    for path in Project(sys.argv[1]).insert_configs():
        print(path)
