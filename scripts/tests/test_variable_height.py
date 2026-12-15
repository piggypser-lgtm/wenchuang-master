"""Synthetic, offline tests for native Bambu height profiles."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bambu_3mf as bm
from variable_height import PROFILE, apply_layers, inspect_layers, plan_layers


class LayerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.source = Path(tmp.name) / "in.3mf"
        self.output = Path(tmp.name) / "out.3mf"

    def fixture(self, extra=None, repeated=False):
        # Object 19 is first in resources/settings but SECOND in build.
        # Its local 3 mm X extent becomes 6 mm on Z after both transforms.
        mesh = ('<mesh><vertices><vertex x="0" y="0" z="0"/><vertex x="3" y="0" z="0"/>'
                '<vertex x="0" y="2" z="1"/></vertices><triangles>'
                '<triangle v1="0" v2="1" v3="2" paint_seam="4"/></triangles></mesh>')
        item = '<item objectid="19" transform="0 0 1 0 1 0 -1 0 0 100 100 0"/>'
        with ZipFile(self.source, "w") as z:
            z.writestr(bm.MODEL, f'''<model xmlns="{bm.CORE}" xmlns:p="{bm.PRODUCTION}">
            <metadata name="Application">BambuStudio-02.09.02.65</metadata>
            <resources><object id="19"><components><component objectid="7"
            p:path="/3D/Objects/object_1.model" transform="2 0 0 0 1 0 0 0 1 0 0 0"/>
            </components></object><object id="3">{mesh}</object></resources>
            <build><item objectid="3"/>{item}{item if repeated else ""}</build></model>''')
            z.writestr("3D/Objects/object_1.model", f'''<model xmlns="{bm.CORE}">
            <resources><object id="7">{mesh}</object></resources></model>''')
            z.writestr(bm.PROJECT, json.dumps(dict(version="02.09.02.65", layer_height="0.16",
                                                    initial_layer_print_height="0.2")))
            z.writestr(bm.SETTINGS, '''<config>
            <object id="19"><metadata key="layer_height" value="0.2"/><part id="7"/></object>
            <object id="3"/><plate><metadata key="plater_id" value="1"/>
            <model_instance><metadata key="object_id" value="19"/></model_instance>
            <model_instance><metadata key="object_id" value="3"/></model_instance>
            </plate></config>''')
            for name, data in (extra or {}).items():
                z.writestr(name, data)

    def test_project_index_transforms_and_other_profile(self):
        previous = b"object_id=1|0;0.2;0.2;0.2;0.2;0.16;1;0.16\n"
        self.fixture({PROFILE: previous})
        original = self.source.read_bytes()
        bands = [[4, 6.0001, 0.12]]
        report = inspect_layers(self.source, 19, bands, 0.2)
        self.assertFalse(self.output.exists())
        self.assertEqual(report["height_mm"], 6)
        self.assertEqual(report["profile_index"], 2)
        self.assertEqual(report["bands"], [[4, 6, 0.12]])
        self.assertEqual(report, apply_layers(self.source, self.output, 19, bands, 0.2))
        self.assertEqual(original, self.source.read_bytes())
        with ZipFile(self.source) as src, ZipFile(self.output) as out:
            self.assertEqual(out.namelist(), src.namelist())
            for name in set(src.namelist()) - {PROFILE}:
                self.assertEqual(src.read(name), out.read(name))
            line = b"object_id=2|0.000000;0.200000;4.000000;0.200000;4.000000;0.120000;6.000000;0.120000\n"
            self.assertEqual(out.read(PROFILE), previous + line)

    def test_create_new_curve_and_refuse_overwrites(self):
        self.fixture()
        args = (19, [[2, 4, 0.12]], 0.2)
        with self.assertRaises(ValueError):
            apply_layers(self.source, self.source, *args)
        with self.assertRaises(ValueError):
            apply_layers(self.source, self.output.with_suffix(".gcode.3mf"), *args)
        apply_layers(self.source, self.output, *args)
        self.assertTrue(bm.inspect_project(self.output)["supported_for_mutation"])
        with self.assertRaises(ValueError):
            apply_layers(self.source, self.output, *args)
        with self.assertRaisesRegex(ValueError, "已有可变层高"):
            inspect_layers(self.output, *args)

    def test_multiple_bands_first_layer_and_restore(self):
        data = plan_layers(8, [[4, 6, .12], [0, 2, .08], [2, 3, .24]], .16, .2)
        self.assertEqual(data["profile"], [
            [0, .2], [.2, .2], [.2, .08], [2, .08], [2, .24], [3, .24],
            [3, .16], [4, .16], [4, .12], [6, .12], [6, .16], [8, .16]])
        self.assertEqual(data["bands"][0], [0, 2, .08])

    def test_invalid_bands(self):
        for bands in ([], [[0, 1]], [[-1, 3, .12]], [[3, 3, .12]], [[2, 6.01, .12]],
                      [[2, 5, .12], [4, 6, .08]], [[0, .25, .12]], [[1, 4, .2]],
                      [[1, 4, "nan"]], [[1, 4, 0]], [[1, float("inf"), .08]]):
            with self.subTest(bands=bands), self.assertRaises(ValueError):
                plan_layers(6, bands, .2, .2)

    def test_conflicts_and_bad_sources_do_not_create_files(self):
        for extra in ({"Metadata/plate_1.gcode": b"G1"}, {"Metadata/layer_config_ranges.xml": "<ranges/>"},
                      {PROFILE: b"object_id=2|0;0.2;3;0.2;3;0.12;6;0.12\n"},
                      {PROFILE: b"object_id=3|0;0.2;3;0.2;3;0.12;6;0.12\n"},
                      {PROFILE: b"unexpected"}, {PROFILE: b"object_id=1|0;0.2;2;0.16;1;0.16\n"}):
            self.fixture(extra)
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                apply_layers(self.source, self.output, 19, [[2, 6, .12]], .2)
            self.assertFalse(self.output.exists())
        for oid, base, repeat in ((100, .2, False), (19, .16, False), (19, .2, True)):
            self.fixture(repeated=repeat)
            with self.subTest(oid=oid, base=base, repeat=repeat), self.assertRaises(ValueError):
                apply_layers(self.source, self.output, oid, [[2, 6, .12]], base)
            self.assertFalse(self.output.exists())


if __name__ == "__main__":
    unittest.main()
