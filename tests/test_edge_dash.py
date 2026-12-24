"""Uneven, broken highlight strokes on the mesh's edges."""
import unittest

import numpy as np

from _common import ROOT, copy_example, first_set
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(ROOT))


class EdgeDash(unittest.TestCase):
    def test_gaps_and_width_change(self):
        from handpaint.generators import Ctx, GENERATORS, gen_edge_dash
        from handpaint.project import Project
        tmp = Path(tempfile.mkdtemp(prefix="hp_dash_"))
        try:
            P = copy_example("sample_block", tmp)
            c = Ctx(Project.open(str(P)), first_set(P))
            base = dict(GENERATORS["edge_dash"][1], material="M_Sample", width=0.03)
            run = lambda **k: gen_edge_dash(c, {**base, **k})  # noqa: E731
            full, a = run(gaps=0.0, vary=0.0, dry=0.0)
            broken, b = run(gaps=0.5)
            self.assertEqual(a["drawn_share"], 1.0)
            self.assertAlmostEqual(b["drawn_share"], 0.5, delta=0.1)
            self.assertLess((broken > 0.6).sum(), 0.8 * (full > 0.6).sum())
            self.assertTrue(np.array_equal(run(gaps=0.5)[0], broken))       # same seed, same strokes
            self.assertFalse(np.array_equal(run(gaps=0.5, seed=5)[0], broken))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
