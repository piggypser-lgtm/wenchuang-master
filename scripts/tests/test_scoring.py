import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scoring import rank, summarize


class Scoring(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.run_dir = Path(tmp.name)
        self.out = self.run_dir / "output"
        self.out.mkdir()
        self.source = {"id": 4, "total_predication": 525.4, "filaments": [{"total_used_g": 0.12}]}
        self.nag = "not_support_traditional_timelapse"

    def fixture(self, warning="", issues=None, outside="false"):
        report = {"return_code": 0, "sliced_plates": [self.source]}
        path = self.out / "sliced.3mf"
        code = b"G1 X1 E1\n"
        with ZipFile(path, "w") as z:
            z.writestr("Metadata/plate_4.gcode", code)
            z.writestr("Metadata/slice_info.config", f"""<config><plate>
                <metadata key="index" value="4"/><metadata key="prediction" value="525"/>
                <metadata key="weight" value="0.12"/><metadata key="outside" value="{outside}"/>
                {warning}</plate></config>""")
        checks = {"issues": issues or [], "result": report,
                  "output_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                  "gcode": [{"plate": 4, "bytes": len(code), "md5_valid": True,
                             "sha256": hashlib.sha256(code).hexdigest()}]}
        (self.out / "result.json").write_text(json.dumps(report), encoding="utf8")
        (self.run_dir / "verification.json").write_text(json.dumps(checks), encoding="utf8")
        return summarize(self.run_dir, [4])

    def test_usable_estimate_despite_send_metadata_gap(self):
        notices = [{"kind": "invalid_first_layer_time", "plate": 4},
                   {"kind": "missing_printer_model_id", "plate": 4}]
        data = self.fixture(f'<warning msg="{self.nag}"/>' * 2, notices)
        self.assertTrue(data["eligible"])
        self.assertEqual(len(data["notes"]), 3)
        self.assertEqual((data["time_s"], data["grams"]), (525, 0.12))
        self.assertFalse(summarize(self.run_dir, [3])["eligible"])
        self.assertFalse(summarize(self.run_dir, [4, 4])["eligible"])

    def test_unresolved_risks_keep_estimates_but_block_ranking(self):
        for data in (self.fixture('<warning msg="floating_regions"/>'),
                     self.fixture(outside="true"), self.fixture(issues=[{"kind": "gcode_md5"}])):
            self.assertFalse(data["eligible"])
            self.assertEqual(data["time_s"], 525)
        self.source["warning_message"] = "check_this"
        data = self.fixture(issues=[{"kind": "slicer_warning", "message": "check_this", "plate": 4}])
        self.assertEqual(data["problems"], ["盘 4 check_this"])

    def test_missing_or_invalid_estimates(self):
        for grams in (0, -1, None, False, float("nan"), float("inf"), 200):
            self.source["filaments"][0]["total_used_g"] = grams
            self.assertFalse(self.fixture()["eligible"])
        self.source["filaments"] = []
        self.assertFalse(self.fixture()["eligible"])

    def test_stale_evidence(self):
        self.assertFalse(summarize(self.run_dir, [4])["eligible"])
        for name in ("result.json", "sliced.3mf", "plate_4.gcode"):
            self.fixture()
            (self.out / name).write_bytes(b"{}")
            self.assertFalse(summarize(self.run_dir, [4])["eligible"])

    def test_derived_files_require_evidence_and_cannot_mask_global_changes(self):
        path = "Metadata/filament_sequence.json"
        seed = self.run_dir / "accepted-input.3mf"
        with ZipFile(seed, "w") as z:
            z.writestr(path, '{"plate_4":{"sequence":[]}}')
        self.source["filaments"][0]["id"] = 3
        self.fixture(issues=[{"kind": "output_difference", "detail": {
            "category": "member_bytes", "path": f"/members/{path}/sha256"}}])
        report = self.run_dir / "verification.json"
        archive = self.out / "sliced.3mf"
        with ZipFile(archive, "a") as z:
            z.writestr(path, '{"plate_4":{"sequence":[3]}}')
        v = json.loads(report.read_text(encoding="utf8"))
        v["output_sha256"] = hashlib.sha256(archive.read_bytes()).hexdigest()
        v["configuration_comparison"] = {
            "before": {"sha256": hashlib.sha256(seed.read_bytes()).hexdigest()},
            "after": {"sha256": v["output_sha256"]}}
        report.write_text(json.dumps(v), encoding="utf8")
        self.assertTrue(summarize(self.run_dir, [4])["eligible"])
        v["issues"].append({"kind": "output_difference", "detail": {
            "category": "global", "path": "/global_settings/filament_type/1"}})
        report.write_text(json.dumps(v), encoding="utf8")
        self.assertFalse(summarize(self.run_dir, [4])["eligible"])
        v["issues"] = []
        report.write_text(json.dumps(v), encoding="utf8")
        seed.write_bytes(b"changed")
        self.assertFalse(summarize(self.run_dir, [4])["eligible"])

    def test_only_comparable_results_can_win(self):
        a = dict(self.fixture(), name="original")
        b = dict(a, name="fast", time_s=400, grams=0.5)
        failed = dict(a, name="invalid", eligible=False, time_s=1)
        self.assertEqual(rank([failed, a, b], "speed"), "fast")
        self.assertEqual(rank([failed, a, b], "light"), "original")
        self.assertIsNone(rank([a, b], "quality"))
        self.assertIsNone(rank([a, dict(b, plates=[{"id": 1}])], "speed"))
        self.assertIsNone(rank([failed], "light"))
        self.assertIsNone(rank([dict(a, grams=0)], "speed"))


if __name__ == "__main__":
    unittest.main()
