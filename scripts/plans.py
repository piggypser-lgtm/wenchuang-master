"""Build a reviewable, reproducible slicing request. No slicer is launched here."""
from __future__ import annotations
from pathlib import Path
from hashlib import sha256
import json

from bambu_3mf import inspect_project
from bambu_project import selected_plates, executable_version
from placement import analyze
from profiles import BEDS, Profiles, volume, vector

VERSION = "1.5.0"
SLICE_MASTER_BASE = "0.2.0"
GOALS = ("standard", "speed", "light", "quality", "strength", "support")
KEYS = ("layer_height", "sparse_infill_density", "wall_loops", "enable_support", "support_type")
SUPPORT = {"tree": "tree(auto)", "normal": "normal(auto)"}


def digest(p):
    h = sha256()
    with p.open("rb") as src:
        for chunk in iter(lambda: src.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def changes(settings, goal):
    """Try one explicit adjustment. Keep the original as a candidate."""
    change = {}
    if goal == "light":
        value = float(settings["sparse_infill_density"].rstrip("%"))
        if value > 10:
            change["sparse_infill_density"] = "10%"
    elif goal == "strength":
        if int(settings["wall_loops"]) < 4:
            change["wall_loops"] = "4"
    elif goal in ("quality", "speed"):
        low = max(map(float, vector(settings["min_layer_height"])))
        high = min(map(float, vector(settings["max_layer_height"])))
        h = float(settings["layer_height"])
        target = min(high, 0.24) if goal == "speed" else max(low, 0.12)
        if low <= target <= high and (target > h if goal == "speed" else target < h):
            change["layer_height"] = f"{target:g}"
    elif goal == "support":
        change["enable_support"] = "1"
        change["support_type"] = ("normal(auto)" if settings.get("enable_support") == "1"
                                  and settings.get("support_type") == "tree(auto)" else "tree(auto)")
    return [{"scope": "global", "key": k, "from": settings[k], "to": v}
            for k, v in change.items() if settings.get(k) != v]


def profile_hash(bundle):
    return sha256(json.dumps(bundle, sort_keys=True, allow_nan=False).encode()).hexdigest()


def plate_settings(info, ids):
    """Compact groups of identical object settings. Do not infer a slot from a color."""
    cfg = info["global_settings"]
    objects = {o["id"]:o for o in info["objects"]}
    keys = KEYS + ("outer_wall_speed","sparse_infill_pattern","brim_type","initial_layer_print_height")
    temp = BEDS.get(cfg.get("curr_bed_type"))
    result = []
    for plate in info["plates"]:
        if int(plate["id"]) not in ids:
            continue
        groups = {}
        for oid in plate["object_ids"]:
            obj = objects[oid]
            md = obj["metadata"]
            slot = int(md.get("extruder") or 0)
            active = {k:md.get(k,cfg.get(k)) for k in keys}
            if active["enable_support"]=="0":
                active.pop("support_type")
            data = {"slot":slot or None, "object_settings":active}
            if 1 <= slot <= len(cfg["filament_settings_id"]):
                for name,k in (("type","filament_type"),("color","filament_colour"),
                               ("bed_c",temp),("first_bed_c",temp+"_initial_layer" if temp else None)):
                    values = cfg.get(k)
                    if isinstance(values,list) and len(values)>=slot:
                        data[name] = values[slot-1]
            if any(part.get("attributes",{}).get("subtype","normal_part")!="normal_part" or
                   set(part.get("metadata",{})).intersection(keys + ("extruder",)) for part in obj["parts"]):
                data["check_parts"] = True
            key = json.dumps(data,sort_keys=True)
            groups.setdefault(key,dict(data,objects=[]))["objects"].append(obj["name"])
        result.append({"plate":int(plate["id"]),"name":plate.get("name"),"groups":list(groups.values())})
    return result


def make_plan(request, exe):
    files = [Path(p).resolve(strict=True) for p in request["inputs"]]
    if not files or not all(p.is_file() for p in files):
        raise ValueError("请传入模型文件")
    source = [{"file":str(p), "sha256":digest(p)} for p in files]
    suffix = files[0].suffix.lower()
    goal = request["goal"]
    if goal not in GOALS:
        raise ValueError("未知目标")
    result = {"version":VERSION, "request":request, "inputs":source,
              "bambu":str(exe), "build":executable_version(exe), "kind":suffix[1:]}
    notes = []
    info = None
    if suffix == ".3mf" and len(files) == 1:
        if any(request[k] for k in ("machine","process","filament","bed","support","orient")):
            raise ValueError("已有 3MF 沿用其机型、摆放和配置。修改请先用 prepare 在副本完成。")
        info = inspect_project(files[0])
        if info["file_role"] != "editable_project":
            raise ValueError("需要包含模型、没有旧路径的可编辑拓竹工程。检测到 " + info["file_role"])
        if info["geometry_equivalence_unverified"]:
            raise ValueError("工程含尚不能核验的几何结构，不能自动试切")
        cfg = info["global_settings"]
        plates = selected_plates(request["plates"], info)
        if info["version"] != result["build"]:
            notes.append(f"工程版本 {info['version']} 与本机版本不同，试切后需复核差异。")
        dims = volume(cfg)
        analysis = analyze(files[0], dims)
        result.update(plates=plates, geometry=[p for p in analysis["plates"] if p["id"] in plates],
                      machine=cfg["printer_settings_id"], selected_settings=plate_settings(info,plates),
                      process=cfg["print_settings_id"], filaments=cfg["filament_settings_id"], bed=cfg["curr_bed_type"])
        notes += analysis["warnings"]
        if any(p.get("fits_bed") is False and p["id"] in plates for p in analysis["plates"]):
            notes.append("存在超出打印范围的盘，需复核实际摆放。")
        if goal != "standard" and len(plates) != len(info["plates"]):
            raise ValueError("单盘任务保留其他盘配置，仅支持 standard。局部修改请先 prepare 指定对象。")
        if goal != "standard":
            notes.append("备选调整整份工程的全局工艺，零件自身设置仍可能优先。")
    elif all(p.suffix.lower() == ".stl" for p in files):
        if request["plates"] != "all" or not all(request[k] for k in ("machine","filament","bed")):
            raise ValueError("STL 需要指定 --machine、--filament、--bed，自动摆盘后切全部盘。")
        bundle = Profiles(exe).bundle(request["machine"],request["process"],request["filament"],request["bed"])
        dims = volume(bundle["machine"])
        cfg = {**bundle["machine"], **bundle["process"]}
        orient = request.get("orient") or "auto"
        choices = orient.split(",")
        if len(choices) == 1:
            choices *= len(source)
        if len(choices) != len(source):
            raise ValueError("方向数量与输入 STL 不符")
        for entry, p, choice in zip(source, files, choices):
            geo = analyze(p, dims)
            row = (geo["best"] if choice=="auto" else
                   next((x for x in geo["orientations"] if x["orientation"]==choice),None))
            if not row or not row["fits_bed"]:
                raise ValueError(f"{p.name} 所选方向无效或超出打印范围")
            entry.update(current=geo["current"], chosen=row, triangles=geo["triangles"])
            notes += geo["warnings"]
        risk = [e for e in source if e["chosen"]["needs_support"]]
        how = request["support"] or "auto"
        if how == "auto":
            if risk:
                how = "normal" if any(e["chosen"]["bridge_pct"] >= 5 for e in risk) else "tree"
            else:
                how = "off"
        if how not in ("off", *SUPPORT):
            raise ValueError("无效支撑类型")
        cfg["enable_support"] = "0" if how == "off" else "1"
        if how != "off":
            cfg["support_type"] = SUPPORT[how]
        if risk:
            notes.append("检查支撑拆除空间和精细部位。悬空面判定是估算，请核对预览。")
        if len(files)>1:
            notes.append("多个 STL 作为独立零件自动排版，共用一种耗材和支撑配置，不保留装配坐标。")
        result.update(machine=request["machine"], process=bundle["process"]["name"],
                      bed=request["bed"],filaments=[request["filament"]],profile_sha256=profile_hash(bundle),
                      plates="auto")
    else:
        raise ValueError("请传入一份可编辑拓竹 3MF 或一组独立 STL。")
    from detail import plan_detail
    local = plan_detail(result,cfg,info,notes)
    edits = [local] if local else changes(cfg,goal)
    if not edits and goal!="standard":
        notes.append("当前工艺已达到候选参数范围，仅试切原方案。")
    result.update(bed_mm=dims, base={k:cfg[k] for k in KEYS if k in cfg},
                  alternate=edits, notes=list(dict.fromkeys(notes)))
    return result
