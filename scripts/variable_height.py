"""Build Bambu's object-local Z profile on a fresh, editable project copy."""
from __future__ import annotations

import math
from pathlib import Path
import re

import numpy as np

import bambu_3mf as bm
import placement

PROFILE = "Metadata/layer_heights_profile.txt"


def _number(value):
    try:
        v = float(value)
    except (OverflowError, TypeError, ValueError) as exc:
        raise ValueError("层高和区间必须以毫米表示。") from exc
    if isinstance(value, bool) or not math.isfinite(v) or v < 0:
        raise ValueError("层高和分段高度必须是有限的非负数。")
    return round(v, 6)  # Native 3MF stores these values with six decimal places.


def plan_layers(height_mm, bands, default_height, initial_height):
    """Validate the requested bands even before an STL has a native object ID."""
    top, base, first = map(_number, (height_mm, default_height, initial_height))
    if not 0 < first < top or not base:
        raise ValueError("请核对首层、普通层高和模型高度。")
    if not isinstance(bands, (list, tuple)) or not bands:
        raise ValueError("请指定至少一个高度区间。")
    normalized = []
    for band in bands:
        if not isinstance(band, (list, tuple)) or len(band) != 3:
            raise ValueError("每段需指定起始高度、结束高度和层高。")
        lo, hi, h = map(_number, band)
        if abs(hi - top) <= 0.001:
            hi = top
        if not h or h == base or not lo < hi <= top:
            raise ValueError("请核对分段范围和层高，不能超出模型或与普通层高相同。")
        if hi - max(first, lo) < h - 1e-7:
            raise ValueError("保留首层后，区间不足一层。")
        normalized.append([lo, hi, h])
    normalized.sort()
    if any(b[0] < a[1] for a, b in zip(normalized, normalized[1:])):
        raise ValueError("可变层高的区间不能重叠。")

    # Bambu's layer_height_profile_from_ranges uses two coincident Z values
    # for a step. A gap at a boundary would instead interpolate the thickness.
    profile = [[0.0, first], [first, first]]

    def extend_to(z, h):
        if z > profile[-1][0]:
            if profile[-1][1] == h:
                profile[-1][0] = z
            else:
                profile.extend([[profile[-1][0], h], [z, h]])

    for lo, hi, h in normalized:
        extend_to(lo, base)
        extend_to(hi, h)
    extend_to(top, base)
    if len(profile) < 3:  # Bambu's importer discards profiles with only two points.
        raise ValueError("此方案为全程固定层高，请直接调整普通层高。")
    return dict(height_mm=top, bands=normalized, default_height=base, initial_height=first,
                profile=profile)


def _check_existing(data, index, count):
    seen = set()
    for line in data.splitlines():
        match = re.fullmatch(rb"object_id=([1-9][0-9]*)\|([0-9.;]+)", line)
        if not match:
            raise ValueError("无法识别工程已有的层高曲线。")
        other = int(match[1])
        if other == index:
            raise ValueError("目标对象已有可变层高，请先确认如何处理原曲线。")
        values = list(map(_number, match[2].split(b";")))
        z, h = values[::2], values[1::2]
        if (other > count or other in seen or len(z) < 3 or len(z) != len(h)
                or z[0] != 0 or z[-1] <= 0 or z != sorted(z) or not all(h)):
            raise ValueError("原工程的曲线或对象编号异常。")
        seen.add(other)


def _edit(source, output, object_id, bands, default_height):
    path, infos, blobs, cfg = bm._load(source)
    bm._require_version(blobs, cfg)
    if (not bm._supported_parameter_layout(cfg) or bm.PREVIEW_MARKER in blobs
            or any(k.lower().endswith((".gcode", ".bgcode")) for k in blobs)):
        raise ValueError("需要受支持的未切片拓竹工程。")
    if any(k in blobs for k in ("Metadata/layer_config_ranges.xml", "Metadata/custom_gcode_per_layer.xml")):
        raise ValueError("原工程含分层配置或按层指令，请先核对冲突。")

    oid = str(object_id)
    model = bm._xml(blobs[bm.MODEL])
    build = model.findall(bm.C + "build")
    if len(build) != 1 or any(item.tag != bm.C + "item" for item in build[0]):
        raise ValueError("无法确定模型的构建顺序。")
    ids = [item.get("objectid") for item in build[0]]
    if not re.fullmatch(r"[1-9]\d*", oid) or ids.count(oid) != 1:
        raise ValueError("请指定单实例的目标对象。")
    # bbs_3mf.cpp::_create_object_instance assigns model indices on first
    # appearance in <build>. Profile IDs are one-based, unlike object IDs.
    order = list(dict.fromkeys(ids))
    index = order.index(oid) + 1
    previous = blobs.get(PROFILE, b"")
    _check_existing(previous, index, len(order))

    settings = bm._xml(blobs[bm.SETTINGS])
    obj = settings.find(f"object[@id='{oid}']")
    if obj is None:
        raise ValueError("工程缺失目标对象的配置。")
    md = bm._metadata(obj)
    if str(md.get("raft_layers", cfg.get("raft_layers", "0"))) != "0":
        raise ValueError("带筏层的工程需要单独核对首层。")
    if any("layer_height" in bm._metadata(p) for p in obj.findall("part")):
        raise ValueError("目标部件已有单独层高，需先核对。")
    if _number(default_height) != _number(md.get("layer_height", cfg.get("layer_height"))):
        raise ValueError("对象的实际层高与方案不符。")

    # Reuse placement's mesh, transform, instance and plate checks. Use the
    # object's own extent in bed coordinates, not the containing plate height.
    capture = {}
    placement._project(path, np.full(3, np.inf), capture)
    zs = [data[3][:, 2] for key, data in capture.items() if key[1] == oid]
    if not zs:
        raise ValueError("无法核对目标对象的高度。")
    height = max(float(z.max()) for z in zs) - min(float(z.min()) for z in zs)
    first = md.get("initial_layer_print_height", cfg.get("initial_layer_print_height"))
    result = plan_layers(height, bands, default_height, first)
    result["profile_index"] = index

    if output is not None:
        dest = Path(output)
        if (dest.suffix.lower() != ".3mf" or dest.name.lower().endswith((".gcode.3mf", ".bgcode.3mf"))
                or dest.is_symlink()):
            raise ValueError("请指定新的可编辑 3MF 文件。")
        values = ";".join(f"{v:.6f}" for point in result["profile"] for v in point)
        if previous and not previous.endswith(b"\n"):
            previous += b"\n"
        data = previous + f"object_id={index}|{values}\n".encode("ascii")
        bm._write_copy(path, dest, infos, blobs, {PROFILE: data})
    return result


def inspect_layers(source, object_id, bands, default_height):
    return _edit(source, None, object_id, bands, default_height)


def apply_layers(source: Path, output: Path, object_id: int, bands: list[list[float]],
                 default_height: float) -> dict:
    return _edit(source, output, object_id, bands, default_height)
