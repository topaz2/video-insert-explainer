"""Frame math of several inserts: $VIE_TTS_PY -m unittest discover -s skills/video-insert-explainer/tests"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
from common import Project, deep_merge  # noqa: E402

FPS = 30


def project(inserts, lens, base_frames=600):
    d = tempfile.mkdtemp()
    for ins, sec in zip(inserts, lens):
        os.makedirs(os.path.join(d, "work", ins["id"]), exist_ok=True)
        with open(os.path.join(d, "work", ins["id"], "events.json"), "w") as f:
            json.dump({"insert_len": sec}, f)
        ins.setdefault("events", f'work/{ins["id"]}/events.json')
        ins.setdefault("narration", {"timeline": f'work/{ins["id"]}/timeline.json',
                                     "clips_dir": f'work/{ins["id"]}/clips'})
    path = os.path.join(d, "project.json")
    with open(path, "w") as f:
        json.dump({"fps": FPS, "work_dir": "work", "source": {}, "inserts": inserts}, f)
    pj = Project(path)
    pj._base_frames = base_frames
    return pj


class MultiInsert(unittest.TestCase):
    def test_frames_and_mapping(self):
        pj = project([{"id": "a", "cut": 3.0, "resume": 4.0}, {"id": "b", "cut": 8.0, "resume": 8.0},
                      {"id": "c", "cut": 13.0, "resume": 15.5}], [8.2, 8.2, 8.2])
        self.assertEqual(pj.out_frames, 600 + 3 * 246 - 30 - 0 - 75)
        self.assertEqual([pj.insert_start(n) for n in (1, 2, 3)], [90, 90 + 246 + 120, 456 + 246 + 150])
        self.assertEqual(pj.out_frame("o", 2.0), 60)
        self.assertEqual(pj.out_frame("o", 4.0), 90 + 246)
        self.assertEqual(pj.out_frame("o", 15.5), 852 + 246)
        self.assertEqual(pj.out_frame("T2", 1.0), 456 + 30)
        with self.assertRaises(SystemExit):
            pj.out_frame("o", 14.0)

    def test_resume_equal_to_cut_is_the_single_insert_mapping(self):
        pj = project([{"id": "a", "cut": 5.0}], [8.2])
        self.assertEqual(pj.out_frames, 600 + 246)
        self.assertEqual(pj.out_frame("o", 5.0), 150 + 246)
        self.assertEqual(pj.out_frame("o", 4.9), 147)

    def test_a_cut_must_follow_the_previous_resume(self):
        for cut in (4.0, 3.5):
            with self.assertRaisesRegex(SystemExit, "must come after"):
                project([{"id": "a", "cut": 3.0, "resume": 4.0}, {"id": "b", "cut": cut}], [1, 1]).inserts

    def test_a_cut_in_the_resume_frame_is_refused(self):
        with self.assertRaisesRegex(SystemExit, "must come after"):
            project([{"id": "a", "cut": 3.0, "resume": 4.02}, {"id": "b", "cut": 4.03}], [1, 1]).inserts

    def test_inserts_may_not_share_an_output_file(self):
        cases = [([{"id": "a", "cut": 3.0}, {"id": "b", "cut": 8.0, "events": "work/a/events.json"}], "share events"),
                 ([{"id": "a", "cut": 3.0}, {"id": "a", "cut": 8.0, "work_dir": "work/x"}], "share id"),
                 ([{"id": "a", "cut": 3.0, "narration": {"timeline": "work/a/t.json"}},
                   {"id": "b", "cut": 8.0, "narration": {"timeline": "work/b/t.json"}}], "share narration.clips_dir")]
        for inserts, msg in cases:
            with self.assertRaisesRegex(SystemExit, msg):
                project(inserts, [1, 1]).inserts

    def test_deep_merge(self):
        self.assertEqual(deep_merge({"n": {"a": 1, "b": 2}, "x": 1}, {"n": {"b": 3}}), {"n": {"a": 1, "b": 3}, "x": 1})


if __name__ == "__main__":
    unittest.main()
