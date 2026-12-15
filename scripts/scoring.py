"""Read one verified, offline Bambu run. Eligibility covers estimates only."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import re
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile


def _number(value, *, allow_zero=False):
    return (type(value) in (int, float) and math.isfinite(value)
            and (value > 0 or (allow_zero and value == 0)))


def _ids(items):
    if not isinstance(items, list) or not items or not all(type(i) is int and i > 0 for i in items):
        raise ValueError("盘号无效")
    if len(items) != len(set(items)):
        raise ValueError("盘号重复")
    return sorted(items)


def _hash(path):
    with path.open("rb") as stream:
        h = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _canonical_settings(root):
    # Studio enumerates independent object declarations and assembly transforms
    # in arbitrary order. Never reorder plates, print instances or part settings.
    objects = iter(sorted(root.findall("object"), key=lambda n:n.get("id","")))
    root[:] = [next(objects) if node.tag=="object" else node for node in root]
    for assembly in root.findall("assemble"):
        if all(n.tag=="assemble_item" and n.get("object_id") for n in assembly):
            assembly[:] = sorted(assembly,key=lambda n:ET.canonicalize(ET.tostring(n),strip_text=True))
    return ET.canonicalize(ET.tostring(root),strip_text=True)


def _arranged_plate(old, new, config, record, plate_meta):
    """Corroborate the single-slot defaults that Studio adds on the first slice."""
    from bambu_3mf import _metadata as fields
    prior, current = fields(old), fields(new)
    pid = str(record["id"])
    expected = {"filament_maps": "1", "filament_volume_maps": "0",
                "gcode_file": f"Metadata/plate_{pid}.gcode"}
    if (prior.get("plater_id") != pid or prior.get("gcode_file") != ""
            or prior.get("filament_map_mode") != "Auto For Flush"
            or "filament_maps" in prior or "filament_volume_maps" in prior
            or current != {**prior, **expected}
            or len(config.get("filament_settings_id", [])) != 1
            or len(config.get("nozzle_diameter", [])) != 1
            or config.get("filament_map") != ["1"] or config.get("filament_volume_map") != ["0"]
            or [f["id"] for f in record["filaments"]] != [1]
            or plate_meta.get("filament_maps") != "1"):
        return False
    for child in new.findall("metadata"):
        key = child.get("key")
        if key in expected and (set(child.attrib) != {"key", "value"} or len(child) or child.text):
            return False
    return True


def _derived_paths(run, verification, records, notes, meta_by_plate):
    """Narrowly corroborate aliases introduced when Studio serializes a slice."""
    import bambu_3mf as bm

    before, after = run / "accepted-input.3mf", run / "output/sliced.3mf"
    comparison = verification.get("configuration_comparison", {})
    checked = set()
    paths = {f["detail"]["path"] for f in verification["issues"] if f.get("kind") == "output_difference"}
    subset = len(records) == 1 and any(re.fullmatch(r"/plates/\d+/instances", path) for path in paths)
    expected = {f"Metadata/plate_{p['id']}.gcode" for p in records}
    rels = "Metadata/_rels/model_settings.config.rels"
    sequence = "Metadata/filament_sequence.json"
    with ZipFile(before) as src, ZipFile(after) as dst:
        if subset:
            from single_plate import verify_subset
            try:
                members = verify_subset(src, dst, records[0])
            except (ValueError, KeyError, IndexError, AttributeError, TypeError):
                notes.append("无法证明单盘结果与原工程一致，保留所有差异。")
                return set()
            checked.update("/members/" + m for m in members)
            checked.update("/three_d_sha256/" + m for m in members if m.startswith("3D/"))
            notes.append(f"已核对第 {records[0]['id']} 盘的网格、变换、对象参数及料槽，其他盘仅在切片副本中清空。")
        if rels not in src.namelist() and rels in dst.namelist():
            links = bm._xml(dst.read(rels))
            if len(links) == len(expected) and all(
                    child.get("Type") == "http://schemas.bambulab.com/package/2021/gcode" and
                    child.get("TargetMode", "Internal") == "Internal" for child in links
            ) and {c.get("Target", "").lstrip("/") for c in links} == expected:
                checked.add("/members/" + rels)

        if bm.SETTINGS in src.namelist() and bm.SETTINGS in dst.namelist():
            old, new = (bm._xml(z.read(bm.SETTINGS)) for z in (src, dst))
            previous = old.findall("plate")
            by_id = {str(p["id"]): p for p in records}
            mapped = set()
            config = None
            for index, plate in enumerate(new.findall("plate")):
                pid = bm._metadata(plate).get("plater_id")
                target = f"Metadata/plate_{pid}.gcode"
                first_slice = (not subset and pid in by_id and index < len(previous)
                               and bm._metadata(previous[index]).get("gcode_file") == "")
                if first_slice and config is None:
                    config = bm._json(src.read(bm.PROJECT))
                if first_slice and _arranged_plate(previous[index], plate, config,
                                                   by_id[pid], meta_by_plate[int(pid)][0]):
                    for m in plate.findall("metadata"):
                        if m.get("key") in ("filament_maps", "filament_volume_maps"):
                            plate.remove(m)
                        elif m.get("key") == "gcode_file":
                            m.set("value", "")
                    mapped.update(f"/plates/{index}/metadata/{key}" for key in
                                  ("filament_maps", "filament_volume_maps", "gcode_file"))
                    continue
                for m in plate.findall("metadata"):
                    if target in expected and m.get("key") == "gcode_file" and m.get("value") == target:
                        plate.remove(m)
            # Studio can reorder object definitions without changing any instances.
            for root in (old, new):
                root[:] = sorted(root, key=lambda n: (n.tag != "object", n.get("id", "") if n.tag == "object" else ""))
            if _canonical_settings(old) == _canonical_settings(new):
                checked.add("/members/" + bm.SETTINGS)
                checked.update(mapped)

        if sequence in src.namelist() and sequence in dst.namelist():
            old, new = (bm._json(z.read(sequence)) for z in (src, dst))
            # Preserve all user-authored choices. Allow only derived single-nozzle
            # arrays consistent with the actual slot IDs for the selected plates.
            for p in records:
                name = f"plate_{p['id']}"
                if name not in old or name not in new:
                    continue
                for key in ("sequence", "nozzle_sequence", "optimal_assignment"):
                    values = new[name].get(key)
                    if old[name].get(key) == [] and isinstance(values, list) and values:
                        ids = {f["id"] for f in p["filaments"]} if key == "sequence" else {0}
                        if all(type(i) is int for i in values) and set(values) == ids:
                            new[name][key] = []
            if old == new:
                checked.add("/members/" + sequence)
    derived = paths & {p + suffix for p in checked for suffix in ("", "/size", "/sha256")}
    if derived:
        notes.append("已核对分盘、G-code 关联或耗材顺序的派生信息，原核验报告保留。")
    if subset:
        # Complete XML of the projected model and plate settings matched after
        # renumbering. Only the corresponding identity and membership paths vary.
        identity = r"/objects/[^/]+(?:/id|/parts/0/(?:attributes/id|xml)|/instances/0/attributes/(?:objectid|\{[^}]+\}UUID))?"
        membership = r"/plates/\d+/(?:instances(?:/\d+/object_id)?|object_ids(?:/\d+)?|metadata/(?:gcode_file|pick_file|thumbnail_file|thumbnail_no_light_file|top_file))"
        return derived | {p for p in paths if re.fullmatch(identity, p) or re.fullmatch(membership, p)}
    model_path = r"(?:/members/3D/|/three_d_sha256/3D/)(?:3dmodel|Objects/[^/]+)\.model(?:/(?:size|sha256))?"
    coordinates = r"/objects/.+/(?:instances/\d+/(?:attributes/transform|transform/\d+)|geometry/\d+/(?:mesh/vertices_sha256|transform/\d+))"
    world_paths = {p for p in paths if re.fullmatch(model_path, p) or re.fullmatch(coordinates, p)}
    if world_paths and not comparison.get("geometry_equivalence_unverified", True):
        try:
            from placement import compare_world
            result = compare_world(before, after)
            if result["equivalent"] is True:
                derived.update(world_paths)
                notes.append(f"已复核世界坐标，最大偏差 {result['max_error_mm']:.6g} mm。")
            else:
                notes.append("几何复核未通过，" + result["reason"])
        except ImportError:
            notes.append("缺少几何检查依赖，未确认坐标等价。")
    return derived


def _check_issues(issues, problems, notes, derived):
    # Keep the full adapter report untouched. These exceptions affect sending or
    # first-layer reporting, not the independently corroborated per-plate totals.
    ancillary = {"invalid_first_layer_time": "首层耗时不可用",
                 "missing_printer_model_id": "缺少设备型号标识，不能据此发送打印"}
    if not isinstance(issues, list):
        raise ValueError("缺少核验结果")
    for finding in issues:
        kind = finding["kind"]
        detail = finding.get("detail", {})
        pos = f"盘 {finding['plate']} " if finding.get("plate") else ""
        if kind in ancillary:
            notes.append(pos + ancillary[kind])
        elif kind == "derived_output_difference" or (
                kind == "output_difference" and detail.get("path") in derived
                and detail.get("category") in {"geometry", "geometry_bytes", "object", "member_bytes", "plate"}):
            continue
        elif kind == "slicer_warning":
            msg = finding.get("message") or "未分类切片警告"
            (notes if msg == "not_support_traditional_timelapse" else problems).append(pos + str(msg))
        else:
            problems.append((pos + kind + " " + str(detail.get("path") or finding.get("message") or "")).strip())


def _metadata(archive, selected):
    name = "Metadata/slice_info.config"
    if archive.getinfo(name).file_size > 16 * 1024 * 1024:
        raise ValueError("切片元数据过大")
    data = archive.read(name)
    if re.search(rb"<!\s*(DOCTYPE|ENTITY)", data, re.I):
        raise ValueError("无法读取含实体声明的切片元数据")
    result = {}
    for node in ET.fromstring(data).findall("plate"):
        meta = {m.get("key"): m.get("value") for m in node.findall("metadata")}
        pid = int(meta["index"])
        if pid in selected:
            if pid in result:
                raise ValueError("切片元数据有重复盘号")
            result[pid] = meta, node
    if sorted(result) != selected:
        raise ValueError("切片元数据与指定盘不匹配")
    return result


def summarize(run: Path, expected: list[int]) -> dict:
    """A failed verification cannot win even if Studio supplied estimates."""
    problems, notes, plates = [], [], []
    output = run / "output"
    archive = output / "sliced.3mf"
    try:
        selected = _ids(expected)
        v = json.loads((run / "verification.json").read_text(encoding="utf-8-sig"))
        raw = json.loads((output / "result.json").read_text(encoding="utf-8-sig"))
        if v.get("result") != raw or type(raw["return_code"]) is not int or raw["return_code"] != 0:
            raise ValueError("切片失败，或结果与本次核验不一致")
        if _hash(archive) != v["output_sha256"]:
            raise ValueError("切片工程与核验时不一致")
        comparison = v.get("configuration_comparison")
        if comparison is not None and (comparison["before"]["sha256"] != _hash(run / "accepted-input.3mf")
                                       or comparison["after"]["sha256"] != v["output_sha256"]):
            raise ValueError("核验报告与本次输入或输出不一致")
        records = raw["sliced_plates"]
        if _ids([p["id"] for p in records]) != selected or _ids([g["plate"] for g in v["gcode"]]) != selected:
            raise ValueError("请求、切片结果及 G-code 盘号不一致")
        with ZipFile(archive) as z:
            meta_by_plate = _metadata(z, selected)
            ids = [int(m[1]) for n in z.namelist() if (m := re.fullmatch(r"Metadata/plate_(\d+)\.gcode", n))]
            if _ids(ids) != selected:
                raise ValueError("归档内 G-code 覆盖范围与指定盘不一致")
            for g in v["gcode"]:
                pid = g["plate"]
                filename = f"plate_{pid}.gcode"
                item = z.getinfo("Metadata/" + filename)
                if g.get("md5_valid") is not True or not item.file_size or item.file_size != g["bytes"]:
                    problems.append(f"盘 {pid} G-code 核验失败")
                if (output / filename).exists() and _hash(output / filename) != g["sha256"]:
                    problems.append(f"盘 {pid} 独立 G-code 已变更")
        derived = (_derived_paths(run, v, records, notes, meta_by_plate)
                   if comparison and v["issues"] and not problems else set())
        _check_issues(v["issues"], problems, notes, derived)
        for p in sorted(records, key=lambda item: item["id"]):
            pid = p["id"]
            meta, node = meta_by_plate[pid]
            duration = p["total_predication"]
            amounts = [f["total_used_g"] for f in p["filaments"]]
            if not _number(duration) or duration < 1 or not all(_number(a, allow_zero=True) for a in amounts):
                raise ValueError(f"盘 {pid} 耗时或用料无效")
            grams = math.fsum(amounts)
            if (not _number(round(grams, 2)) or not _number(float(meta["weight"]))
                    or not math.isclose(float(meta["weight"]), grams, abs_tol=0.011)
                    or not _number(float(meta["prediction"]))
                    or not math.isclose(float(meta["prediction"]), duration, abs_tol=1)):
                raise ValueError(f"盘 {pid} 用料缺失或归档统计不符")
            if meta.get("outside") in ("true", "1") or any(o.get("skipped") in ("true", "1") for o in node.findall("object")):
                problems.append(f"盘 {pid} 含越界或跳过的对象")
            warnings = [w.get("msg") or w.get("error_code") or "未分类切片警告" for w in node.findall("warning")]
            if p.get("warning_message"):
                warnings.append(str(p["warning_message"]))
            for msg in dict.fromkeys(warnings):
                (notes if msg == "not_support_traditional_timelapse" else problems).append(f"盘 {pid} {msg}")
            plates.append({"id": pid, "time_s": int(duration), "grams": round(grams, 2),
                           "support": {"true": True, "false": False}.get(meta.get("support_used")),
                           "warnings": list(dict.fromkeys(warnings))})
    except (OSError, BadZipFile, ET.ParseError, ValueError, TypeError, AttributeError,
            KeyError, OverflowError, IndexError, RuntimeError) as exc:
        problems.append(f"无法核验完整切片结果，{exc}")
        plates = []
    return {"eligible": bool(plates) and not problems,
            "time_s": sum(p["time_s"] for p in plates) if plates else None,
            "grams": round(sum(p["grams"] for p in plates), 2) if plates else None,
            "plates": plates, "problems": list(dict.fromkeys(problems)), "notes": list(dict.fromkeys(notes))}


def rank(rows: list[dict], goal: str) -> str | None:
    """Only comparable, verified candidates compete. A tie preserves input order."""
    metric = {"speed": "time_s", "light": "grams"}.get(goal)
    if not metric:
        return None
    valid = [r for r in rows if r.get("eligible") is True and not r.get("problems") and r.get("name")
             and _number(r.get("time_s")) and _number(r.get("grams"))]
    try:
        groups = {tuple(_ids([p["id"] for p in r["plates"]])) for r in valid}
        if len(groups) != 1 or len({r["name"] for r in valid}) != len(valid):
            return None
    except (TypeError, ValueError, KeyError):
        return None
    return min(valid, key=lambda r: r[metric])["name"]
