"""Pick one TTS take per sentence from score.py results and write the picks into the project config.

usage: $VIE_TTS_PY pick_takes.py <project.json> <scores.json> [<scores2.json> ...] --texts texts.json
                                 [--min-asr 0.95] [--max-kana-errors 1]
                                 [--key-word 機能追加,キノーツイカ,昨日追加 --shape LHHHLL] [--key narration.take]
                                 [--insert ID] [--dry-run]
(the TTS venv: common.py imports Pillow)

A take is dropped when its whisper reading does not match the script (score.py's asr = 1 - kana error rate):
  - more than --max-kana-errors kana wrong (errors = (1 - asr) x the reading's kana count), or asr below --min-asr
    (a floor; the error count is what stays fair across short and long sentences);
  - for a sentence whose reading contains the key word (--key-word: spellings, any of which counts as present,
    including the homophone whisper writes for it): the transcript (punctuation removed) holds none of them, or the word cut out
    of the take (word_tools.py extract) fails `word_tools.py shape --isolated --one-phrase --pattern <--shape>`, the
    test that the word is said as one accent phrase (no dip-and-rise as in 昨日|追加). Same kana is not enough: a
    homophone reads identically, only the pitch shape tells them apart. --shape is the dictionary pattern and only
    sets the mora count.
With several inserts, pass the main project.json and --insert <id>: the picks go into that entry of "inserts"
(the derived <work>/inserts/<id>.json is rewritten from it on the next run, so never write picks there).
Among the takes left the highest total wins. Relative wav paths resolve against the project folder (where score.py
ran). Picks are merged into <key> as {"<id>": "<absolute wav>"}. A sentence with no take left, or a picked wav that
does not exist, is printed and the script exits 1 without writing: generate more seeds or a respelling for that
sentence and score again rather than loosen the rule. Fix spellings whisper writes differently from the reading
(OK, digits, brand words) in fix.json before scoring, so correct takes reach asr 1.0.
The shape check runs <asr python> word_tools.py (VIE_ASR_PY from $VIE_HOME/env.sh, or --asr-python).

Defaults from one full run (18 sentences x 3 seeds, 2026-12): misreads were a dropped interjection (2 kana wrong),
a key word heard as another word (key word absent) and a dropped particle in a 23-kana sentence (asr 0.913); every
take that read the script had at most 1 kana wrong and asr >= 0.957.
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile

from common import Project

HERE = os.path.dirname(os.path.abspath(__file__))
PUNCT = str.maketrans("", "", "、。，．,.!?！？ 　「」")


def kana_errors(row):
    n = sum(len(p["kana"]) for p in row.get("phrases", []))
    return round((1 - row["asr"]) * n) if n else (0 if row["asr"] >= 1 else 99)


def shape_ok(wav, spellings, pattern, asr_py):
    with tempfile.TemporaryDirectory() as tmp:
        tool = os.path.join(HERE, "word_tools.py")
        subprocess.run([asr_py, tool, "extract", tmp, "--spellings", ",".join(spellings), wav],
                       capture_output=True, text=True)
        cut = os.path.join(tmp, os.path.basename(wav))
        if not os.path.exists(cut):
            return False, "key word not found"
        out = os.path.join(tmp, "shape.json")
        subprocess.run([asr_py, tool, "shape", out, "--spellings", ",".join(spellings), "--pattern", pattern,
                        "--isolated", "--one-phrase", cut], capture_output=True, text=True)
        data = json.load(open(out, encoding="utf-8"))
        res = next(iter(data.values())) if isinstance(data, dict) else data[0]
        return bool(res.get("ok")), f"key word not one phrase (rerise {res.get('rerise')}) {res.get('note', '')}".strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("scores", nargs="+")
    ap.add_argument("--texts", required=True)
    ap.add_argument("--min-asr", type=float, default=0.95)
    ap.add_argument("--max-kana-errors", type=int, default=1)
    ap.add_argument("--key-word", default="")
    ap.add_argument("--shape", default="")
    ap.add_argument("--asr-python", default=os.environ.get("VIE_ASR_PY", ""))
    ap.add_argument("--key", default="narration.take")
    ap.add_argument("--insert", default="", help='id of the "inserts" entry the picks belong to')
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    spellings = [w for w in a.key_word.split(",") if w]
    if spellings and not (a.shape and a.asr_python):
        sys.exit("--key-word needs --shape and the ASR python (--asr-python or VIE_ASR_PY)")
    pj = Project(a.project)
    texts = json.load(open(a.texts, encoding="utf-8"))
    rows = []
    for path in a.scores:
        data = json.load(open(path, encoding="utf-8"))
        rows += [{**r, "file": pj.p(r["file"])} for r in (data if isinstance(data, list) else data.values())]
    picks, failed = {}, []
    for t in texts:
        sid, keyed = t["id"], any(w in t["reading"] for w in spellings)
        for r in sorted((r for r in rows if r["id"] == sid), key=lambda r: -r["total"]):
            errs = kana_errors(r)
            why = None
            if r["asr"] < a.min_asr or errs > a.max_kana_errors:
                why = f"{errs} kana wrong"
            elif keyed and not any(w in r["asr_text"].translate(PUNCT) for w in spellings):
                why = "key word not heard"
            elif keyed and sid not in picks:
                ok, note = shape_ok(r["file"], spellings, a.shape, a.asr_python)
                why = None if ok else note
            if why is None and sid not in picks:
                picks[sid] = r["file"]
            mark = "*" if picks.get(sid) == r["file"] and why is None else ("x" if why else " ")
            print(f"{mark} {sid:<10} {r['total']:5.1f}  asr {r['asr']:.3f}  {os.path.basename(r['file']):<22} "
                  f"{r['asr_text']}{'  <- ' + why if why else ''}")
        if sid not in picks:
            failed.append(f"{sid} (no take passes)")
        elif not os.path.exists(picks[sid]):
            failed.append(f"{sid} (missing file {picks[sid]})")
    if failed:
        print("NOT WRITTEN - " + "; ".join(failed))
        sys.exit(1)
    if a.dry_run:
        return
    cfg = json.load(open(a.project, encoding="utf-8"))
    node = cfg
    if a.insert:
        node = next((i for i in cfg.get("inserts", []) if i["id"] == a.insert), None)
        if node is None:
            sys.exit(f'no "inserts" entry with id {a.insert} in {a.project}')
    elif "inserts" in cfg:
        sys.exit("this project has several inserts: pass --insert <id>")
    *parents, last = a.key.split(".")
    for k in parents:
        node = node.setdefault(k, {})
    node[last] = {**node.get(last, {}), **picks}
    with open(a.project, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, ensure_ascii=False, indent=2)
    if a.insert:  # the per-insert scripts read the derived config, so rewrite it now
        from common import Project
        Project(a.project).insert_configs()
    print(f"wrote {len(picks)} picks to {a.key} in {a.project}{f' (insert {a.insert})' if a.insert else ''}")


if __name__ == "__main__":
    main()
