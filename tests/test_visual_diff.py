"""visual_diff.py 픽스처 테스트 — PIL 합성 PNG만 쓴다(브라우저 없음).

Run: python3 -m pytest tests/test_visual_diff.py -q
"""
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "skills" / "insane-design" / "scripts" / "visual_diff.py"
sys.path.insert(0, str(HERE))
from visual_fixtures import make_page  # noqa: E402

spec = importlib.util.spec_from_file_location("visual_diff", SCRIPT)
vd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vd)

KEYS = {"width", "pixel_diff_ratio", "tile_match", "ssim", "masked_ratio", "score", "hot_regions"}


class VisualDiffTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        d = Path(cls.tmp.name)
        cls.p = {}
        for name, kw in {
            "base": {}, "minor": {"variant": "minor"}, "broken": {"variant": "broken"},
            "slide1": {"slide": 1}, "slide2": {"slide": 2},
        }.items():
            path = d / f"{name}.png"
            make_page(1440, **kw).save(path)
            cls.p[name] = str(path)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def cmp(self, b, a2=None):
        return vd.compare(self.p["base"], self.p[b], self.p[a2] if a2 else None)

    def test_identical(self):
        r = self.cmp("base")
        self.assertEqual(set(r), KEYS)
        self.assertEqual(r["score"], 100.0)
        self.assertEqual(r["pixel_diff_ratio"], 0.0)
        self.assertEqual(r["hot_regions"], [])

    def test_minor_below_identical(self):
        r = self.cmp("minor")
        self.assertLess(r["score"], 100.0)
        self.assertGreater(r["score"], 90.0)
        self.assertTrue(r["hot_regions"])

    def test_broken_lowest(self):
        minor, broken = self.cmp("minor"), self.cmp("broken")
        self.assertLess(broken["score"], minor["score"])
        self.assertLess(broken["tile_match"], minor["tile_match"])
        # 가장 큰 차이 영역은 밀려난 히어로/카드 쪽(본문 영역, y>=64)
        self.assertGreaterEqual(broken["hot_regions"][0][1], 64)

    def test_carousel_mask(self):
        unmasked = self.cmp("slide2")
        masked = self.cmp("slide2", a2="slide1")
        minor = self.cmp("minor")
        self.assertEqual(unmasked["masked_ratio"], 0.0)
        self.assertGreater(masked["masked_ratio"], 0.0)
        self.assertGreater(masked["score"], unmasked["score"])
        self.assertGreaterEqual(masked["score"], minor["score"])
        self.assertEqual(masked["hot_regions"], [])

    def test_cli_multi_width_and_dirs(self):
        out = subprocess.run(
            [sys.executable, str(SCRIPT), "--a", self.p["base"], "--b", self.p["minor"],
             "--width", "1440", "--width", "768", "--width", "390", "--json"],
            capture_output=True, text=True, check=True).stdout
        res = json.loads(out)
        self.assertEqual([r["width"] for r in res], [1440, 768, 390])
        with tempfile.TemporaryDirectory() as t:
            a_dir, b_dir = Path(t, "a"), Path(t, "b")
            a_dir.mkdir()
            b_dir.mkdir()
            for w in (1440, 768, 390):
                make_page(w).save(a_dir / f"hero-{w}.png")
                make_page(w, variant="broken").save(b_dir / f"hero-{w}.png")
            res = json.loads(subprocess.run(
                [sys.executable, str(SCRIPT), "--a-dir", str(a_dir), "--b-dir", str(b_dir), "--json"],
                capture_output=True, text=True, check=True).stdout)
            self.assertEqual([r["width"] for r in res], [1440, 768, 390])
            self.assertTrue(all(r["score"] < 100 for r in res))

    def test_size_mismatch_counts_as_difference(self):
        with tempfile.TemporaryDirectory() as t:
            short = Path(t, "short.png")
            make_page(1440).crop((0, 0, 1440, 800)).save(short)
            r = vd.compare(self.p["base"], str(short))
            self.assertLess(r["score"], 100.0)


if __name__ == "__main__":
    unittest.main()
