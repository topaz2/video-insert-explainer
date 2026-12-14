import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
from zoom_check import zoomed_spans  # noqa: E402

A, B = [0, 0, 960, 540], [960, 540, 960, 540]


class ZoomedSpans(unittest.TestCase):
    def test_a_chain_of_targets_is_one_span(self):
        self.assertEqual(zoomed_spans([[1.0, A], [3.0, B], [5.0, None]], 0.6), [(1.0, 5.6)])

    def test_a_zoom_left_open_holds_to_the_end(self):
        self.assertEqual(zoomed_spans([[1.0, A], [2.0, None], [4.0, B]], 0.6), [(1.0, 2.6), (4.0, float("inf"))])


if __name__ == "__main__":
    unittest.main()
