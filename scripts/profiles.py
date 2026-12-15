"""Resolve locally installed Bambu system profiles without editing them."""
from __future__ import annotations
from pathlib import Path
import os
import json
from functools import lru_cache
from bambu_project import resolve_executable

META = set("name type from setting_id base_id inherits include instantiation description renamed_from is_custom_defined version".split())
BEDS = {"Textured PEI Plate": "textured_plate_temp", "Engineering Plate": "eng_plate_temp",
        "Hot Plate": "hot_plate_temp", "Cool Plate": "cool_plate_temp",
        "Supertack Plate": "supertack_plate_temp"}


def locate(path=None):
    if path or os.environ.get("BAMBU_STUDIO_EXE"):
        return resolve_executable(Path(path or os.environ["BAMBU_STUDIO_EXE"]))
    # Only look in designated installation locations, never next to an input file.
    roots = [Path(os.environ[k]) / "Bambu Studio" for k in ("ProgramFiles","ProgramW6432")
             if os.environ.get(k) and Path(os.environ[k]).is_absolute()]
    if os.name == "nt":
        data_drive = Path("D:" + os.sep)
        roots.extend(data_drive / d for d in ("应用/Bambu Studio", "tools/BambuStudio", "Bambu Studio"))
    choices = {p.resolve() for d in roots if (p := d / "bambu-studio.exe").is_file()}
    if len(choices) != 1:
        raise ValueError("请通过 --bambu 指定本机 Bambu Studio 的可执行文件。")
    return resolve_executable(choices.pop())


def volume(cfg):
    xs, ys = zip(*(map(float, s.split("x")) for s in cfg["printable_area"]))
    return [max(xs)-min(xs), max(ys)-min(ys), float(cfg["printable_height"])]


def vector(value):
    return value if isinstance(value, list) else [value]


class Profiles:
    def __init__(self, exe):
        self.root = Path(exe).parent / "resources" / "profiles" / "BBL"
        if not self.root.is_dir():
            raise ValueError("缺少安装目录中的 BBL 预设。")

    @lru_cache(maxsize=3)
    def index(self, kind):
        if kind not in ("machine", "filament", "process"):
            raise ValueError("未知的预设类型")
        result = {}
        for p in (self.root / kind).rglob("*.json"):
            result.setdefault(p.stem, []).append(p)
        return result

    @lru_cache(maxsize=512)
    def raw(self, kind, name):
        files = self.index(kind).get(name, [])
        if len(files) != 1:
            raise ValueError(f"本机 {kind} 预设缺失或重名，请核对 {name}")
        data = json.loads(files[0].read_text(encoding="utf-8-sig"))
        if data.get("name",name) != name:
            raise ValueError(f"预设内容与文件名不符 {name}")
        return data

    def resolve(self, kind, name, chain=()):
        if name in chain or len(chain) >= 25:
            raise ValueError(f"预设继承异常 {name}")
        item = self.raw(kind, name)
        out = {}
        base = item.get("inherits")
        for parent in ([base] if base else []) + (item.get("include") or []):
            out.update(self.resolve(kind, parent, chain + (name,)))
        out.update({k:v for k,v in item.items() if k not in META})
        return out

    def bundle(self, machine, process, filament, bed):
        mc = self.resolve("machine", machine)
        process = process or mc["default_print_profile"]
        configs = {}
        for kind, name in [("machine", machine), ("process", process), ("filament", filament)]:
            raw = self.raw(kind, name)
            cfg = self.resolve(kind, name)
            if str(raw.get("instantiation","")).lower() != "true":
                raise ValueError(f"请选择具体预设 {name}")
            if cfg.get("compatible_printers") and machine not in cfg["compatible_printers"]:
                raise ValueError(f"{name} 不适用于 {machine}")
            configs[kind] = dict(cfg, name=name, type=kind, inherits="", version=raw.get("version",""))
            configs[kind]["from"] = "system"
        f = configs["filament"]
        temp = vector(f.get(BEDS[bed],0))
        if not temp or min(float(x) for x in temp) <= 0:
            raise ValueError(f"{filament} 未配置所选热床的有效温度")
        return configs
