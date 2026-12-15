"""Local workflow checks on synthetic models and profiles, without Bambu Studio."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bambu_3mf as mf
import plans
from profiles import Profiles
import trials
import slice_master


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.exe = self.root / "bambu-studio.exe"  # Only its parent path is needed.
        self.profiles = self.root / "resources" / "profiles" / "BBL"
        self.profile("machine", "A", default_print_profile="std", printable_height="200",
                     printable_area=["0x0", "200x0", "200x150", "0x150"],
                     min_layer_height=["0.08"], max_layer_height=["0.28"])
        self.profile("filament", "PLA", compatible_printers=["A"], eng_plate_temp=["55"])
        self.profile("process", "base", layer_height="0.24", sparse_infill_density="15%")
        self.profile("process", "extra", wall_loops="3", layer_height="0.16")
        self.profile("process", "std", inherits="base", include=["extra"], layer_height="0.20",
                     enable_support="0", support_type="normal(auto)", compatible_printers=["A"])
        self.model = self.root / "example.stl"
        self.model.write_bytes(b"solid model\nfacet normal 0 0 -1\nouter loop\n"
                               b"vertex 0 0 0\nvertex 0 10 0\nvertex 10 0 0\n"
                               b"endloop\nendfacet\nendsolid model\n")
        self.request = dict(inputs=[str(self.model)], goal="speed", machine="A", process=None,
                            filament="PLA", bed="Engineering Plate", orient="original",
                            support="off", plates="all")
        for target, kwargs in (
                ("plans.executable_version", {"return_value": mf.SUPPORTED_VERSION}),
                ("subprocess.Popen", {"side_effect": AssertionError("unexpected program launch")})):
            mock = patch(target, **kwargs)
            mock.start()
            self.addCleanup(mock.stop)

    def profile(self, kind, name, **settings):
        path = self.profiles / kind / (name + ".json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(dict(name=name, instantiation="true", **settings)), encoding="utf-8")

    def test_offline_review_respects_goal_and_geometry_without_changing_plan(self):
        plan = plans.make_plan(self.request, self.exe)
        frozen = json.dumps(plan, sort_keys=True)
        checks = slice_master.concise(dict(plan, plan="p.json"))["review_checks"]
        self.assertEqual(set(checks), {"STL 摆放", "材料与板材", "参数与试切"})
        self.assertEqual(json.dumps(plan, sort_keys=True), frozen)
        stronger = plans.make_plan(dict(self.request, goal="strength"), self.exe)
        self.assertIn("强度", slice_master.review_checks(stronger))
        self.assertIn("支撑和配合", slice_master.review_checks(stronger))
        plan["inputs"][0]["current"] = dict(plan["inputs"][0]["chosen"], bridge_pct=0.095)
        part = slice_master.concise(dict(plan, plan="p.json"))["parts"][0]
        self.assertEqual(part["original_bridge_pct"], 0.095)
        self.assertEqual(part["bridge_pct"], plan["inputs"][0]["chosen"]["bridge_pct"])
        plan["inputs"][0]["chosen"]["needs_support"] = True
        self.assertIn("支撑和配合", slice_master.review_checks(plan))
        with patch.object(slice_master, "GUIDE", self.root / "missing.md"):
            self.assertIn("待核对", slice_master.review_checks(plan))

    def test_review_checks_local_support_without_changing_project_defaults(self):
        plan = dict(kind="3mf", request={"goal": "standard"}, inputs=[{}], alternate=[],
                    base={"enable_support": "0"}, selected_settings=[{"groups": [
                    {"object_settings": {"enable_support": "1"}}]}])
        self.assertEqual(set(slice_master.review_checks(plan)), {"已有工程", "支撑和配合"})
        self.assertEqual(plan["base"]["enable_support"], "0")

    def test_default_process_inheritance_and_plan_roundtrip(self):
        plan = plans.make_plan(self.request, self.exe)
        self.assertEqual(plan["process"], "std")
        self.assertEqual(plan["base"]["wall_loops"], "3")
        self.assertEqual(plan["base"]["sparse_infill_density"], "15%")
        self.assertEqual(plan["alternate"], [
            {"scope": "global", "key": "layer_height", "from": "0.20", "to": "0.24"}])
        self.assertEqual(plan["bed_mm"], [200, 150, 200])
        path = self.root / "plan.json"
        path.write_text(json.dumps(plan), encoding="utf-8")
        self.assertEqual(trials.read_approved(path, plans.digest(path)), plan)

    def test_reject_profile_cycle_through_include(self):
        self.profile("process", "extra", include=["std"])
        with self.assertRaises(ValueError):
            Profiles(self.exe).resolve("process", "std")

    def test_reject_incompatible_process_filament_and_bed(self):
        for kind, name, settings in (("process", "std", dict(compatible_printers=["B"])),
                                     ("filament", "PLA", dict(compatible_printers=["B"], eng_plate_temp="60")),
                                     ("filament", "PLA", dict(eng_plate_temp=["0"]))):
            with self.subTest(kind=kind, settings=settings):
                self.profile(kind, name, **settings)
                with self.assertRaises(ValueError):
                    Profiles(self.exe).bundle("A", None, "PLA", "Engineering Plate")
                self.profile(kind, name, compatible_printers=["A"])

    def test_reject_pure_path_even_with_project_suffix(self):
        path = self.root / "misleading.3mf"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr(mf.MODEL, f'<model xmlns="{mf.CORE}"><resources/><build/></model>')
            z.writestr(mf.SETTINGS, '<config><plate><metadata key="plater_id" value="1"/>'
                       '<metadata key="gcode_file" value="Metadata/plate_1.gcode"/></plate></config>')
            z.writestr(mf.PROJECT, "{}")
            z.writestr("Metadata/plate_1.gcode", "synthetic path")
        self.assertEqual(mf.inspect_project(path)["file_role"], "sliced_toolpath")
        req = dict(self.request, inputs=[str(path)], machine=None, filament=None, bed=None,
                   support=None, orient=None, goal="standard")
        with self.assertRaisesRegex(ValueError, "sliced_toolpath"):
            plans.make_plan(req, self.exe)

    def test_reject_changed_plan_model_or_profile_before_trial(self):
        path = self.root / "plan.json"
        run = self.root / "run"
        for target in ("plan", "model", "profile"):
            with self.subTest(target=target):
                plan = plans.make_plan(self.request, self.exe)
                path.write_text(json.dumps(plan), encoding="utf-8")
                accepted = plans.digest(path)
                if target == "plan":
                    path.write_text(json.dumps(dict(plan, alternate=[])), encoding="utf-8")
                elif target == "model":
                    self.model.write_bytes(self.model.read_bytes() + b"\n")
                else:
                    self.profile("filament", "PLA", compatible_printers=["A"], eng_plate_temp=["65"])
                with self.assertRaises(ValueError):
                    trials.stage(path, accepted, run, self.exe, 60)
                self.assertFalse(run.exists())

    def test_multi_input_keeps_same_name_files_separate(self):
        other = self.root / "other" / self.model.name
        other.parent.mkdir()
        other.write_bytes(self.model.read_bytes().replace(b"10 0 0", b"20 0 0"))
        plan = plans.make_plan(dict(self.request, inputs=[str(self.model), str(other)]), self.exe)
        copies = [p for p, _ in trials._sources(plan, self.root)]
        self.assertNotEqual(copies[0], copies[1])
        self.assertEqual([plans.digest(p) for p in copies], [plans.digest(self.model), plans.digest(other)])

    def test_parameter_limits_and_no_op(self):
        cfg = dict(layer_height="0.2", min_layer_height=["0.08", "0.15"],
                   max_layer_height=["0.22", "0.28"], wall_loops="5", sparse_infill_density="8%")
        self.assertEqual(plans.changes(cfg, "speed")[0]["to"], "0.22")
        self.assertEqual(plans.changes(cfg, "quality")[0]["to"], "0.15")
        for goal in ("strength", "light", "standard"):
            self.assertEqual(plans.changes(cfg, goal), [])
        self.assertEqual(plans.changes(dict(cfg, layer_height="0.22"), "speed"), [])
        self.assertEqual(plans.changes(dict(cfg, layer_height="0.15"), "quality"), [])
        self.assertEqual(cfg["layer_height"], "0.2")

    def test_reject_changed_or_ineligible_delivery(self):
        run = self.root / "base"
        (run / "output").mkdir(parents=True)
        files = ("verification.json", "output/result.json", "output/sliced.3mf")
        for item in files:
            (run / item).write_bytes(b"sample")
        row = dict(name="base", eligible=True, checks={f: plans.digest(run/f) for f in files})
        report, dest = self.root / "comparison.json", self.root / "delivery"
        (run / "output/sliced.3mf").write_bytes(b"different")
        for eligible in (True, False):
            report.write_text(json.dumps({"rows": [dict(row, eligible=eligible)]}), encoding="utf-8")
            with self.assertRaises(ValueError):
                trials.deliver(report, plans.digest(report), "base", dest)
            self.assertFalse(dest.exists())
