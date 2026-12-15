import json
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bambu_3mf as bm
from paint_seam import apply_seam, inspect_seam

MESH = "3D/Objects/object_1.model"
PAINT = {"mode": "paint", "angle": 90., "width": 30.}
BACK = {"mode": "back"}


def example():
    # The first side is +X in mesh space. The build item turns it to +Y.
    vertices = "".join(f'<vertex x="{x}" y="{y}" z="{z}"/>' for z in (0, 5)
                       for x, y in ((-3, -2), (3, -2), (3, 2), (-3, 2)))
    faces = "".join(f'<triangle v1="{i}" v2="{j}" v3="{k}" paint_supports="4"/>'
                    for i, j, k in [(1, 2, 6), (1, 6, 5), (0, 1, 5), (0, 5, 4),
                                    (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7),
                                    (0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7)])
    mesh = f'<mesh><vertices>{vertices}</vertices><triangles><!--{faces}-->{faces}</triangles></mesh>'
    objs, items, settings, slots = [], [], [], []
    for oid in (2, 4):
        objs.append(f'<object id="{oid}"><components><component p:path="/{MESH}" objectid="{oid-1}" '
                    'transform="1 0 0 0 1 0 0 0 1 5 1 0"/></components></object>')
        items.append(f'<item objectid="{oid}" transform="0 1 0 -1 0 0 0 0 1 128 132 0"/>')
        settings.append(f'<object id="{oid}"><metadata key="name" value="Obj{oid}"/>'
                        f'<metadata face_count="12"/><part id="{oid-1}" subtype="normal_part"/></object>')
        slots.append(f'<model_instance><metadata key="object_id" value="{oid}"/></model_instance>')
    return {bm.MODEL: (f'<model xmlns="{bm.CORE}" xmlns:p="{bm.PRODUCTION}">'
                       '<metadata name="Application">BambuStudio-02.09.02.65</metadata>'
                       f'<resources>{"".join(objs)}</resources><build>{"".join(items)}</build></model>'),
            bm.SETTINGS: (f'<config>{"".join(settings)}<plate><metadata key="plater_id" value="1"/>'
                          f'{"".join(slots)}</plate></config>'),
            bm.PROJECT: json.dumps({"version": "02.09.02.65", "layer_height": "0.20",
                                    "seam_position": "aligned"}),
            MESH: (f'<model xmlns="{bm.CORE}"><resources><object id="1">{mesh}</object>'
                   f'<object id="3">{mesh}</object></resources></model>'),
            "Metadata/layer_heights_profile.txt": "object_id=1|0;0.2;5;0.12\n"}


class PaintSeamTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.source, self.output = (Path(tmp.name) / n for n in ("input.3mf", "result.3mf"))
        self.write()

    def write(self, changes=()):
        self.data = example()
        for member, old, new in changes:
            self.assertIn(old, self.data[member])
            self.data[member] = self.data[member].replace(old, new, 1)
        with ZipFile(self.source, "w") as archive:
            for name, text in self.data.items():
                archive.writestr(name, text)

    def test_paint_in_bed_coordinates_preserves_other_mesh_and_attributes(self):
        before = self.source.read_bytes()
        preview = inspect_seam(self.source, 2, PAINT)
        self.assertEqual([127, 137], preview["center_xy"])
        self.assertEqual(2, preview["painted_faces"])
        self.assertFalse(self.output.exists())
        self.assertEqual(preview, apply_seam(self.source, self.output, 2, PAINT))
        self.assertEqual(before, self.source.read_bytes())
        with ZipFile(self.output) as out:
            self.assertEqual(set(out.namelist()), set(self.data))
            for name, original in self.data.items():
                new = out.read(name).decode()
                if name == MESH:
                    self.assertEqual(original, new.replace(' paint_seam="4"', ''))
                    faces = list(bm._xml(new.encode()).iter(bm.C + "triangle"))
                    self.assertEqual([0, 1], [i for i, t in enumerate(faces) if t.get("paint_seam") == "4"])
                else:
                    self.assertEqual(original, new)
        for request in (BACK, PAINT):
            with self.assertRaises(ValueError):
                inspect_seam(self.output, 2, request)
        self.assertEqual(2, inspect_seam(self.output, 4, PAINT)["painted_faces"])

    def test_sector_wraps_at_zero(self):
        report = inspect_seam(self.source, 2, {**PAINT, "angle": 359, "width": 60})
        self.assertEqual(2, report["painted_faces"])

    def test_object_override_without_previous_key(self):
        apply_seam(self.source, self.output, 4, BACK)
        result = bm.inspect_project(self.output)
        self.assertEqual("aligned", result["global_settings"]["seam_position"])
        self.assertNotIn("seam_position", result["objects"][0]["metadata"])
        self.assertEqual("back", result["objects"][1]["metadata"]["seam_position"])
        with self.assertRaises(ValueError):
            inspect_seam(self.output, 4, BACK)
        with ZipFile(self.output) as out:
            self.assertEqual(self.data[MESH], out.read(MESH).decode())

    def test_insert_seam_in_studio_order(self):
        from paint_seam import _back
        xml = (b'<config><object id="2"><metadata key="name" value="X"/>'
               b'<metadata key="layer_height" value="0.2"/>'
               b'<metadata key="sparse_infill_density" value="100%"/><part id="1"/></object></config>')
        after = _back(xml,"2")
        self.assertLess(after.index(b"layer_height"), after.index(b"seam_position"))
        self.assertLess(after.index(b"seam_position"), after.index(b"sparse_infill_density"))

    def test_replace_only_existing_object_override(self):
        self.write([(bm.SETTINGS, '<object id="2">',
                     '<object id="2"><metadata key="seam_position" value="nearest"/>')])
        result = apply_seam(self.source, self.output, 2, BACK)
        self.assertEqual("nearest", result["from_position"])
        with ZipFile(self.output) as out:
            self.assertEqual(self.data[bm.SETTINGS].replace("nearest", "back"),
                             out.read(bm.SETTINGS).decode())

    def test_reject_shared_mesh_instances_modifiers_and_spiral_mode(self):
        for edit in [(bm.MODEL, 'objectid="3"', 'objectid="1"'),
                     (bm.MODEL, '</build>', '<item objectid="2"/></build>'),
                     (bm.SETTINGS, 'normal_part', 'modifier_part'),
                     (bm.MODEL, 'objectid="2" transform', 'objectid="2" printable="0" transform'),
                     (bm.PROJECT, '{', '{"spiral_mode":"1",'),
                     (bm.MODEL, "02.09.02.65", "09.99.00.00")]:
            self.write([edit])
            for request in (PAINT, BACK):
                with self.subTest(edit=edit, request=request), self.assertRaises(ValueError):
                    apply_seam(self.source, self.output, 2, request)
                self.assertFalse(self.output.exists())

    def test_reject_invalid_ambiguous_or_empty_request(self):
        for request in [{}, {"mode": "paint"}, {"mode": "wildcard"}, {**BACK, "angle": 90},
                        {**PAINT, "width": 0}, {**PAINT, "width": 181}, {**PAINT, "width": .01},
                        {**PAINT, "angle": -20}, {**PAINT, "angle": 360}, {**PAINT, "angle": float("nan")}]:
            with self.subTest(request=request), self.assertRaises(ValueError):
                apply_seam(self.source, self.output, 2, request)
        self.assertFalse(self.output.exists())
        with self.assertRaises(ValueError):
            inspect_seam(self.source, 9, PAINT)
        before = self.source.read_bytes()
        with self.assertRaises(ValueError):
            apply_seam(self.source, self.source, 2, BACK)
        self.assertEqual(before, self.source.read_bytes())


if __name__ == "__main__":
    unittest.main()
