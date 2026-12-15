import json
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZipFile

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import placement
from placement import analyze, rotate_stl


def box(width, depth, height):
    points = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0],
                       [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]]) * [width, depth, height]
    faces = [[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4],
             [1, 2, 6], [1, 6, 5], [2, 3, 7], [2, 7, 6], [3, 0, 4], [3, 4, 7]]
    return points[faces]


def ascii_stl(file, mesh):
    with file.open("w", encoding="ascii") as f:
        f.write("solid sample\n")
        for face in mesh:
            f.write("facet normal 0 0 0\nouter loop\n")
            for x, y, z in face:
                f.write(f"vertex {x} {y} {z}\n")
            f.write("endloop\nendfacet\n")
        f.write("endsolid sample\n")


def model(path, second_instance, *, shift=0, delta=0, triangle='v1="0" v2="1" v3="2"'):
    items = "".join(f'<item objectid="1" transform="1 0 0 0 1 0 0 0 1 {x} 0 0"/>'
                    for x in (-shift, 350 - shift))
    settings = "".join(
        f'<plate><metadata key="plater_id" value="{pid}"/><model_instance>'
        f'<metadata key="object_id" value="1"/><metadata key="instance_id" value="{iid}"/>'
        '</model_instance></plate>' for pid, iid in ((1, 0), (2, second_instance)))
    core = placement.bm.CORE
    with ZipFile(path, "w") as z:
        z.writestr("3D/3dmodel.model", f'''<model xmlns="{core}"><resources>
          <object id="1"><mesh><vertices><vertex x="{shift + delta}" y="0" z="0"/>
          <vertex x="{shift + 40}" y="0" z="0"/><vertex x="{shift}" y="15" z="10"/></vertices>
          <triangles><triangle {triangle}/></triangles></mesh></object>
          </resources><build>{items}</build></model>''')
        z.writestr("Metadata/model_settings.config", '<config><object id="1"/>' + settings + "</config>")
        z.writestr("Metadata/project_settings.config", "{}")


class PlacementTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source = Path(folder.name) / "原始.stl"

    def test_rotated_copy_preserves_input(self):
        ascii_stl(self.source, box(30, 1, 12))
        before = self.source.read_bytes()
        report = analyze(self.source)
        json.dumps(report, allow_nan=False)
        self.assertEqual(len(report["orientations"]), 6)
        chosen = report["best"]
        self.assertEqual(chosen["size_mm"], [30, 12, 1])
        self.assertEqual(chosen["base_mm2"], 360)
        target = self.source.with_name("rotated.stl")
        rotate_stl(self.source, target, chosen["orientation"])
        current = analyze(target)["current"]
        self.assertEqual(current["size_mm"], chosen["size_mm"])
        self.assertEqual(current["base_mm2"], chosen["base_mm2"])
        self.assertEqual(placement._read_stl(target)[:, :, 2].min(), 0)
        with self.assertRaises(FileExistsError):
            rotate_stl(self.source, self.source, "original")
        self.assertEqual(self.source.read_bytes(), before)

    def test_floating_horizontal_face_needs_review(self):
        # A shelf supported only on one end, with no steeply sloped faces.
        ascii_stl(self.source, np.concatenate([box(5, 5, 10), box(30, 5, 2) + [0, 0, 10]]))
        current = analyze(self.source)["current"]
        self.assertEqual(current["overhang_pct"], 0)
        self.assertGreater(current["bridge_pct"], 1)
        self.assertTrue(current["needs_support"])

    def test_fit_without_rounding_and_invalid_input(self):
        ascii_stl(self.source, box(256.00001, 5, 10))
        self.assertFalse(analyze(self.source)["current"]["fits_bed"])
        with self.assertRaises(ValueError):
            analyze(self.source, bed=[100, 100, float("nan")])
        bad = box(3.0, 5, 10)
        bad[0, 0, 0] = float("inf")
        ascii_stl(self.source, bad)
        with self.assertRaises(ValueError):
            analyze(self.source)

    def test_instances_on_separate_plates(self):
        path = self.source.with_suffix(".3mf")
        model(path, 1)
        rows = analyze(path)["plates"]
        self.assertEqual([p["id"] for p in rows], [1, 2])
        for p in rows:
            self.assertTrue(p["fits_bed"])
            self.assertEqual(p["size_mm"], [40, 15, 10])

    def test_ambiguous_or_unmatched_instances(self):
        path = self.source.with_suffix(".3mf")
        model(path, 0)
        with self.assertRaises(ValueError):
            analyze(path)
        model(path, 8)
        rows = analyze(path)["plates"]
        self.assertIsNone(rows[1]["fits_bed"])

    def test_equivalence_checks_each_vertex_order_and_paint(self):
        a = self.source.with_suffix(".3mf")
        b = a.with_name("copy.3mf")
        model(a, 1)
        model(b, 1, shift=5, delta=.00001)
        report = placement.compare_world(a, b)
        self.assertTrue(report["equivalent"])
        self.assertAlmostEqual(report["max_error_mm"], .00001)
        for changes in ({"delta": .001}, {"triangle": 'v1="1" v2="2" v3="0"'},
                        {"triangle": 'v1="0" v2="1" v3="2" paint_supports="1"'}):
            model(b, 1, **changes)
            self.assertFalse(placement.compare_world(a, b)["equivalent"])
        model(b, 22)
        self.assertFalse(placement.compare_world(a, b)["equivalent"])


if __name__ == "__main__":
    unittest.main()
