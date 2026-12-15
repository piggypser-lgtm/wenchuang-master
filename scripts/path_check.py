"""Corroborate local choices with unchanged toolpaths from Bambu Studio."""
from __future__ import annotations

from collections import Counter
from math import atan2, degrees, isfinite
import re
from zipfile import ZipFile


def outer_starts(lines, label):
    """Sample the first outer-wall extrusion per Z, skipping support-only layers.

    Studio writes relative E and absolute XY by default. Track modal XY moves,
    including travels and arcs. Never infer a wall start from its end point.
    """
    x = y = z = None
    absolute, relative_e = True, False
    on_target = wall = False
    starts = {}
    marker = str(label).encode("ascii")
    for raw in lines:
        line = raw.strip()
        if line.startswith(b"; Z_HEIGHT:"):
            z = round(float(line.split(b":",1)[1]),6)
            on_target = wall = False
        elif line.startswith(b"; OBJECT_ID:"):
            on_target = line.split(b":",1)[1].strip() == marker
            wall = False
        elif line.startswith(b"; FEATURE:"):
            wall = on_target and line == b"; FEATURE: Outer wall"
        elif line.startswith((b"G0 ",b"G1 ",b"G2 ",b"G3 ",b"G92 ")):
            if not absolute:
                x = y = None
                continue
            code = line.partition(b";")[0]
            values = {k:float(v) for k,v in re.findall(rb"\b([XYE])([-+]?[0-9.]+)",code)}
            if (z and z > 0 and wall and z not in starts and (b"X" in values or b"Y" in values)
                    and not code.startswith(b"G92 ") and values.get(b"E",0)>0):
                if not relative_e or x is None or y is None or not all(map(isfinite,(x,y,z))):
                    raise ValueError("无法核实外墙起点，请核对当前版本的坐标及挤出模式")
                starts[z] = (x,y)
            x, y = values.get(b"X",x), values.get(b"Y",y)
        elif line.split(b" ",1)[0] in (b"G90",b"G91",b"M82",b"M83"):
            if line.startswith(b"G"):
                absolute = line.startswith(b"G90")
            else:
                relative_e = line.startswith(b"M83")
    if not starts:
        raise ValueError("未在切片路径中找到目标对象的外墙起点，请复核对象、墙数和 G-code 标记")
    return starts


def measure(starts, changes):
    heights = sorted(starts)
    result = {"plate":changes["target"]["plate"],"outer_wall_layers":len(starts)}
    if "layers" in changes:
        layer = changes["layers"]
        pairs = [(z,round(z-prev,6)) for prev,z in zip([0.]+heights,heights)]
        if abs(heights[0] - layer["initial_height"]) > .001:
            raise ValueError("无法核对目标对象首层，请检查筏层、悬空和起始高度")
        result["bands"] = []
        for lo,hi,step in layer["bands"]:
            # Support-only Z values have no model extrusion. Ignore the fixed
            # first layer, and use the midpoint to group steps at a boundary.
            within = [d for z,d in pairs[1:] if lo <= z-d/2 < hi]
            matches = sum(abs(d-step)<=.001 for d in within)
            if not matches or any(abs(d-step)>.001 for d in within[1:-1]):
                raise ValueError(f"在 {lo:g} 至 {hi:g} 毫米区间未能验证 {step:g} 毫米外墙层距，请复核曲线")
            result["bands"].append(dict(from_mm=lo,to_mm=hi,step_mm=step,matched=matches,sampled=len(within)))
        result["common_steps_mm"] = [[k,v] for k,v in Counter(d for z,d in pairs).most_common(5)]
    if "seam" in changes:
        seam = changes["seam"]
        result["painted_faces"] = seam["painted_faces"]
        # Non-first plate coordinates use a project-space offset. Don't mix
        # them with the plate-local XY of a path or guess the transform.
        if result["plate"] == 1:
            cx,cy = seam["center_xy"]
            angles = [degrees(atan2(y-cy,x-cx)) for x,y in starts.values()]
            result["rear"] = sum(y>cy for x,y in starts.values())
            result["right_rear"] = sum(y>cy and x>cx for x,y in starts.values())
            if seam["mode"] == "paint":
                offsets = [abs((a-seam["angle"]+180)%360-180) for a in angles]
                result["inside_sector"] = sum(d<=seam["width"]/2 for d in offsets)
                result["median_offset_deg"] = round(sorted(offsets)[len(offsets)//2],2)
                if not result["inside_sector"]:
                    raise ValueError("未检出落在绘制扇区内的首个外墙起点，请核对方向、面宽和其他轮廓")
            elif not result["rear"]:
                raise ValueError("未检出位于后半侧的首个外墙起点，请核对模型朝向和其他轮廓")
        else:
            result["direction_review_needed"] = True
    return result


def check_paths(archive, changes):
    target = changes["target"]
    with ZipFile(archive) as package, package.open(f"Metadata/plate_{target['plate']}.gcode") as g:
        return measure(outer_starts(g,target["label_id"]), changes)
