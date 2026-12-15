import hashlib
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bambu_3mf as mf
from editable import extract_project


class ExtractionTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.src = Path(work.name, "source.3mf")
        self.out = Path(work.name, "editable.3mf")
        self.code = "Metadata/plate_1.gcode"
        self.files = {
            "[Content_Types].xml": b"<Types/>",
            "_rels/.rels": b'<Relationships><Relationship Target="/3D/3dmodel.model"/></Relationships>',
            mf.MODEL: f"""<model xmlns="{mf.CORE}">
            <metadata name="Application">BambuStudio-{mf.SUPPORTED_VERSION}</metadata>
            <resources><object id="1"><mesh><vertices>
            <vertex x="0" y="0" z="0"/><vertex x="1" y="0" z="0"/><vertex x="0" y="1" z="0"/>
            </vertices><triangles><triangle v1="0" v2="1" v3="2"/></triangles></mesh></object>
            </resources><build><item objectid="1"/></build></model>""".encode(),
            mf.SETTINGS: b"""<config><object id="1"/><plate>
            <metadata key="plater_id" value="1"/><metadata key="gcode_file" value="Metadata/plate_1.gcode"/>
            <metadata key="thumbnail_file" value="Metadata/plate_1.png"/>
            <model_instance><metadata key="object_id" value="1"/></model_instance></plate></config>""",
            mf.PROJECT: json.dumps({"version": mf.SUPPORTED_VERSION, "layer_height": "0.2"}).encode(),
            "Metadata/plate_1.png": b"thumbnail",
            "Metadata/plate_1.json": b"{}",
            "Metadata/_rels/model_settings.config.rels": b"""<Relationships><Relationship
            Type="http://schemas.bambulab.com/package/2021/gcode" Target="/Metadata/plate_1.gcode"/>
            </Relationships>""",
            "Metadata/slice_info.config": b'<config><header/><plate><metadata key="index" value="1"/></plate></config>',
            "Metadata/filament_sequence.json": b'{"plate_1":{"sequence":[2]}}',
            self.code: b"mock path",
            self.code + ".md5": hashlib.md5(b"mock path").hexdigest().encode(),
        }

    def save(self):
        with zipfile.ZipFile(self.src, "w") as f:
            for name, data in self.files.items():
                f.writestr(name, data)

    def test_roundtrip(self):
        self.save()
        original = self.src.read_bytes()
        inv = extract_project(self.src, self.out)
        self.assertEqual(self.src.read_bytes(), original)
        self.assertTrue(inv["supported_for_mutation"])
        self.assertEqual(inv["file_role"], "editable_project")
        self.assertEqual(inv["plates"][0]["object_ids"], ["1"])
        with zipfile.ZipFile(self.out) as f:
            self.assertEqual(f.read(mf.MODEL), self.files[mf.MODEL])
            self.assertEqual(f.read(mf.PROJECT), self.files[mf.PROJECT])
            self.assertNotIn(b"gcode_file", f.read(mf.SETTINGS))
            self.assertNotIn("Metadata/plate_1.json", f.namelist())
            self.assertNotIn("Metadata/_rels/model_settings.config.rels", f.namelist())
            self.assertNotIn(self.code, f.namelist())
            self.assertNotIn(self.code + ".md5", f.namelist())
            self.assertNotIn(b"<plate", f.read("Metadata/slice_info.config"))
            self.assertEqual(json.loads(f.read("Metadata/filament_sequence.json"))["plate_1"]["sequence"], [])
            self.assertEqual(f.read("Metadata/plate_1.png"), b"thumbnail")

    def test_reject_damage_or_stale_links(self):
        for key, value in [(self.code, b"tampered"), ("Metadata/slice_info.config", b"<config/>"),
                           ("_rels/.rels", b'<Relationships><Relationship Target="/Metadata/plate_1.gcode"/></Relationships>'),
                           (mf.SETTINGS, self.files[mf.SETTINGS].replace(b"plate_1.gcode", b"plate_3.gcode"))]:
            with self.subTest(key=key), patch.dict(self.files, {key: value}):
                self.save()
                with self.assertRaises(mf.Bambu3MFError):
                    extract_project(self.src, self.out)
                self.assertFalse(self.out.exists())

    def test_refuse_toolpath_only(self):
        self.files[mf.MODEL] = (f'<model xmlns="{mf.CORE}"><metadata name="Application">'
                               f'BambuStudio-{mf.SUPPORTED_VERSION}</metadata><resources/><build/></model>').encode()
        self.files[mf.SETTINGS] = (b'<config><plate><metadata key="plater_id" value="1"/>'
                                  b'<metadata key="gcode_file" value="Metadata/plate_1.gcode"/></plate></config>')
        self.save()
        self.assertEqual(mf.inspect_project(self.src)["file_role"], "sliced_toolpath")
        with self.assertRaises(mf.Bambu3MFError):
            extract_project(self.src, self.out)
        self.assertFalse(self.out.exists())

    def test_never_overwrite(self):
        self.save()
        self.out.write_bytes(b"keep")
        with self.assertRaises(mf.Bambu3MFError):
            extract_project(self.src, self.out)
        self.assertEqual(self.out.read_bytes(), b"keep")

    def test_failed_readback_leaves_no_project(self):
        self.save()
        with patch.object(mf, "inspect_project", side_effect=mf.Bambu3MFError("test")):
            with self.assertRaises(mf.Bambu3MFError):
                extract_project(self.src, self.out)
        self.assertFalse(self.out.exists())
