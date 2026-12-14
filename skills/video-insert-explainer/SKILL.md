---
name: video-insert-explainer
description: "One-shot pipeline that pauses an existing video at a chosen moment, inserts a narrated slide explainer (zooms, markers, page turns, subtitles) and returns to the video, optionally with an analogy gag: an object in the video is reframed as the thing being announced and its word is replaced everywhere in the source (burned-in captions covered with Pillow plates, the spoken word re-voiced with a voice clone of the on-screen character). Covers download, cut-point search, script, voice clone (Qwen3-TTS), pitch-accent repair, events-driven rendering, loudness, QA. Triggers: insert slides into a video with narration, explain an announcement inside a video, narrate in a character's voice, replace a word in a video's captions and speech, take over news reports in a video with release notes (themes 回覧板編 / 戦闘機編), 「回覧板編」「戦闘機編」「報道内容をリリースノートと差し替えて」「動画の途中にスライドを挟んで解説」「回覧板みたいに見立てて」「〇〇に見立てて」「キャラの声でナレーション」「動画の字幕とセリフの言葉を差し替えて」. Not for finishing a pptx deck (themed-deck-finishing) or E2E verification videos (playwright-verification-video)."
---

# Video Insert Explainer

Pause a video right after a chosen moment, explain something on slides in the voice of a character from
the video, and return to the video. The worked example of the analogy: a scene where a character delivers a
neighborhood circular becomes the delivery of a feature-update notice; every mention of the circular in the
source - captions and speech - is replaced by the feature-update word, and the delivering character explains
the slides. `scripts/examples/` shows the words themselves: `sentences.json` (the reading text, with the
katakana long-vowel spelling of the key word), `subtitles.json` (the display text) and the plates in
`project.example.json`.

All scripts live in `${CLAUDE_SKILL_DIR}/scripts/` (the `scripts/` folder next to this SKILL.md, wherever the
skill or plugin is installed); the bare script names below are in that folder. They read one project config
(`scripts/examples/project.example.json` has fictional values, `default-video.json` the measured values of the
default video; each script's docstring is its contract).

## Rights gate (before any download or voice work)

- Download only the URL the user gave, or the default video below when the user names none; the output stays a
  local file and the user decides on any publication.
- Cloning a person's or character's voice needs the user's explicit choice for THIS video: set
  `rights.voice_clone_authorized: true` in this project's config. `clone_say.py` refuses any other value.
  Never copy the flag from an earlier project. Never produce output that passes for a real person's statement.
- macOS `say` voices are for timing drafts only (personal, non-commercial license) - never in a deliverable.
- Record in the edit list where every asset came from and how far it may be used (source video, slides,
  cloned voice, interjections cut from the source, synthesized sound effects).

## Inputs (ask once, together)

| Input | Example |
|---|---|
| Source video URL | a public video the user names |
| Insert point | "right after the circular is handed over" (a scene description, not a time) |
| Slide source | images of the announcement slides (fetch them yourself from where the user points) |
| Analogy / word mapping | circular → feature update (object in the video → thing announced); empty = no gag |
| Narrator | which on-screen character speaks; their clean lines become the clone reference |
| Output | default 1920x1080, 30 fps, H.264 crf 18, AAC 48 kHz, -14 LUFS / -1 dBTP, local mp4 |

## Themes (ready presets)

Two presets carry every measurement of their video; offer them by name when the user names no video, and ask
which one when the request fits both:

| Theme | Preset | Video | Shape |
|---|---|---|---|
| 回覧板編 (circular) | `scripts/examples/default-video.json` | https://www.youtube.com/watch?v=fxS4P6IhKxs | one insert after the circular is handed over; the analogy gag replaces 回覧板 with the announced word in captions and speech (see "Default video") |
| 戦闘機編 (fighter jet) | `scripts/examples/fighter-jet.json` | https://www.youtube.com/watch?v=_D04Ypaxmgw | three inserts that take over three news reports: the release notes split into three parts, each read by that report's anchor (field reporter, studio anchor, the grandmother as anchor) |

戦闘機編: at each report the anchor's first words (速報です / 緊急速報です / では速報から) stay, the picture
freezes, the slides grow out of the news screen in the picture (`entry_from`, the TV inset's rect) and the same
anchor's cloned voice reads one third of the notes; the report itself is skipped (`cut` -> `resume`) and the video
comes back with the white flash where it ends. Split the notes by slide count into three parts in reading order
(for 10 slides: 1-3, 4-7, 8-10); each insert has its own slides, sentences, subtitles, events template and voice
reference (the preset's `reference` entries give the excerpt, parts and transcript of each anchor). The ins3
closing line should name what the grandmother's next line あれ refers to (the accident), or the source's 嘘でした
reads as being about the release notes. Slides made full-bleed (content down to the bottom edge) put the
subtitles over their text: lay each one out at about 80 % at the top on its own background colour, so a band of
about 200 px stays free (`zoom_check.py` fails such a page). Rights gate: one confirmation covering all three voices.

## Several inserts

A project may hold `"inserts": [{"id", "cut", "resume", ...}]` instead of `"cut"`; each entry overrides the
top-level keys it names (slides, narration, tts, events_template, events, work_dir, qa, entry_from; deep-merged).
`resume` (also allowed in a single `"cut"`) is where the source continues; frames between cut and resume are
skipped. `python3 common.py project.json` writes one derived single-insert config per entry to
`<work>/inserts/<id>.json`: run `build_narration.py`, `resolve_events.py`, `make_telops.py`, `build_insert.py`,
`preview.py` and `zoom_check.py` on those; `build_all.py`, `build_audio.py`, `assemble.py`, `check_output.py`
and `verify_frames.py` take the main config. `pick_takes.py project.json ... --insert <id>` writes the picks into
that entry (never into a derived file, which is rewritten). In `checks`, `"T2"` / `"T3"` are the times inside the
second and third insert. `qa.sync_times` needs one time in every source piece between inserts, its 2 s window inside the
piece (`check_output.py` fails otherwise). `common.py` refuses a cut that is not after the previous resume (in
frames), duplicate ids, and two inserts that would write one events / narration file. Measured on a synthetic 20 s source with 3 inserts: a resume moved by 0.4 s makes the frame
count NG and the sync of the piece after it -100 ms NG.

## Default video (theme 回覧板編)

When the user picks 回覧板編, or names no video and the request fits only it, build on https://www.youtube.com/watch?v=fxS4P6IhKxs (channel
@AiLabokoikoi, https://www.youtube.com/channel/UCJaIMlyiJSBSgOJVieE_2Hw) with the ready preset
`scripts/examples/default-video.json`. Ask only for the slides (and anything genuinely missing, such as which
announcement they describe); the insert point, the circular → feature-update analogy, the narrator and every
replacement site are already in the preset. The rights gate still applies: ask the user to confirm voice cloning
for this video and set `rights.voice_clone_authorized: true` in the project copy, never in the preset.

What the preset holds (measured on the source; `default_video` carries the recipes, `plates` / `audio` / `checks`
are read by the scripts as is):
- Cut 51.65 s (freeze frame 51.633), right after the delivery scene; the insert returns to 51.65 with the white flash.
- Characters by description: narrator = the white-haired person in patterned clothes who delivers the item;
  listener = the person in the green sweater who receives it.
- Voice references (`default_video.references`): calm = 48.50-50.02 + 0.30 s silence + 54.45-55.25 (mix, no
  music there); shout = 19.80-21.60, 42.20-42.55, 43.30-43.80 joined with 0.30 s gaps, from the demucs vocals of
  the 17.0-60.0 excerpt.
  Cut each part with `ffmpeg -ss <s> -t <len>`, join, and write the transcript from `text` next to it.
- Spoken replacements: S1 = whole shouted line (source line 19.80-21.50, context 18.30-23.00, new line measured
  19.83-21.67) via `clone_say.py` with the shout reference (a copy of project.json whose `tts.ref_*` point at it),
  then `line_replace.py --stem-start 17.0 --context 18.30 23.00 --line 19.80 21.50`; S2 = word in 48.40-49.00
  read inside `carrier_text` with the calm reference, `word_tools.py extract`, then
  `fit_word.py --slot 0.60 --max-tempo 1.10 --match <work copy> --range 48.50 49.00`.
- Burned-in text: plates V1-V6 (mission banner, two captions, a split-screen caption, a zooming prompt field in
  three stages, an inset caption).
- Interjections (`default_video.interjections`): the listener's two short reactions, cut with the
  `interjection_recipe` commands (sound with 10/30 ms fades; face inset crop scaled to 384x216 with a 6 px white
  border); in the events use `pip_pos` [1500, 620] and caption color #8FD694.
- Loudness: the source dialogue just before the cut (40.0-51.6, `qa.dialogue`) measures -13.1 LUFS on the work copy.
The slides and their names, wording and people stay out of the preset; it carries the video side only.

## Environment

- macOS on Apple silicon; Homebrew `ffmpeg` (this build may lack drawtext/subtitles - all text is drawn with
  Pillow), `yt-dlp`, `uv`. `setup.sh` prints the `brew install` line for what is missing (`--install-tools` runs it).
- `bash scripts/setup.sh` builds everything else in parallel, idempotent and resumable (see its header):
  TTS venv (`qwen-tts`, Pillow, numpy, soundfile, librosa - it also runs every media script), ASR/accent venv
  (`mlx-whisper pyopenjtalk-plus pyworld`, `setuptools<81` because pyworld imports `pkg_resources`), stem-separation
  venv (`demucs`, `torch<2.9`; `--no-demucs` skips it), Qwen3-TTS Base + tokenizer (Apache-2.0), whisper
  large-v3-turbo (MLX) and the htdemucs_ft weights. A model download whose files stop growing for 120 s is
  restarted (up to 3 times; it resumes - one stalled for good once), then reported as `STALLED`. Everything lives under `$VIE_HOME` (default
  `~/.cache/video-insert-explainer`, shared by all projects; `--home DIR` moves it). Afterwards
  `source $VIE_HOME/env.sh` gives `HF_HOME`, `TORCH_HOME`, `HF_HUB_OFFLINE=1`, `VIE_TTS_PY` / `VIE_ASR_PY` /
  `VIE_SEP_PY` and `VIE_TTS_MODEL`; put `VIE_TTS_PY` in `tts.python` and `VIE_TTS_MODEL` (the snapshot directory) in
  `tts.model`, and run score.py and demucs with that environment.
- Run long jobs (transcode, TTS batches, demucs, render) detached with `nohup ... ; echo $? > exit.txt`.

## Fast path (first run)

Start the slow parts the moment the request is understood and write while they run:

1. **t = 0, background** (`run_in_background`): `bash ${CLAUDE_SKILL_DIR}/scripts/setup.sh --source <url> --project <dir>`
   - venvs, models, download + work copy as detached parallel jobs (`--status` waits and reports; rerun resumes).
   Meanwhile: project folder (step 0), fetch the slides, write the script and edit list (step 4), QA gate,
   ask the rights question. With the default video the preset already holds steps 2-3.
2. **Work copy ready**: cut point and word search (steps 2-3, another video only; whisper over the source runs
   before any TTS).
3. **Gate passed and voice cloning chosen**: cut the references, then `build_narration.py --engine clone`
   plus two more seeds per sentence and the replacement candidates (`clone_say.py --jobs`, GPU). Beside it on the
   CPU: `plates.py` + `check_plates.py`, interjection cuts, `make_sfx.py`, and demucs with `-d cpu` for a line
   replacement.
4. **After generation, never during it**: `score.py`, then `pick_takes.py` (step 6) and the replacement checks
   (step 7). Nothing waits for the user's ears; the user listens to the finished mp4.
5. `preview.py`, then `build_all.py` (stage graph: zoom check before the insert render, auto narration gain).

Measured on one Apple-silicon machine (12 cores, 48 GB), empty caches, default video:

| Part | One by one | Parallel |
|---|---|---|
| `setup.sh` without a video (3 venvs, 4 models, ~9 GB) | 395 s (sum of job times; one model download stalled and was resumed, its first part read from file times) | 255 s (TTS venv is the longest job) |
| `setup.sh` with the video (+ download, transcode) | 627 s (the video job: 232 s, chunked) | 784 s measured before chunked downloads (586 s of it the download). With chunked downloads: not measured (the site then asked for a bot check); estimate 260-300 s |
| Download, 476 MB (one connection was throttled to ~1 MB/s) | 586 s | 60 s with `-N 8 --http-chunk-size 10M` |
| Transcode 4K AV1 -> 1080p30 | ~200 s | (inside setup) |
| Narration, 7 sentences | 39 s, 1 worker | 44 s with 2 (so a 2nd worker starts only with >= 6 left) |
| Candidates, 21 takes | 70 s, 1 worker | 56 s, 2 workers 25 s apart |
| demucs `-d cpu`, 43 s excerpt, beside the 21 takes | 52 s + 56 s | 57 s / TTS 62 s |
| `build_all.py` (8.8 min source, 31 s insert) | 213 s (old script, x264 slow) | 149 s (graph, x264 medium; assemble 102 s). `--preset slow`: 196 s, assemble 146 s |

## Pipeline

0. **Project folder.** Make a work folder and copy `scripts/examples/project.example.json` (as `project.json`;
   for the default video copy `default-video.json` instead), `sentences.json`, `subtitles.json` and
   `events.template.json` into it; replace every example value (with the preset, only the slide and narration side).
   `tts.python` and `tts.model` come from `$VIE_HOME/env.sh` (`setup.sh` prints both).
   Leave `rights.voice_clone_authorized` false; set it to true only after the user chose to clone the voice.
1. **Download + work copy** (`setup.sh --source <url> --project <dir>` runs both as one background job).
   `yt-dlp -N 8 --http-chunk-size 10M -f "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b" --merge-output-format mp4 --write-auto-subs --sub-langs ja -o "src/source.%(ext)s" <url>`
   (ranged chunks: one plain connection was throttled to ~1 MB/s, 586 s against 60 s for the same 476 MB).
   If the site answers "Sign in to confirm you're not a bot", rerun with `--cookies-from-browser <browser>`.
   Transcode once: `ffmpeg -c:v libdav1d -i src/source.mp4 -vf "scale=1920:1080:flags=lanczos,fps=30" -c:v libx264 -preset slow -crf 18 -pix_fmt yuv420p -c:a aac -b:a 192k -ar 48000 -ac 2 work/base_1080p.mp4`.
   Every later step reads the work copy (seeking 4K AV1 per frame is too slow). Measure caption times on the
   source's own frame grid (`source.measured_fps`, often 60) - the 30 fps work copy can hide a 1-frame caption.
2. **Cut point.** `find_cut.py <work copy> <t0> <t1> <dir> --band x,y,w,h` gives a 0.1 s contact sheet, a
   per-frame caption-band stack and 50 ms RMS. Cut inside a dialogue valley; the freeze frame is the last
   frame without the next caption (`cut.time` rounds up to the first frame after it). Cutting mid-shot needs
   the white flash on the way back (built in), or the jump reads as a glitch.
3. **Find every occurrence of the replaced word** (analogy only). Spoken: whisper with word timestamps over the
   whole audio (re-transcribe music-heavy stretches in short parts). On screen: `find_text.py <video> <dir> --words ...`
   (macOS Vision every 0.1 s via `ocr_frames.swift`; 0.5 s sampling misses short captions) lists runs with
   sampled first/last time and box; then measure each run's exact first/last frame with `find_cut.py --band`.
   Search the reading variants too. List them as S1.. (spoken) and V1.. (visual) with times, boxes, speaker.
   Where a caption shows the word with no audible speech, confirm by cross-correlating the spoken word's audio
   against that stretch before deciding there is nothing to re-voice.
4. **Script and edit list.** Narrator speaks in the character's own register; one page of narration per slide;
   the closing line hands back to the source scene. Keep three texts apart: the TTS reading
   (`sentences.json`), the subtitles (`subtitles.json`: at most 28 characters per line, the full-width slash
   marks the break, no spaces around Latin letters or digits) and the slides. Write down which name our added
   wording uses for the object. **Gate:** QA reviews script + edit list (cut point, timing collisions, every
   line over 28 characters has a break, facts match the slides) before any voice work.
5. **Reference + voice.** Cut 5-15 s of the narrator's cleanest lines (no music; use demucs vocals if needed;
   a shouted line needs its own shouted reference) with an exact transcript. Draft timing with `--engine say`,
   then `build_narration.py --engine clone`. `clone_say.py` retries a take that stops mid-sound (seed+1),
   trims the head and adds 0.25 s of tail. `build_narration.py` runs 2 workers started 25 s apart
   (`--workers`, `tts.workers`, `tts.stagger`); for candidate batches start `clone_say.py --jobs <same file>`
   twice, 20-30 s apart - workers take the next unclaimed job. Measured on one Apple-silicon machine: 7.9
   takes/min with 1 worker, 11.0 with 2, 10.5 with 4; each model load peaks at ~4.2 GB. Never run whisper
   (score.py, ASR) while TTS is generating - both slow down.
6. **Pick takes.** Generate three seeds per sentence (the build_narration take and two more), `score.py` them
   (whisper reading + pyopenjtalk accent per phrase + flow), then `$VIE_TTS_PY pick_takes.py <project>
   <scores.json> --texts <texts.json> --key-word <spellings> --shape <dictionary pattern>`: per sentence it drops takes whose reading
   misses the script (more than 1 kana wrong, asr floor 0.95) and, where the key word is in the sentence, takes
   without it or whose cut-out key word is not said as one accent phrase (the shape check below); it writes the best of the rest into
   `narration.take`; rebuild the narration from the picks. Put whisper's other spellings (OK, digits) in fix.json
   first. A sentence with no passing take stops it (exit 1): generate more seeds or a respelling for that
   sentence and score again, never lower the threshold. What fixed misreads and wrong accents:
   - katakana with long-vowel marks for the problem word or name (the reading spelled as it should sound;
     `examples/sentences.json` spells the feature-update word this way);
   - kana for words the model misreads, but keep kanji where kana makes it read a homophone instead
     (the feature-update word in hiragana was heard as the homophone meaning "yesterday");
   - for a key word that must be said alone, say it inside a short sentence and cut it out
     (`word_tools.py extract`); measure its shape with `word_tools.py shape --pattern`.
7. **Spoken replacements.** Word: `fit_word.py` (trim, at most 1.1x speed-up, a shout tolerated 1.25x; level
   matched to the source word) → `audio.replacements` type `word`. If it still does not fit, or the line is
   shouted, regenerate the whole line over the accompaniment: demucs on an excerpt, then `line_replace.py`
   → type `line`. Edges are 20-30 ms cross-fades, never hard mutes (a full-silence gap clicks).
   Accept a replacement without asking when both hold: whisper of the replaced stretch in context reads the
   intended word (any listed spelling, the homophone included, punctuation ignored), AND `word_tools.py shape --isolated
   --one-phrase --pattern <dictionary pattern>` on the fitted clip is ok - a homophone has the same kana, so only the
   pitch tells it apart: the compound is one accent phrase, the homophone dips and rises again (昨日|追加). Otherwise try the
   next candidate (more seeds, or the whole line) and list the stretch for QA.
8. **Caption plates.** `plates.py` from config `plates`: opaque plates (feather outward only, so nothing shows
   through), colors / weight / size measured from the frames, the whole line redrawn when the new word is
   longer, `stages` with per-frame interpolation for text that zooms with the picture. Plates are applied on
   the source timeline before the cut. `check_plates.py <group>` for before/first/middle/last/after strips.
9. **Events.** Copy `examples/events.template.json`; every time is an anchor expression on the narration
   (`=n2_01.s`, `=T2+0.4`), so re-voicing never needs hand-copied times. `resolve_events.py` runs the
   template's `checks`. Timing rules: zoom back to full view before a marker or page turn starts (both use
   full-view coordinates); badges hide while zoomed; badges and notes sit in an empty area of the full view,
   never over slide text, with a faint shadow on white; a note shows only while the sentence about its
   content is spoken; page turns and interjections fall in narration gaps (the template's checks test that an
   interjection neither starts before the previous voice ends nor runs into the next one);
   a blink frame is drawn outside an existing red frame or it merges with it; interjections reuse the
   listener's own short reactions cut from the source (picture + voice), never a new voice.
10. **Telops and subtitles.** `make_telops.py`: subtitles start at the measured voice onset (-35 dB; -45 dB
    trips on head noise), heading fades 0.2 s, interjection captions sit above the face inset.
    `preview.py` gives a browser sketch of timing and wording before the long render.
11. **Audio and loudness.** The source goes silent during the insert (the sudden quiet plus chime is part of
    the joke). `audio.narration_gain_db` defaults to `"auto"`: `build_audio.py` measures the source dialogue
    window (`qa.dialogue`) and `narration_full.wav` and sets the gain to their difference (printed in the mix log);
    a number overrides it. Sound effects ~6 LU under the narration (`make_sfx.py` makes them).
    Master with two-pass linear loudnorm; if it falls back to dynamic, fix the mix gains instead of accepting it.
12. **Render.** `build_all.py project.json out/final.mp4` runs the stages as a dependency graph: plates
    alongside everything before assemble; telops → `zoom_check.py` (fails in seconds when a subtitle covers slide content on a full page, or a zoom puts slide content
    under a subtitle, with a shifted rect to use) → insert render alongside soundtrack → two-pass loudnorm;
    then assemble (the full re-encode, ~2/3 of the render time; x264 crf 18 `medium`, `--preset slow` for a
    slightly smaller file at ~1.4x the encode time); then
    `check_output.py` and `verify_frames.py` together. `--narrate` adds the TTS stage in front (plates run
    while it generates). Logs in `<work>/logs/`, a wall-clock table at the end; `--sequential` for a low-memory
    machine. It never overwrites an existing output.
13. **QA.** `check_output.py` (frame count, A/V lag at speech moments, loudness of whole/insert/source dialogue,
    black/freeze stretches) and `verify_frames.py` sheets from config `checks` (before/first/middle/last/after
    of each plate and replacement, the cut and return, every effect). The first frame after the white flash
    must be the source picture, with no blurred background left over (the flash fades out on the source side).
    A detected black or frozen stretch is a defect only if the source has none at the same place.
    QA re-transcribes the insert and the
    replaced lines, compares subtitles with the script character by character, and lists the stretches that need
    ears (QA is an agent and cannot listen); the user hears them in the finished mp4.

## Review gates

| Gate | Who | What |
|---|---|---|
| Script + edit list | QA | collisions, missing breaks, facts vs slides, cut point evidence |
| Takes and replacements | scripts | `pick_takes.py` (no misread, key-word shape), step 7's whisper + shape acceptance |
| Final | QA, then user | QA: frame sheets, sync, loudness, and a list of the stretches that need ears; the user hears those in the finished mp4 |

Team shape that worked: planner (scene, script, edit list), editor (download, voice, render), QA (reviews and
final check). The lead routes. The run goes to a finished mp4 without stopping for the user's ears; how the
voice sounds is judged on that mp4.

## Scripts

| Script | Role |
|---|---|
| `setup.sh` | first-run environment: venvs, models, download + work copy, in parallel and resumable |
| `common.py`, `textlib.py` | config, single source of frame math (cut / insert / base frames, samples per frame), Pillow text |
| `find_cut.py` | contact sheet, caption-band stack, RMS table |
| `find_text.py`, `ocr_frames.swift` | on-screen word search (macOS Vision OCR) |
| `build_narration.py`, `clone_say.py` | clips → `timeline.json` (with voice onsets) → `narration_full.wav` |
| `score.py`, `word_tools.py`, `pick_takes.py` | accent scoring, key-word shape / extraction, take picking into the config |
| `fit_word.py`, `line_replace.py` | spoken word / whole-line replacements |
| `plates.py`, `filter_template.py`, `check_plates.py` | caption cover plates and their checks |
| `resolve_events.py`, `make_telops.py`, `zoom_check.py`, `build_insert.py`, `preview.py` | insert schedule, captions, subtitle vs slide content check (full pages and zooms), render, browser sketch |
| `build_audio.py`, `loudness.py`, `make_sfx.py` | soundtrack (auto narration gain), loudness, sound effects |
| `assemble.py`, `build_all.py`, `check_output.py`, `verify_frames.py` | final assembly, one-command build, QA |

## Done means

The mp4 plays end to end; `check_output.py` exits 0; every plate and replacement passed its frame strip;
the subtitles equal the script; QA's final report is clean; the picked takes and why are in the edit list; the
asset/rights table is written. Report the output path, length, loudness and what was left to taste; the user's
listening happens on that mp4.

## Credit

Both theme presets (回覧板編 and 戦闘機編) are built on videos by the YouTube channel @AiLabokoikoi
(https://www.youtube.com/channel/UCJaIMlyiJSBSgOJVieE_2Hw). The videos are not redistributed; their use is subject to
the creator's terms, and the credit does not imply the creator's permission or endorsement.
