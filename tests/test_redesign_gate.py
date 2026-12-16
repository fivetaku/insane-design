import importlib.util
import json
import os
import tempfile
import unittest

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "skills", "insane-design", "scripts", "redesign_gate.py")
spec = importlib.util.spec_from_file_location("redesign_gate", SCRIPT)
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)

SIZES = {"before.jpg": (80, 60), "reference.jpg": (70, 50), "concept.png": (90, 60),
         "desktop.jpg": (120, 80), "mobile.jpg": (40, 90), "board1.jpg": (100, 50), "board2.jpg": (101, 50)}


class GateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.s = self.tmp.name
        for i, (name, size) in enumerate(SIZES.items()):
            Image.new("RGB", size, (i * 40, 10, 200 - i * 30)).save(os.path.join(self.s, name))
        self.ev = {"before": "before.jpg", "references": ["reference.jpg"], "concept": "concept.png",
                   "desktop": "desktop.jpg", "mobile": "mobile.jpg",
                   "checks": {"task": True, "layout": True, "content": True}, "decision": "review",
                   "loop": "loop.json"}
        self.loop = {"rounds": [
            {"round": 1, "audit": "a1.json", "board": "board1.jpg",
             "issues": [{"id": "x", "detail": "메뉴 동작 없음", "status": "fixed", "fix": "패널 구현"}]},
            {"round": 2, "audit": "a2.json", "task": "t2.json", "board": "board2.jpg", "issues": []}]}
        self.audits = {"a1.json": {"pass": False}, "a2.json": {"pass": True}, "t2.json": {"pass": True}}

    def tearDown(self):
        self.tmp.cleanup()

    def run_gate(self):
        with open(os.path.join(self.s, "loop.json"), "w") as f:
            json.dump(self.loop, f)
        for name, body in self.audits.items():
            with open(os.path.join(self.s, name), "w") as f:
                json.dump(body, f)
        p = os.path.join(self.s, "evidence.json")
        with open(p, "w") as f:
            json.dump(self.ev, f)
        return gate.check(p)[0]

    def test_pass(self):
        self.assertEqual(self.run_gate(), 0)

    def test_reject(self):
        self.ev["decision"] = "reject"
        self.assertEqual(self.run_gate(), 1)

    def test_other_decision_blocked(self):
        self.ev["decision"] = "approve"
        self.assertEqual(self.run_gate(), 2)

    def test_check_false_or_missing(self):
        self.ev["checks"]["layout"] = False
        self.assertEqual(self.run_gate(), 2)
        del self.ev["checks"]["layout"]
        self.assertEqual(self.run_gate(), 2)

    def test_no_references(self):
        self.ev["references"] = []
        self.assertEqual(self.run_gate(), 2)

    def test_missing_file(self):
        os.remove(os.path.join(self.s, "concept.png"))
        self.assertEqual(self.run_gate(), 2)

    def test_not_an_image(self):
        with open(os.path.join(self.s, "before.jpg"), "w") as f:
            f.write("not image")
        self.assertEqual(self.run_gate(), 2)

    def test_duplicate_file(self):
        self.ev["references"] = ["before.jpg"]
        self.assertEqual(self.run_gate(), 2)

    def test_orientation(self):
        self.ev["desktop"], self.ev["mobile"] = "mobile.jpg", "desktop.jpg"
        self.assertEqual(self.run_gate(), 2)

    def test_path_escape(self):
        for bad in ("../x.jpg", os.path.join(self.s, "before.jpg")):
            self.ev["before"] = bad
            self.assertEqual(self.run_gate(), 2)

    def test_symlink_escape(self):
        with tempfile.TemporaryDirectory() as out:
            Image.new("RGB", (33, 22), (1, 2, 3)).save(os.path.join(out, "o.png"))
            os.symlink(os.path.join(out, "o.png"), os.path.join(self.s, "link.png"))
            self.ev["before"] = "link.png"
            self.assertEqual(self.run_gate(), 2)

    def test_new_mode_without_before_or_concept(self):
        self.ev["mode"] = "new"
        del self.ev["before"]; del self.ev["concept"]
        self.assertEqual(self.run_gate(), 0)
        self.ev["mode"] = "redesign"
        self.assertEqual(self.run_gate(), 2)

    def test_loop_missing(self):
        del self.ev["loop"]
        self.assertEqual(self.run_gate(), 2)

    def test_loop_open_issue(self):
        self.loop["rounds"][1]["issues"] = [{"id": "y", "detail": "카드 잘림", "status": "open"}]
        self.assertEqual(self.run_gate(), 2)

    def test_loop_unfixable_needs_reason(self):
        self.loop["rounds"][1]["issues"] = [{"id": "y", "detail": "실사 매장 사진 없음", "status": "unfixable"}]
        self.assertEqual(self.run_gate(), 2)
        self.loop["rounds"][1]["issues"][0]["reason"] = "owner-input"
        self.assertEqual(self.run_gate(), 0)

    def test_loop_fixed_needs_recheck_round(self):
        self.loop["rounds"].pop()
        self.audits["a1.json"] = {"pass": True}
        self.assertEqual(self.run_gate(), 2)

    def test_loop_last_audit_must_pass(self):
        self.audits["a2.json"] = {"pass": False}
        self.assertEqual(self.run_gate(), 2)

    def test_loop_last_task_must_pass(self):
        self.audits["t2.json"] = {"pass": False}
        self.assertEqual(self.run_gate(), 2)
        del self.loop["rounds"][1]["task"]
        self.assertEqual(self.run_gate(), 2)

    def test_loop_every_round_needs_audit(self):
        self.loop["rounds"][0]["audit"] = None
        self.assertEqual(self.run_gate(), 2)

    def test_loop_too_many_rounds(self):
        self.loop["rounds"] = [{"round": i, "audit": "a2.json", "board": f"b{i}.jpg", "issues": []} for i in range(6)]
        for i in range(6):
            Image.new("RGB", (50 + i, 30), (i, i, i)).save(os.path.join(self.s, f"b{i}.jpg"))
        self.assertEqual(self.run_gate(), 2)

    def test_cli_exit_code(self):
        import subprocess, sys
        self.run_gate()
        p = os.path.join(self.s, "evidence.json")
        r = subprocess.run([sys.executable, SCRIPT, p], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        self.assertIn("승인이 아님", r.stdout)


if __name__ == "__main__":
    unittest.main()
