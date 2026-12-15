"""Object-scoped alternatives for the regular plan, trial and delivery path."""
from __future__ import annotations

import math
from pathlib import Path

from bambu_3mf import inspect_project
from profiles import vector


def _bands(specs):
    result = []
    for spec in specs:
        if not isinstance(spec, str) or spec.count(":") != 2:
            raise ValueError("每段层高用 起点:终点:层高 表示，单位毫米")
        try:
            low, high, step = map(float, spec.split(":"))
        except ValueError as exc:
            raise ValueError("层高区间必须使用毫米数值") from exc
        if not all(map(math.isfinite, (low, high, step))) or not 0 <= low < high or step <= 0:
            raise ValueError("层高区间和层高数值无效")
        result.append([low, high, step])
    result.sort()
    if any(a[1] > b[0] for a,b in zip(result, result[1:])):
        raise ValueError("不同层高区间不能重叠")
    return result


def _seam(request):
    mode = request.get("seam")
    angle, width = request.get("seam_angle"), request.get("seam_width")
    if mode == "paint":
        width = 6.0 if width is None else width
        if angle is None or not 0 <= angle < 360 or not 0 < width <= 180:
            raise ValueError("绘制接缝需指定 --seam-angle，方向为 0 至小于 360 度，总宽大于 0 且不超过 180 度")
        return dict(mode=mode, angle=angle, width=width)
    if mode not in ("back", None) or angle is not None or width is not None:
        raise ValueError("只有 --seam paint 可以指定角度和总宽")
    return {"mode":mode} if mode else None


def _target(info, plates, oid):
    options = [(int(p["id"]), i) for p in info["plates"] if int(p["id"]) in plates
               for i in p["instances"] if oid is None or i["object_id"] == str(oid)]
    if len(options) != 1:
        raise ValueError("请用 --object-id 在选定的盘中指定一个独立对象，目标只能有一个实例")
    pid, instance = options[0]
    obj = next((o for o in info["objects"] if o["id"] == instance["object_id"]), None)
    if obj is None or len(obj["instances"]) != 1:
        raise ValueError("无法唯一定位目标对象或存在共享实例")
    label = instance.get("identify_id")
    if not label or not label.isdecimal() or sum(
            i.get("identify_id")==label for p in info["plates"] if int(p["id"])==pid
            for i in p["instances"]) != 1:
        raise ValueError("缺少可唯一核对打印路径的实例标识")
    return dict(plate=pid, object_id=int(obj["id"]), name=obj["name"], label_id=int(label)), obj


def _limits(cfg, bands, default):
    low = [float(n) for n in vector(cfg["min_layer_height"])]
    high = [float(n) for n in vector(cfg["max_layer_height"])]
    if not low or not high or not all(math.isfinite(n) and n>0 for n in low+high):
        raise ValueError("喷嘴预设未提供有效层高范围")
    start, end = max(low), min(high)
    if any(not start <= v <= end for v in [default,float(cfg["initial_layer_print_height"])]+[b[2] for b in bands]):
        raise ValueError(f"层高超出预设允许范围 {start:g} 至 {end:g} 毫米")
    return [start, end]


def plan_detail(plan, cfg, info, notes):
    req = plan["request"]
    bands, seam = _bands(req.get("layer_band") or []), _seam(req)
    oid = req.get("object_id")
    if not bands and not seam:
        if oid is not None:
            raise ValueError("--object-id 需要配合 --layer-band 或 --seam")
        return None
    if req["goal"] != "standard":
        raise ValueError("局部方案与原版对照，请保留 standard，其他全局目标请单独试切")
    if str(cfg.get("spiral_mode","0")) not in ("0","False"):
        raise ValueError("螺旋花瓶模式不适用此局部方案")
    source = Path(plan["inputs"][0]["file"])
    edit = {"scope":"detail"}
    if info is not None:
        if not info["supported_for_mutation"]:
            raise ValueError("请提供可安全修改的原始拓竹工程")
        target, obj = _target(info, plan["plates"], oid)
        edit["target"] = target
        oid = target["object_id"]
        if bands and len(plan["plates"]) != len(info["plates"]):
            raise ValueError("多盘工程写入层高曲线后需核对整份工程的对象顺序，请用 --plates all 并指定 --object-id")
        md = obj["metadata"]
    else:
        if oid is not None or len(plan["inputs"]) != 1:
            raise ValueError("局部调整请传单个 STL，不指定编号。多个零件请先排为可编辑 3MF")
        edit["target"] = {"name":source.name, "placement":"auto"}
        md = {}
    if bands:
        from variable_height import inspect_layers, plan_layers
        default = float(md.get("layer_height",cfg["layer_height"]))
        edit["height_limits_mm"] = _limits(cfg,bands,default)
        if info is not None:
            edit["layers"] = inspect_layers(source,oid,bands,default)
        else:
            height = plan["inputs"][0]["chosen"]["size_mm"][2]
            edit["layers"] = plan_layers(height,bands,default,float(cfg["initial_layer_print_height"]))
        if not edit["height_limits_mm"][0] <= edit["layers"]["initial_height"] <= edit["height_limits_mm"][1]:
            raise ValueError("首层超出喷嘴允许的层高范围")
        notes.append("层高区间从摆好后的模型底部量起，影响该对象同高度的整层。首层沿用原设置，交界处以实际路径为准。")
    if seam:
        if info is not None:
            from paint_seam import inspect_seam
            edit["seam"] = inspect_seam(source,oid,seam)
        else:
            edit["seam"] = seam
            notes.append("STL 排盘时可能绕竖轴旋转。方向相对最终打印板，若要固定模型正反面请先提供摆好的工程。")
        notes.append("俯视打印板，右方为 0°，后方为 90°。核对模型朝向及预览，接缝偏好不能保证每条轮廓都落在指定区域。")
    return edit


def apply_detail(source, output, edit):
    """Apply the reviewed alternative to a copy, after any STL arrangement."""
    info = inspect_project(source)
    expected = edit["target"]
    stl = expected.get("placement") == "auto"
    plates = [int(p["id"]) for p in info["plates"]]
    target, obj = _target(info, plates, expected.get("object_id"))
    if not stl and expected != target:
        raise ValueError("目标对象或分盘已变化，请重新确认")
    oid = target["object_id"]
    result = {"target":target}
    if "layers" in edit:
        from variable_height import apply_layers
        layer = edit["layers"]
        cfg = info["global_settings"]
        default = float(obj["metadata"].get("layer_height",cfg["layer_height"]))
        limits = _limits(cfg,layer["bands"],default)
        if default != layer["default_height"] or limits != edit["height_limits_mm"]:
            raise ValueError("层高或喷嘴预设与确认值不一致")
        tmp = output.with_name("variable.3mf") if "seam" in edit else output
        actual = apply_layers(source,tmp,oid,layer["bands"],default)
        if ((not stl and actual != layer) or abs(actual["height_mm"]-layer["height_mm"]) > .001
                or actual["initial_height"] != layer["initial_height"]):
            raise ValueError("排盘后模型或曲线与确认的方案不一致")
        source = tmp
        result["layers"] = actual
    if "seam" in edit:
        from paint_seam import apply_seam
        seam = edit["seam"]
        spec = {k:seam[k] for k in ("mode","angle","width") if k in seam}
        actual = apply_seam(source,output,oid,spec)
        if not stl and actual != seam:
            raise ValueError("接缝选择与确认的方案不一致")
        result["seam"] = actual
    return result
