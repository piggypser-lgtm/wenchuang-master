"""Retain per-object choices when deriving a short summary for one plate."""
from pathlib import Path
import sys
import unittest
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from plans import plate_settings
from scoring import _canonical_settings


class PlateViewTests(unittest.TestCase):
    def test_single_plate_uses_object_settings_and_original_slot(self):
        cfg = {"layer_height":"0.16", "sparse_infill_density":"15%", "enable_support":"0",
               "curr_bed_type":"Engineering Plate", "eng_plate_temp":["65","55"],
               "filament_type":["PETG","PLA"],"filament_settings_id":["PETG A","PLA B"]}
        md = {"layer_height":"0.08","sparse_infill_density":"100%","extruder":"2"}
        info = {"global_settings":cfg, "plates":[{"id":"1","object_ids":[1]},{"id":"4","object_ids":[2,3]}],
                "objects":[{"name":str(i),"metadata":md,"parts":[],"id":i} for i in (1,2,3)]}
        view, = plate_settings(info,[4])
        group, = view["groups"]
        self.assertEqual((view["plate"],group["objects"],group["slot"],group["type"],group["bed_c"]),
                         (4,["2","3"],2,"PLA","55"))
        self.assertEqual(group["object_settings"]["layer_height"],"0.08")
        self.assertEqual(group["object_settings"]["sparse_infill_density"],"100%")
        self.assertNotIn("support_type",group["object_settings"])
        info["objects"][2]["parts"] = [{"metadata":{"extruder":"1"}}]
        groups = plate_settings(info,[4])[0]["groups"]
        self.assertEqual(len(groups),2)
        self.assertTrue(groups[1]["check_parts"])

    def test_reordering_does_not_hide_changes(self):
        def render(a,b):
            return _canonical_settings(ET.fromstring(
                f'<config><object id="{a}"/><object id="{b}"/><plate id="1"/><plate id="2"/>'
                f'<assemble><assemble_item object_id="{a}" transform="{a}"/>'
                f'<assemble_item object_id="{b}" transform="{b}"/></assemble></config>'))
        a = render(1,2)
        self.assertEqual(a,render(2,1))
        for wrong in (a.replace('transform="1"','transform="3"'),a.replace('plate id="1"','plate id="3"')):
            self.assertNotEqual(a,_canonical_settings(ET.fromstring(wrong)))

if __name__ == "__main__":
    unittest.main()
