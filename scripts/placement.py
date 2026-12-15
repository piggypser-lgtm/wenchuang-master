"""Read-only placement estimates. Only rotate_stl creates a new, separate file."""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path
import re
import struct

import numpy as np

import bambu_3mf as bm


# Signed axis permutations preserve right-handedness without trigonometric noise.
ROTATIONS = {"original": (1, 2, 3), "flip": (1, -2, -3),
             "x90": (1, -3, 2), "x-90": (1, 3, -2),
             "y90": (3, 2, -1), "y-90": (-3, 2, 1)}
RECORD = np.dtype([("normal", "<f4", 3), ("vertices", "<f4", (3, 3)), ("attr", "<u2")])


def _read_stl(path):
    size = path.stat().st_size
    with path.open("rb") as stream:
        head = stream.read(84)
        count = int.from_bytes(head[80:], "little")
        if size >= 84 and 84 + RECORD.itemsize * count == size:
            records = np.fromfile(stream, dtype=RECORD, count=count)
            if len(records) != count:
                raise ValueError("STL 数据不完整")
            mesh = records["vertices"].astype(np.float64)
        else:
            stream.seek(0)
            data = stream.read().strip()
            if not data.lower().startswith(b"solid") or b"\0" in data:
                raise ValueError("STL 头部或三角面数有误")
            facets = re.findall(rb"\bfacet\b(.*?)\bendfacet\b", data, re.S | re.I)
            if not facets or len(facets) != len(re.findall(rb"\bfacet\b", data, re.I)):
                raise ValueError("ASCII STL 面数据不完整")
            vertices = re.compile(rb"\bvertex\s+(\S+)\s+(\S+)\s+(\S+)", re.I)
            mesh = np.array([vertices.findall(f) for f in facets], dtype=np.float64)
    if (not mesh.size or mesh.shape[1:] != (3, 3) or not np.isfinite(mesh).all()
            or np.abs(mesh).max() > np.finfo(np.float32).max):
        raise ValueError("无有效 STL 三角面或坐标异常")
    return mesh


def _dimensions(size, bed):
    # Compare before rounding. The slicer still has to verify clearances and keep-out areas.
    return {"size_mm": size.round(4).tolist(), "fits_bed": bool(np.all(size <= bed))}


def _normals(mesh):
    cross = np.cross(mesh[:, 1] - mesh[:, 0], mesh[:, 2] - mesh[:, 0])
    lengths = np.linalg.norm(cross, axis=1, keepdims=True)
    if not np.isfinite(lengths).all() or not lengths.any():
        raise ValueError("无有效面积或坐标超出范围")
    return np.divide(cross, lengths, out=np.zeros_like(cross), where=lengths > 0), lengths[:, 0] / 2


def _stl(path, bed):
    mesh = _read_stl(path)
    normals, area = _normals(mesh)
    size = np.ptp(mesh.reshape(-1, 3), axis=0)
    total = area.sum()
    rows = []
    warnings = ["按毫米估算，未检查网格闭合、受力、支撑拆除空间或打印板禁区。"]
    if np.any(area == 0):
        warnings.append("有退化三角面，请复核网格。")
    for name, axes in ROTATIONS.items():
        index = np.abs(axes) - 1
        direction = 1 if axes[2] > 0 else -1
        z = mesh[:, :, index[2]] * direction
        nz = normals[:, index[2]] * direction
        high = z.max(axis=1) - z.min()
        base = area[(high < .05) & (nz < -.99)].sum()
        floating = high >= .05
        horizontal = area[floating & (nz < -.985)].sum()
        steep = area[floating & (nz >= -.985) & (nz < -np.sin(np.pi / 3))].sum()
        # A downward horizontal surface could be a cantilever, not an anchored bridge.
        # Treat it as potentially unsupported until a real slice can be reviewed.
        rows.append({"orientation": name, **_dimensions(size[index], bed),
                     "base_mm2": round(float(base), 3),
                     "overhang_pct": round(float(100 * steep / total), 3),
                     "bridge_pct": round(float(100 * horizontal / total), 3),
                     "needs_support": bool(steep > .02 * total or horizontal >= 1.0),
                     "support_risk_mm2": round(float(steep + horizontal), 3)})
    # Avoid standing a large body on a tiny detail to reduce overhangs. Scale the
    # minimum contact target down for small parts with no large available face.
    contact = min(50, max((r["base_mm2"] for r in rows if r["fits_bed"]), default=0) / 4)
    best = min(rows, key=lambda r: (not r["fits_bed"], r["base_mm2"] < contact,
                                    r["support_risk_mm2"], -r["base_mm2"], r["size_mm"][2]))
    if not best["fits_bed"]:
        warnings.append("六个正交方向均超出尺寸范围，尚未评估斜放。")
    if best["base_mm2"] < 50:
        warnings.append("候选方向接地面积较小，请复核附着和外沿。")
    if best["bridge_pct"] or rows[0]["bridge_pct"]:
        warnings.append("桥接占比仅代表近水平悬空面，未核实两端支点和跨度，可能需要支撑。")
    return {"format": "stl", "current": rows[0], "best": best, "orientations": rows,
            "triangles": len(mesh), "warnings": warnings}


def rotate_stl(source: Path, output: Path, orientation: str) -> Path:
    """Apply the chosen orientation to a fresh binary STL. Never overwrite an existing file."""
    source, output = Path(source), Path(output)
    if orientation not in ROTATIONS or any(p.suffix.lower() != ".stl" for p in (source, output)):
        raise ValueError("请指定 STL 文件和有效方向")
    axes = ROTATIONS[orientation]
    mesh = _read_stl(source)[:, :, np.abs(axes) - 1] * np.sign(axes)
    mesh[:, :, 2] -= mesh[:, :, 2].min()
    rec = np.zeros(len(mesh), dtype=RECORD)
    rec["normal"], rec["vertices"] = _normals(mesh)[0], mesh
    if not np.isfinite(rec["vertices"]).all():
        raise ValueError("旋转后超出 STL 坐标范围")
    with output.open("xb") as stream:
        stream.write(struct.pack("<80sI", b"Slice Master", len(mesh)))
        rec.tofile(stream)
    return output


def _matrix(node):
    mat = np.eye(4)
    if "transform" in node.attrib:
        mat[:, :3] = np.array(bm._floats(node.get("transform"), 12)).reshape(4, 3)
    if abs(np.linalg.det(mat[:3, :3])) < 1e-12:
        raise ValueError("存在退化变换")
    return mat


def _project(path, bed, capture=None):
    _, _, blobs, _ = bm._load(path)
    model = bm._xml(blobs[bm.MODEL])
    settings = bm._xml(blobs[bm.SETTINGS])
    if model.tag != bm.C + "model" or settings.tag != "config":
        raise ValueError("未知工程格式")
    if model.get("unit", "millimeter") != "millimeter":
        raise ValueError("仅支持毫米制拓竹工程")
    warnings = ["仅核对各盘包围尺寸，未检查实际位置、禁区、支撑和碰撞。"]
    objects = model.findall(bm.C + "resources/" + bm.C + "object")
    by_id = {ob.get("id"): ob for ob in objects}
    if None in by_id or len(objects) != len(by_id):
        raise ValueError("工程存在缺失或重复的对象编号")
    definitions = settings.findall("object")
    if capture is not None and (len(definitions) != len(by_id)
                                or {ob.get("id") for ob in definitions} != set(by_id)):
        raise ValueError("对象信息不完整")
    special = {ob.get("id") for ob in definitions
               if any(p.get("subtype", "normal_part") != "normal_part" for p in ob.findall("part"))}
    instances = defaultdict(list)
    for item in model.findall(bm.C + "build/" + bm.C + "item"):
        instances[item.get("objectid")].append(item)
    cache, faces = {}, {}

    def vertices(member, oid):
        if (member, oid) not in cache:
            root = model if member == bm.MODEL else bm._xml(blobs[member])
            if root.get("unit", "millimeter") != "millimeter":
                raise ValueError("部件单位未知")
            matches = [ob for ob in root.findall(bm.C + "resources/" + bm.C + "object")
                       if ob.get("id") == oid]
            if len(matches) != 1 or matches[0].find(bm.C + "mesh") is None:
                raise ValueError("缺失网格或存在嵌套组件")
            mesh = matches[0].find(bm.C + "mesh")
            if capture is not None:
                if [v.tag for v in mesh] != [bm.C + "vertices", bm.C + "triangles"]:
                    raise ValueError("不支持的网格结构")
                if any(set(v.keys()) != set("xyz") or len(v) for v in mesh.find(bm.C + "vertices")):
                    raise ValueError("顶点附带额外数据")
                if any(len(t) for t in mesh.find(bm.C + "triangles")):
                    raise ValueError("三角面附带嵌套数据")
                faces[member, oid] = bm._mesh_signature(mesh)["triangles_sha256"]
            points = np.array([[v.attrib[k] for k in "xyz"] for v in mesh.find(bm.C + "vertices")],
                              dtype=np.float64)
            if not points.size or not np.isfinite(points).all() or not len(mesh.find(bm.C + "triangles")):
                raise ValueError("网格为空或坐标异常")
            cache[member, oid] = points
        return cache[member, oid]

    def bounds(oid, index, plate_id):
        if oid in special or index < 0 or oid not in by_id:
            raise ValueError("存在修改器、特殊部件或未知对象")
        item = instances[oid][index]
        if item.get("printable", "1") != "1":
            raise ValueError("含停用的实例")
        build = _matrix(item)
        obj = by_id[oid]
        parts = obj.findall(bm.C + "components/" + bm.C + "component")
        if obj.find(bm.C + "mesh") is not None:
            if parts:
                raise ValueError("网格与组件混用")
            parts = [None]
        if not parts:
            raise ValueError("无可读部件")
        for part_index, part in enumerate(parts):
            if part is None:
                name, part_id, local = bm.MODEL, oid, np.eye(4)
            else:
                name = part.get(bm.P + "path", bm.MODEL).lstrip("/")
                part_id, local = part.attrib["objectid"], _matrix(part)
            xyz = vertices(name, part_id)
            matrix = local @ build
            transformed = xyz @ matrix[:3, :3] + matrix[3, :3]
            if not np.isfinite(transformed).all():
                raise ValueError("部件变换结果无效")
            if capture is not None:
                key = plate_id, oid, index, part_index, name, part_id
                capture[key] = (faces[name, part_id], local[:3, :3], build[:3, :3], transformed)
            yield transformed.min(axis=0), transformed.max(axis=0)

    plates, assigned, ids = [], set(), set()
    for plate in settings.findall("plate"):
        pid = int(bm._metadata(plate).get("plater_id") or 0)
        if pid <= 0 or pid in ids:
            raise ValueError("盘号缺失或重复")
        ids.add(pid)
        members = plate.findall("model_instance")
        row = {"id": pid, "instances": len(members), "size_mm": None, "fits_bed": None}
        try:
            boxes = []
            for member in members:
                md = bm._metadata(member)
                oid = md["object_id"]
                if "instance_id" not in md and len(instances[oid]) != 1:
                    raise ValueError("无法匹配实例")
                key = oid, int(md.get("instance_id", "0"))
                if key in assigned:
                    raise bm.Bambu3MFError("同一实例被重复分配")
                assigned.add(key)
                boxes.extend(bounds(*key, pid))
            if not boxes:
                raise ValueError("空盘或只有路径，没有模型")
            low, high = zip(*boxes)
            row.update(_dimensions(np.max(high, axis=0) - np.min(low, axis=0), bed))
        except bm.Bambu3MFError:
            raise
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            row["reason"] = str(exc)
            warnings.append(f"第 {pid} 盘尺寸无法核实，请复核模型和实例映射。")
        plates.append(row)
    if not plates:
        raise ValueError("未找到拓竹分盘信息")
    complete = assigned == {(oid, i) for oid, items in instances.items() for i in range(len(items))}
    if not complete:
        warnings.append("分盘清单与模型实例不完全对应，需人工复核。")
    if capture is not None and (not complete or set(instances) != set(by_id) or not capture
                                or any(row["size_mm"] is None for row in plates)):
        raise ValueError("实例、部件或分盘映射无法完整核对")
    return {"format": "3mf", "plates": plates, "warnings": warnings}


def compare_world(before: Path, after: Path) -> dict:
    """Verify placed geometry only. Metadata and print settings require a separate check."""
    try:
        a, b = {}, {}
        _project(before, np.full(3, np.inf), a)
        _project(after, np.full(3, np.inf), b)
        if a.keys() != b.keys():
            raise ValueError("盘、对象、实例或部件映射不同")
        maximum = 0.0
        for key, (faces, part, instance, xyz) in a.items():
            faces2, part2, instance2, xyz2 = b[key]
            if faces != faces2 or xyz.shape != xyz2.shape:
                raise ValueError("三角面索引、顺序、属性或顶点数量变化")
            if not (np.array_equal(part, part2) and np.array_equal(instance, instance2)):
                raise ValueError("存在非平移的变换差异")
            maximum = max(maximum, float(np.linalg.norm(xyz - xyz2, axis=1).max()))
        if not np.isfinite(maximum):
            raise ValueError("顶点误差无法计算")
        ok = maximum <= 0.0001
        return {"equivalent": ok, "max_error_mm": maximum,
                "reason": "面索引、顺序及属性一致，所有世界坐标误差在容限内" if ok else "世界坐标差异超过 0.0001 mm"}
    except (ValueError, OSError, KeyError, IndexError, TypeError) as exc:
        return {"equivalent": False, "max_error_mm": None, "reason": str(exc)}


def analyze(path: Path, bed=(256, 256, 256)) -> dict:
    path = Path(path)
    bed = np.array(bed, dtype=np.float64)
    if bed.shape != (3,) or not np.isfinite(bed).all() or not np.all(bed > 0):
        raise ValueError("需要三个有效的打印范围尺寸")
    if path.suffix.lower() == ".stl":
        return _stl(path, bed)
    if path.suffix.lower() == ".3mf":
        return _project(path, bed)
    raise ValueError("仅支持 STL 和拓竹 3MF 工程")
