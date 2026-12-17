"""Round paving pattern: rings of stones around a centre point."""
from __future__ import annotations

import sys
import unittest

import numpy as np

from _common import ROOT

sys.path.insert(0, str(ROOT))
from handpaint.lineart import _rings, PATTERN_TYPES  # noqa: E402


class RingsTests(unittest.TestCase):
    def setUp(self):
        g = np.linspace(-2.2, 2.2, 400, dtype=np.float32)
        self.x, self.y = np.meshgrid(g, g)
        self.p = dict(PATTERN_TYPES["rings"])

    def test_centre_stone_is_one_cell(self):
        cid, d = _rings(self.x, self.y, self.p, 5)
        r = np.hypot(self.x, self.y)
        inside = r < self.p["r0"] * 0.9
        self.assertEqual(len(np.unique(cid[inside])), 1)
        self.assertTrue((d >= 0).all())

    def test_joints_on_ring_edges(self):
        p = {**self.p, "radii": [1.0, 1.6, 2.2]}
        cid, d = _rings(self.x, self.y, p, 5)
        r = np.hypot(self.x, self.y)
        near_edge = np.abs(r - 1.0) < 0.01
        self.assertLess(float(d[near_edge].max()), 0.02)
        mid = np.abs(r - 1.3) < 0.01
        self.assertGreater(float(np.median(d[mid])), 0.05)

    def test_ring_holds_many_stones_and_closes(self):
        cid, _ = _rings(self.x, self.y, self.p, 5)
        r = np.hypot(self.x, self.y)
        band = np.abs(r - (self.p["r0"] + 1.5 * self.p["row_h"])) < 0.02
        n = len(np.unique(cid[band]))
        self.assertGreater(n, 4)


if __name__ == "__main__":
    unittest.main()
