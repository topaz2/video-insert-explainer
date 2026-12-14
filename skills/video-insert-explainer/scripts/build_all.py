"""Render the deliverable from a project config, each stage starting as soon as its inputs exist.

usage: python3 build_all.py <project.json> <out.mp4> [--narrate] [--tts-workers N] [--skip-insert] [--sequential]
                            [--preset slow]   (x264 preset of the final encode; default medium)

Stages (<- the stages each one waits for):
  narrate   build_narration.py --engine clone (TTS workers on the GPU; only with --narrate - without it the
            chosen narration, timeline.json and narration_full.wav, must already exist)
  plates    plates.py                                                    (config only: runs alongside the TTS)
  resolve   resolve_events.py: events.template + timeline -> events      <- narrate
  telops    make_telops.py                                               <- resolve
  zoomcheck zoom_check.py: no zoom pushes slide content under a subtitle  <- telops (fails before the long render)
  mix       build_audio.py: full soundtrack                              <- resolve
  master    loudness.py normalize, two-pass (config "master": I, TP, LRA) <- mix
  insert    build_insert.py --render                                     <- zoomcheck
            (--skip-insert reuses <work>/insert.mp4 when it exists)
  assemble  assemble.py -> out.mp4 (never overwrites)                    <- plates, insert, master
  check     check_output.py (frames, sync, loudness, black/freeze)       <- assemble
  verify    verify_frames.py sheets from config "checks"                 <- assemble
With several inserts ("inserts" in the config) narrate, resolve, telops, zoomcheck and insert run once per insert
on its derived config (<work>/inserts/<id>.json), named <stage>-<id> with logs to match; the narrations run one
after another (they share the GPU), everything else per insert runs side by side; mix waits for every resolve and
assemble for every insert render. --skip-insert then reuses each <work of the insert>/insert.mp4 that exists.
So the insert render overlaps the soundtrack and loudnorm, and the two QA stages run together. Nothing here
shares the GPU with the TTS; run score.py (whisper) only after the narration is generated.
Measured (8.8 min source, 31 s insert): old script (x264 slow) 213 s; graph 196 s with slow, 149 s with medium.
assemble's full re-encode (already multithreaded) takes 146 s / 102 s of it and has nothing to run beside it.
Each stage writes <work>/logs/<stage>.log and the run ends with a wall-clock table. A failing stage stops the
run: stages still running are terminated, the failing log's tail is printed, and the exit status is 1; Ctrl-C or
SIGTERM stops every running stage the same way (exit 130). insert.mp4 and out.mp4 are written as *.part.mp4 and
renamed when their stage succeeds, so a stopped run leaves nothing that --skip-insert or the next run would reuse.
--sequential runs the same stages one at a time (comparison, or a machine short of memory).
"""

import argparse
import os
import signal
import subprocess
import sys
import time

from common import Project

HERE = os.path.dirname(os.path.abspath(__file__))


def stages_for(pj, cfg, out, a):
    py, work = sys.executable, pj.p(pj.get("work_dir", "work"))
    s = lambda name: os.path.join(HERE, name)  # noqa: E731
    mix, final = (os.path.join(work, n) for n in ("audio_mix.wav", "audio_final.wav"))
    m = pj.get("master", {})
    sync = ",".join(str(t) for t in pj.get("qa.sync_times", []))
    dlg = pj.get("qa.dialogue")
    multi = "inserts" in pj.cfg
    st, resolves, renders, inserts, prev_narrate = [], [], [], [], None
    for ins in pj.inserts:
        icfg = ins.path
        tag = (lambda name: f"{name}-{ins.get('insert_id')}") if multi else (lambda name: name)  # noqa: E731
        insert = os.path.join(ins.p(ins.get("work_dir", "work")), "insert.mp4")
        if a.narrate:  # one after another: each narration loads the TTS model on the GPU
            st.append((tag("narrate"), [prev_narrate] if prev_narrate else [],
                       [py, s("build_narration.py"), icfg, "--engine", "clone",
                        *(["--workers", str(a.tts_workers)] if a.tts_workers else [])]))
            prev_narrate = tag("narrate")
        st += [
            (tag("resolve"), [tag("narrate")] if a.narrate else [],
             [py, s("resolve_events.py"), ins.p(ins.get("events_template")), ins.p(ins.get("narration.timeline")),
              ins.p(ins.get("events"))]),
            (tag("telops"), [tag("resolve")], [py, s("make_telops.py"), icfg]),
            (tag("zoomcheck"), [tag("telops")], [py, s("zoom_check.py"), icfg]),
        ]
        resolves.append(tag("resolve"))
        if not (a.skip_insert and os.path.exists(insert)):  # rendered under another name: never reuse a stopped one
            st.append((tag("insert"), [tag("zoomcheck")], [py, s("build_insert.py"), icfg, "--render", part(insert)],
                       (part(insert), insert)))
            renders.append(tag("insert"))
        inserts.append(insert)
    st += [
        ("plates", [], [py, s("plates.py"), cfg]),
        ("mix", resolves, [py, s("build_audio.py"), cfg, mix]),
        ("master", ["mix"], [py, s("loudness.py"), "normalize", mix, final, "--I", str(m.get("I", -14)),
                             "--TP", str(m.get("TP", -1)), "--LRA", str(m.get("LRA", 11)), "--sr", str(pj.sr)]),
        ("assemble", ["plates", "master"] + renders,
         [py, s("assemble.py"), cfg, ",".join(inserts), final, part(out), *(["--preset", a.preset] if a.preset else [])],
         (part(out), out)),
        ("check", ["assemble"], [py, s("check_output.py"), cfg, out, *(["--sync", sync] if sync else []),
                                 *(["--dialogue", f"{dlg[0]},{dlg[1]}"] if dlg else [])]),
        ("verify", ["assemble"], [py, s("verify_frames.py"), cfg, out, os.path.join(work, "verify")]),
    ]
    return [(*x, None)[:4] for x in st]


def part(path):
    root, ext = os.path.splitext(path)
    return f"{root}.part{ext}"


def kill_group(p):
    try:
        os.killpg(p.pid, signal.SIGTERM)  # the whole group: build_narration has TTS workers of its own
    except (ProcessLookupError, PermissionError):
        pass


def stop(running):
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # a second Ctrl-C must not leave the remaining stages running
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    for p, _, _ in running.values():
        kill_group(p)
    for p, _, log in running.values():
        p.wait()
        log.close()


def interrupted(*_):
    raise KeyboardInterrupt


def run_graph(stages, logs, sequential):
    t_start, pending, running, done = time.time(), list(stages), {}, {}
    clock = lambda: time.time() - t_start  # noqa: E731
    signal.signal(signal.SIGINT, interrupted)  # also when started in the background, where SIGINT comes in ignored
    signal.signal(signal.SIGTERM, interrupted)
    try:
        while pending or running:
            for st in list(pending):
                name, deps, cmd, _ = st
                if all(d in done for d in deps) and not (sequential and running):
                    log = open(os.path.join(logs, name + ".log"), "w")
                    p = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
                    running[name] = (p, clock(), log)
                    pending.remove(st)
                    print(f"[{clock():7.1f}s] start {name}", flush=True)
            for name, (p, t0, log) in list(running.items()):
                rc = p.poll()
                if rc is None:
                    continue
                log.close()
                del running[name]
                if rc:
                    kill_group(p)
                    stop(running)
                    path = os.path.join(logs, name + ".log")
                    print(f"[{clock():7.1f}s] FAILED {name} (exit {rc}); last lines of {path}:", flush=True)
                    print("".join(open(path, encoding="utf-8", errors="replace").readlines()[-20:]), flush=True)
                    return 1
                rename = next(st[3] for st in stages if st[0] == name)
                if rename:
                    os.replace(*rename)
                done[name] = (t0, clock())
                print(f"[{clock():7.1f}s] done  {name} ({done[name][1] - t0:.1f}s)", flush=True)
            time.sleep(0.2)
    except KeyboardInterrupt:
        stop(running)
        print(f"[{clock():7.1f}s] interrupted; stopped {', '.join(running) or 'nothing'}", flush=True)
        return 130
    except BaseException:
        stop(running)
        raise
    print(f"{'stage':10} {'start':>8} {'end':>8} {'took':>8}")
    for name, (t0, t1) in done.items():
        print(f"{name:10} {t0:8.1f} {t1:8.1f} {t1 - t0:8.1f}")
    print(f"{'total':10} {'':8} {clock():8.1f}")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("out")
    ap.add_argument("--narrate", action="store_true")
    ap.add_argument("--tts-workers", type=int, default=0)
    ap.add_argument("--skip-insert", action="store_true")
    ap.add_argument("--preset", default="", help="x264 preset of the final encode (assemble.py; default medium)")
    ap.add_argument("--sequential", action="store_true")
    a = ap.parse_args()
    pj = Project(a.project)
    if os.path.exists(a.out):
        raise SystemExit(f"{a.out} exists; not overwriting")
    work = pj.p(pj.get("work_dir", "work"))
    logs = os.path.join(work, "logs")
    os.makedirs(logs, exist_ok=True)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    stages = stages_for(pj, pj.path, os.path.abspath(a.out), a)
    for st in stages:
        if st[3] and os.path.exists(st[3][0]):
            os.unlink(st[3][0])  # left by a stopped run; assemble.py would refuse to overwrite it
    rc = run_graph(stages, logs, a.sequential)
    if rc == 0:
        print("done", a.out)
    return rc


if __name__ == "__main__":
    sys.exit(main())
