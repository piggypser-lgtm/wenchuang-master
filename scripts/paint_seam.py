"""Object-local Bambu seam placement. Never modify an input or a toolpath."""
from __future__ import annotations

from pathlib import Path
import math
import re
from xml.parsers import expat

import numpy as np

import bambu_3mf as bm
from placement import _matrix


def _target(blobs, inventory, oid):
    obj = next((o for o in inventory["objects"] if o["id"] == oid), None)
    slots = [(p["id"], i) for p in inventory["plates"] for i in p["instances"]
             if i.get("object_id") == oid]
    if (not obj or len(obj["instances"]) != 1 or len(slots) != 1
            or slots[0][1].get("instance_id", "0") != "0"
            or obj["instances"][0]["printable"] != "1"):
        raise ValueError("请指定一个已上盘、可打印且只有一个实例的对象")
    if (len(obj["geometry"]) != 1 or len(obj["parts"]) > 1
            or any(p["attributes"].get("subtype", "normal_part") != "normal_part"
                   or "seam_position" in p["metadata"] for p in obj["parts"])):
        raise ValueError("暂不支持组合件、修改器或已有部件级接缝设置")
    if obj["geometry"][0]["mesh"]["paint_seam_count"]:
        raise ValueError("目标对象已有接缝绘制，请保留原标记或提供未绘制的副本")
    if obj["model_unit"] != "millimeter" or obj["geometry"][0]["unit"] != "millimeter":
        raise ValueError("接缝定位仅支持毫米制工程")

    root = bm._xml(blobs[bm.MODEL])
    core, = root.findall(f"{bm.C}resources/{bm.C}object[@id='{oid}']")
    item, = root.findall(f"{bm.C}build/{bm.C}item[@objectid='{oid}']")
    transform = _matrix(item)
    member, part_id = bm.MODEL, oid
    if core.find(bm.C + "components") is not None:
        component, = core.findall(f"{bm.C}components/{bm.C}component")
        member = component.get(bm.P + "path", "").lstrip("/")
        part_id = component.get("objectid")
        transform = _matrix(component) @ transform
        if not re.fullmatch(r"3D/Objects/[^/]+\.model", member) or not part_id or not part_id.isdecimal():
            raise ValueError("无法唯一定位目标对象的网格文件")
        if obj["parts"] and obj["parts"][0]["attributes"].get("id") != part_id:
            raise ValueError("模型部件与设置中的编号不一致")
    refs = [c for c in root.iter(bm.C + "component")
            if c.get(bm.P + "path", bm.MODEL).lstrip("/") == member and c.get("objectid") == part_id]
    if len(refs) != (0 if member == bm.MODEL else 1):
        raise ValueError("多个对象共享同一网格，不能单独绘制接缝")
    doc = root if member == bm.MODEL else bm._xml(blobs[member])
    mesh, = doc.findall(f"{bm.C}resources/{bm.C}object[@id='{part_id}']/{bm.C}mesh")
    vertices, = mesh.findall(bm.C + "vertices")
    faces, = mesh.findall(bm.C + "triangles")
    if any(len(t) or any(k.split("}")[-1] == "paint_seam" for k in t.attrib) for t in faces):
        raise ValueError("三角面已有接缝标记或附带未知数据")
    xyz = np.asarray([[v.attrib[k] for k in "xyz"] for v in vertices], dtype=np.float64)
    xyz = xyz @ transform[:3, :3] + transform[3, :3]
    if not np.isfinite(xyz).all() or np.any(np.ptp(xyz, axis=0) <= 0):
        raise ValueError("目标对象尺寸或位置异常")
    return obj, slots[0][0], member, part_id, xyz, faces


def _choose_faces(xyz, faces, center, angle, width):
    # In the transformed bed plane, +X = 0°, +Y = 90°. Select whole facets
    # by their centroids, excluding horizontal caps and center fan triangles.
    idx = np.asarray([[t.attrib[k] for k in ("v1", "v2", "v3")] for t in faces], dtype=np.int64)
    verts = xyz[idx]
    local = verts[:, :, :2] - center
    mid = local.mean(axis=1)
    delta = (np.degrees(np.arctan2(mid[:, 1], mid[:, 0])) - angle + 180) % 360 - 180
    cross = np.cross(verts[:, 1] - verts[:, 0], verts[:, 2] - verts[:, 0])
    side = np.linalg.norm(cross[:, :2], axis=1) > 1e-12
    use = (side & (np.abs(delta) < width / 2) & (np.linalg.norm(mid, axis=1) > .01)
           & (np.linalg.norm(local, axis=2).min(axis=1) > .02))
    if not use.any() or use[side].all():
        raise ValueError("指定扇区未选中局部侧面，请调整绘制角度或宽度")
    return use


def _paint(data, part_id, selected):
    # Keep all non-target bytes, including paint_supports and paint_color.
    # Avoid retaining an XML token dictionary for every vertex and triangle.
    parser = expat.ParserCreate(namespace_separator="}")
    path, result = [], bytearray()
    cursor = count = 0
    target = False
    head = re.compile(rb"""(?:[^'">]|'[^']*'|"[^"]*")*>""")

    def enter(name, attrs):
        nonlocal target, cursor, count
        path.append(name.rsplit("}", 1)[-1])
        if path == ["model", "resources", "object"]:
            target = attrs.get("id") == part_id
        if target and path == ["model", "resources", "object", "mesh", "triangles", "triangle"]:
            if count >= len(selected):
                raise ValueError("三角面编号不匹配")
            if selected[count]:
                tag = head.match(data, parser.CurrentByteIndex)
                if not tag:
                    raise ValueError("无法定位三角面标签")
                offset = tag.end() - (2 if data[tag.end()-2:tag.end()] == b"/>" else 1)
                result.extend(data[cursor:offset])
                result.extend(b' paint_seam="4"')
                cursor = offset
            count += 1

    parser.StartElementHandler = enter
    parser.EndElementHandler = lambda _: path.pop()
    parser.Parse(data, True)
    if count != len(selected):
        raise ValueError("接缝绘制时三角面数量不匹配")
    result.extend(data[cursor:])
    return bytes(result)


def _back(data, oid):
    tokens = bm._xml_tokens(data)
    obj, = [t for t in tokens if t["ancestors"] == ("config",)
            and t["name"] == "object" and t["attrs"].get("id") == oid]
    children = [t for t in tokens if t["parent"] is obj]
    existing = [t for t in children if t["name"] == "metadata" and t["attrs"].get("key") == "seam_position"]
    if existing:
        return bm._replace_ranges(data, [bm._attribute_patch(data, existing[0], "value", "back")])
    if obj["self_closing"]:
        raise ValueError("对象设置为空，不能添加接缝位置")
    # Match Studio's lexical order for process overrides, without reordering
    # the object's name, part declarations, or any existing user fields.
    pos = next((t["start"] for t in children if t["name"] == "part" or "face_count" in t["attrs"]
                or (t["name"] == "metadata" and t["attrs"].get("key","") > "seam_position")),
               obj["start_end"])
    return data[:pos] + b'<metadata key="seam_position" value="back"/>\n    ' + data[pos:]


def _run(source, output, object_id, seam):
    if not isinstance(seam, dict) or not re.fullmatch("[1-9][0-9]*", str(object_id)):
        raise ValueError("请指定有效的接缝方案与对象编号")
    mode = seam.get("mode")
    if mode == "paint" and set(seam) == {"mode", "angle", "width"}:
        angle, width = seam["angle"], seam["width"]
        if (not all(type(n) in (int, float) and math.isfinite(n) for n in (angle, width))
                or not 0 <= angle < 360 or not 0 < width <= 180):
            raise ValueError("接缝方向须在 [0,360) 度，扇区总宽须在 (0,180] 度")
    elif seam != {"mode": "back"}:
        raise ValueError("仅支持后置接缝或指定方向和总角宽的接缝绘制")
    source, infos, blobs, config = bm._load(source)
    inventory = bm._inventory(source, blobs, config)
    if not inventory["supported_for_mutation"]:
        raise ValueError("接缝调整需要受支持的未切片可编辑 Bambu Studio 工程")
    oid = str(object_id)
    obj, plate, member, part_id, xyz, faces = _target(blobs, inventory, oid)
    if config.get("spiral_mode", "0") not in ("0", False):
        raise ValueError("螺旋花瓶模式不适用常规接缝调整")
    current = obj["metadata"].get("seam_position", config.get("seam_position"))
    center = (xyz[:, :2].min(axis=0) + xyz[:, :2].max(axis=0)) / 2
    result = {**seam, "object_id": oid, "plate": plate, "center_xy": center.round(6).tolist(),
              "from_position": current, "to_position": current, "painted_faces": 0}
    if mode == "back":
        if current == "back":
            raise ValueError("该对象已使用后置接缝，无新增调整")
        result["to_position"] = "back"
        replacement = {bm.SETTINGS: _back(blobs[bm.SETTINGS], oid)}
    else:
        selected = _choose_faces(xyz, faces, center, angle, width)
        result["painted_faces"] = int(selected.sum())
        if output is not None:
            replacement = {member: _paint(blobs[member], part_id, selected)}
    if output is not None:
        bm._write_copy(source, output, infos, blobs, replacement)
    return result


def inspect_seam(source: Path, object_id: int, seam: dict) -> dict:
    """Resolve the target and preview selection without changing the source."""
    return _run(source, None, object_id, seam)


def apply_seam(source: Path, output: Path, object_id: int, seam: dict) -> dict:
    """Write a fresh editable copy with exactly one requested seam change."""
    return _run(source, Path(output), object_id, seam)
