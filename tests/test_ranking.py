"""Fast checks with no container or third-party dependencies."""
import unittest

from src.config import resolution
from src.ranking import DEFAULT, color, distance_km, rerank, shortlist


def site(cell, lon, ratio=0.5):
    return dict(h3_id=cell, lon=lon, lat=32.8, score=100*ratio,
                **{k: value*ratio for k, value in DEFAULT.items()})


class RankingTest(unittest.TestCase):
    def test_defaults_and_stable_tie(self):
        rows = rerank([site("b", -96.8), site("a", -96.7)], DEFAULT)
        self.assertEqual([r["h3_id"] for r in rows], ["a", "b"])
        self.assertEqual(rows[0]["score"], 50)

    def test_access_only(self):
        row = site("a", -96.8)
        row["access_pts"] = 3
        weights = {k: 0 for k in DEFAULT}
        weights["access_pts"] = 40
        new = rerank([row], weights)[0]
        self.assertAlmostEqual(new["score"], 20)
        self.assertEqual(row["score"], 50)

    def test_invalid_weights(self):
        for value in (-1, 0):
            with self.assertRaises(ValueError):
                rerank([], {k: value for k in DEFAULT})

    def test_spacing(self):
        rows = [site("a", -96.8), site("b", -96.801), site("c", -96.85)]
        self.assertAlmostEqual(distance_km(rows[0], rows[1]), 0.0935, places=3)
        self.assertEqual([s["h3_id"] for s in shortlist(rows, 2)], ["a", "c"])
        self.assertEqual(len(shortlist(rows*5, 0)), 10)

    def test_resolution(self):
        for res in ("7", "8"):
            self.assertEqual(resolution(res), int(res))
        with self.assertRaises(ValueError):
            resolution(9)

    def test_color_anchors(self):
        self.assertNotEqual(color(0), color(100))
        self.assertEqual(color(80), color(100))
        self.assertNotEqual(color(79.99), color(80))


if __name__ == "__main__":
    unittest.main()
