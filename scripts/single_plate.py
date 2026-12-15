"""Prove that a sliced subset is a literal projection of one retained Bambu plate."""
from __future__ import annotations
import hashlib
from datetime import date
import re
import xml.etree.ElementTree as ET

import bambu_3mf as bm

_RELS = "3D/_rels/3dmodel.model.rels"
_CUT = "Metadata/cut_information.xml"
_THUMB = {"thumbnail_file", "thumbnail_no_light_file", "top_file", "pick_file"}


def _require(ok):
    if not ok:
        raise ValueError("单盘裁减或编号变化无法严格核对")


def _canon(node):
    return ET.canonicalize(ET.tostring(node, encoding="utf-8"), strip_text=True)


def _project(z, pid, sliced):
    """One external mesh per object, one instance each. Reject other layouts."""
    model = bm._xml(z.read(bm.MODEL))
    # Studio rewrites calendar dates on export. Only normalize the text of
    # unique, valid root date fields. Preserve structure and all other data.
    for field in ("CreationDate", "ModificationDate"):
        fields = model.findall(bm.C + f"metadata[@name='{field}']")
        if len(fields) == 1 and not len(fields[0]) and set(fields[0].attrib) == {"name"}:
            value = fields[0].text or ""
            if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",value):
                date.fromisoformat(value)
                fields[0].text = "2000-01-01"
    cfg = bm._xml(z.read(bm.SETTINGS))
    objects = {obj.attrib["id"]: obj for obj in cfg.findall("object")}
    names = {oid: bm._metadata(obj)["name"] for oid, obj in objects.items()}
    _require(len(objects) == len(cfg.findall("object")) == len(set(names.values())) and all(names.values()))
    selected, assigned, others, slots = {}, [], set(), set()
    for plate in cfg.findall("plate"):
        md = bm._metadata(plate)
        idx = md["plater_id"]
        entries = plate.findall("model_instance")
        if sliced:
            _require(md.get("gcode_file") == (f"Metadata/plate_{pid}.gcode" if idx == pid else ""))
            plate.remove(plate.find("metadata[@key='gcode_file']"))
        else:
            _require(not md.get("gcode_file"))
        if idx != pid:
            _require(not sliced or not entries)
            others.add(idx)
            for m in plate.findall("metadata"):
                if m.get("key") in _THUMB:
                    _require(not sliced)
                    plate.remove(m)
        for entry in entries:
            data = bm._metadata(entry)
            oid = data["object_id"]
            assigned.append(oid)
            if idx != pid:
                plate.remove(entry)
            else:
                _require(data["instance_id"] == "0")
                selected[names[oid]] = data["identify_id"]
                slots.add(int(bm._metadata(objects[oid])["extruder"]))
                entry.find("metadata[@key='object_id']").set("value", names[oid])
    _require(others and selected and sorted(assigned) == sorted(objects))
    keep = {k for k, name in names.items() if name in selected}
    parts, files, meshes = {}, set(), {}
    for oid, obj in objects.items():
        if oid not in keep:
            cfg.remove(obj)
            continue
        obj.set("id", names[oid])
        part, = obj.findall("part")
        _require(part.get("subtype") == "normal_part")
        parts[oid] = part.attrib.pop("id")
    cfg[:] = sorted(cfg, key=lambda n: (n.tag != "object", n.get("id", "")))
    for assembly in cfg.findall("assemble"):
        for item in list(assembly):
            oid = item.attrib["object_id"]
            _require(oid in names)
            if oid in keep:
                item.set("object_id", names[oid])
            else:
                assembly.remove(item)
        assembly[:] = sorted(assembly, key=_canon)
    resources, = model.findall(bm.C + "resources")
    build, = model.findall(bm.C + "build")
    _require(sorted(n.get("objectid") for n in build) == sorted(objects) ==
             sorted(n.get("id") for n in resources))
    for obj in list(resources):
        oid = obj.attrib["id"]
        component, = obj.findall(bm.C + "components/" + bm.C + "component")
        filename = component.attrib[bm.P + "path"].lstrip("/")
        _require(re.fullmatch(r"3D/Objects/object_\d+\.model", filename) and filename in z.namelist())
        files.add(filename)
        if oid not in keep:
            resources.remove(obj)
            continue
        obj.set("id", names[oid])
        _require(component.attrib.pop("objectid") == parts[oid])
        # Retain even paint attributes, seam assignments and vertex order.
        # Only the external mesh object's generated ID may change.
        xml = z.read(filename)
        marker = b'<object id="' + parts[oid].encode("ascii") + b'"'
        _require(xml.count(marker) == 1 and xml.count(b"<object ") == 1)
        meshes[filename] = hashlib.sha256(xml.replace(marker, b"<object")).digest()
    for item in list(build):
        oid = item.attrib["objectid"]
        if oid not in keep:
            build.remove(item)
            continue
        item.set("objectid", names[oid])
        _require(item.get("printable", "1") == "1")
        _require(item.attrib.pop(bm.P + "UUID") == f"{int(oid):08x}-b1ec-4553-aec9-835e5b724bb4")
    links = bm._xml(z.read(_RELS))
    _require(len(files) == len(links) and {n.get("Target") for n in links} == {"/"+f for f in files}
             and all(n.get("Type") == "http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"
                     and n.get("TargetMode", "Internal") == "Internal" for n in links))
    cover = bm._xml(z.read("_rels/.rels"))
    for link in cover:
        value = link.get("Target", "")
        if re.fullmatch(r"/Metadata/plate_\d+(_small)?\.png", value):
            _require(value[1:] in z.namelist() and (not sliced or value == f"/Metadata/plate_{pid}.png"
                                                   or value == f"/Metadata/plate_{pid}_small.png"))
            link.set("Target", re.sub(r"plate_\d+", "plate", value))
    if _CUT in z.namelist():
        cut = bm._xml(z.read(_CUT))
        _require(len(cut) == len(objects) and all(
            len(o) == 1 and o[0].tag == "cut_id" and o[0].attrib ==
            {"id": "0", "check_sum": "1", "connectors_cnt": "0"} for o in cut))
    return (_canon(model), _canon(cfg), _canon(cover), meshes, selected, slots), files, others


def verify_subset(src, dst, record):
    pid = str(record["id"])
    _require(not any(n.lower().endswith((".gcode", ".bgcode")) for n in src.namelist()))
    settings = bm._json(src.read(bm.PROJECT))
    _require(settings == bm._json(dst.read(bm.PROJECT)))
    before, files, others = _project(src, pid, False)
    after, kept, _ = _project(dst, pid, True)
    _require(before == after and kept < files)
    selected, slots = before[-2:]
    _require(sorted(selected) == sorted(o["name"] for o in record["objects"]))
    _require(slots == {f["id"] for f in record["filaments"]})
    _require(all(1 <= slot <= len(settings["filament_settings_id"]) for slot in slots))
    plate, = bm._xml(dst.read("Metadata/slice_info.config")).findall("plate")
    _require(bm._metadata(plate)["index"] == pid and len(plate.findall("object")) == len(selected)
             and selected == {o.get("name"): o.get("identify_id") for o in plate.findall("object")}
             and slots == {int(f.get("id")) for f in plate.findall("filament")})
    allowed = files | {_RELS, bm.MODEL, bm.SETTINGS, "_rels/.rels"}
    if _CUT in src.namelist() and _CUT in dst.namelist():
        allowed.add(_CUT)
    for idx in others:
        for stem in ("plate_{}", "plate_{}_small", "plate_no_light_{}", "top_{}", "pick_{}"):
            name = f"Metadata/{stem.format(idx)}.png"
            if name in src.namelist() and name not in dst.namelist():
                allowed.add(name)
    return allowed
