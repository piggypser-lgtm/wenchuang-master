"""A two-plate engineering project reduced to the second plate by the slicer."""
import io
from pathlib import Path
import sys
import unittest
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bambu_3mf as bm
from single_plate import verify_subset


def sample(sliced, replace=None):
    files = {bm.PROJECT: '{"filament_settings_id":["PLA"]}', "_rels/.rels": "<rels/>"}
    settings, model, build, links, plates = [], [], [], [], []
    for pid in (1, 2):
        plate = f'<plate><metadata key="plater_id" value="{pid}"/>'
        if sliced:
            target = "Metadata/plate_2.gcode" if pid == 2 else ""
            plate += f'<metadata key="gcode_file" value="{target}"/>'
            if pid == 1:
                plates.append(plate + "</plate>")
                continue
        oid = 2 if sliced else 2 * pid
        part = oid - 1
        path = f"3D/Objects/object_{pid}.model"
        files[path] = f'<object id="{part}"><mesh><vertex x="3"/><triangle v1="0"/></mesh></object>'
        settings.append(f'<object id="{oid}"><metadata key="name" value="T{pid}"/>'
                        f'<metadata key="extruder" value="1"/><part id="{part}" subtype="normal_part"/>'
                        '<metadata key="layer_height" value="0.20"/></object>')
        plates.append(plate + f'<model_instance><metadata key="object_id" value="{oid}"/>'
                      '<metadata key="instance_id" value="0"/><metadata key="identify_id" value="7"/>'
                      '</model_instance></plate>')
        links.append(f'<Relationship Target="/{path}" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>')
        model.append(f'<object id="{oid}"><components><component p:path="/{path}" objectid="{part}"/></components></object>')
        build.append(f'<item objectid="{oid}" p:UUID="{oid:08x}-b1ec-4553-aec9-835e5b724bb4" transform="1 0 0 0 1 0 0 0 1 5 0 0"/>')
    files[bm.SETTINGS] = "<config>" + "".join(settings + plates) + "</config>"
    files[bm.MODEL] = (f'<model xmlns="{bm.CORE}" xmlns:p="{bm.PRODUCTION}"><resources>'
                       + "".join(model) + "</resources><build>" + "".join(build) + "</build></model>")
    files["3D/_rels/3dmodel.model.rels"] = "<rels>" + "".join(links) + "</rels>"
    files["Metadata/slice_info.config"] = ('<config><plate><metadata key="index" value="2"/>'
        '<object name="T2" identify_id="7"/><filament id="1"/></plate></config>')
    if replace:
        name, old, new = replace
        if old not in files[name]:
            raise AssertionError("invalid test mutation")
        files[name] = files[name].replace(old, new, 1)
    stream = io.BytesIO()
    with ZipFile(stream, "w") as z:
        for name, content in files.items():
            z.writestr(name, content)
    return ZipFile(stream)


class SinglePlate(unittest.TestCase):
    record = {"id": 2, "objects": [{"name": "T2"}], "filaments": [{"id": 1}]}

    def test_renumbering(self):
        with sample(False) as src, sample(True) as out:
            self.assertIn("3D/Objects/object_1.model", verify_subset(src, out, self.record))

    def test_reexport_on_another_day(self):
        def fields(day, extra=""):
            return (bm.MODEL, "<resources>", f'<metadata name="CreationDate">{day}</metadata>'
                    f'<metadata name="ModificationDate">{day}</metadata>{extra}<resources>')
        with sample(False,fields("2026-12-14")) as src, sample(True,fields("2026-12-15")) as out:
            verify_subset(src,out,self.record)
        for bad in [fields("2026-02-31"), fields("2026-12-15",'<metadata name="Title">changed</metadata>'),
                    fields("2026-12-15",'<metadata name="CreationDate">2026-12-14</metadata>'), None]:
            with sample(False,fields("2026-12-14")) as src, sample(True,bad) as out:
                with self.assertRaises(ValueError):
                    verify_subset(src,out,self.record)

    def test_mutations_fail(self):
        for change in [(bm.SETTINGS, "0.20", "0.18"), (bm.SETTINGS, 'extruder" value="1', 'extruder" value="2'),
                       (bm.PROJECT, "PLA", "PETG"), (bm.MODEL, "5 0 0", "6 0 0"),
                       ("3D/Objects/object_2.model", 'x="3"', 'x="5"'),
                       ("3D/Objects/object_2.model", 'v1="0"', 'v1="1"'),
                       ("Metadata/slice_info.config", 'id="1"', 'id="2"')]:
            with self.subTest(change=change), sample(False) as src, sample(True, change) as out:
                with self.assertRaises(ValueError):
                    verify_subset(src, out, self.record)
