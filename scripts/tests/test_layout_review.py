"""No external processes or user models required for these workflow boundaries."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scoring
import stl_import
import trials


class LayoutTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.plan = {"kind":"3mf", "plates":[4], "request":{"plates":"4","goal":"speed"},
                     "alternate":[{"scope":"global"}]}
        self.plan_path = self.root / "plan.json"
        self.plan_path.write_text(json.dumps(self.plan), encoding="utf8")
        self.layout = self.root / "layout.json"
        projects = []
        for name in ("base", "alternative"):
            project = self.root / (name + ".3mf")
            project.write_bytes(name.encode())
            projects.append(dict(name=name, file=project.name, sha256=trials.digest(project)))
        self.data = dict(status="pending_layout_confirmation", projects=projects, plate_ids=[4],
                         plan_sha256=trials.digest(self.plan_path), import_retry=False, changes={})
        self.out = self.root / "trial"

    def reject(self, expected):
        self.layout.write_text(json.dumps(self.data), encoding="utf8")
        with patch("trials.make_plan", return_value=self.plan), patch("trials.run_slice") as runner:
            with self.assertRaisesRegex(ValueError, expected):
                trials.trial(self.layout, trials.digest(self.layout), self.out, None, 60)
            runner.assert_not_called()
        self.assertFalse(self.out.exists())

    def test_no_direct_trial_from_plan(self):
        self.data = self.plan
        self.reject("layout.json")

    def test_changed_alternative_stops_before_base_slice(self):
        (self.root / "alternative.3mf").write_bytes(b"edited after acceptance")
        self.reject("工程已改变")

    def test_scope_cannot_expand(self):
        self.data["plate_ids"] = [1,2,3,4]
        self.reject("盘号")

    def test_cannot_drop_candidate(self):
        self.data["projects"].pop()
        self.reject("候选工程")

    def test_arrange_does_not_slice_and_rejects_unexpected_slice_output(self):
        def stub(cmd, cwd, **kwargs):
            self.assertNotIn("--slice", cmd)
            self.assertEqual(cmd[cmd.index("--arrange")+1], "1")
            (cwd/"out"/"seed.3mf").write_bytes(b"not an editable export")
            (cwd/"out"/"result.json").write_text('{"return_code":0,"sliced_plates":[{"id":1}]}')
            return type("Result", (), {"returncode":0})
        with patch("stl_import.subprocess.run",side_effect=stub), self.assertRaisesRegex(ValueError,"未切片"):
            stl_import.bootstrap("trusted.exe",[],{},"plate",self.root/"arrange",60)

    def test_inherited_maps_require_matching_nozzle_slot_and_archive(self):
        old = ET.fromstring('<plate><metadata key="plater_id" value="1"/>'
                            '<metadata key="filament_map_mode" value="Auto For Flush"/>'
                            '<metadata key="gcode_file" value=""/></plate>')
        new = ET.fromstring(ET.tostring(old))
        new[-1].set("value", "Metadata/plate_1.gcode")
        ET.SubElement(new,"metadata",key="filament_maps",value="1")
        ET.SubElement(new,"metadata",key="filament_volume_maps",value="0")
        config = dict(filament_settings_id=["PLA"], nozzle_diameter=["0.4"],
                      filament_map=["1"], filament_volume_map=["0"])
        row = dict(id=1,filaments=[{"id":1}])
        meta = {"filament_maps":"1"}
        self.assertTrue(scoring._arranged_plate(old,new,config,row,meta))
        for changes in (dict(filament_map=["2"]),dict(nozzle_diameter=["0.4","0.4"]),
                        dict(filament_volume_map=["1"]),dict(filament_settings_id=["PLA","PETG"])):
            self.assertFalse(scoring._arranged_plate(old,new,{**config,**changes},row,meta))
        self.assertFalse(scoring._arranged_plate(old,new,config,row,{}))
        new[-1].set("value","2")
        self.assertFalse(scoring._arranged_plate(old,new,config,row,meta))
