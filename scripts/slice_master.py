"""文创大师 · 内置切片大师。所有操作均不连接打印机。"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import subprocess
import sys
import zipfile
import xml.etree.ElementTree as ET

from bambu_project import executable_version, write_json, writable_destination
from profiles import BEDS, Profiles, locate
try:
    from plans import VERSION, SLICE_MASTER_BASE, GOALS, make_plan, digest
    from trials import stage, trial, deliver
except ModuleNotFoundError as exc:
    if exc.name != "numpy" or __name__ != "__main__":
        raise
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps({"status":"stopped", "error":"当前 Python 环境缺少 NumPy。请在同一环境安装 NumPy 后重试。",
                      "python":sys.executable, "print_sent":False},ensure_ascii=False))
    sys.exit(2)


GUIDE = Path(__file__).resolve().parents[1] / "references" / "printing-sources.md"


def review_checks(plan):
    """Surface local design checks in the UI without changing the approved plan."""
    stl = plan["kind"] == "stl"
    goal = plan["request"]["goal"]
    topics = ["STL 摆放" if stl else "已有工程"]
    if stl:
        topics.append("材料与板材")
    objects = (group["object_settings"] for plate in plan.get("selected_settings", [])
               for group in plate["groups"])
    if (goal in ("support", "strength") or plan["base"].get("enable_support") == "1"
            or any(item.get("chosen", {}).get("needs_support") for item in plan["inputs"])
            or any(obj.get("enable_support") == "1" for obj in objects)):
        topics.append("支撑和配合")
    if goal == "strength":
        topics.append("强度")
    if plan["alternate"]:
        topics.append("参数与试切")
        if plan["alternate"][0].get("scope") == "detail":
            topics.append("可变层高与接缝")
    try:
        sections = {}
        for block in GUIDE.read_text(encoding="utf8").split("\n### ")[1:]:
            title, _, body = block.partition("\n")
            sections[title.strip()] = body.strip().partition("\n")[0]
        if all(sections.get(t) for t in topics):
            return {t: sections[t] for t in topics}
    except (OSError, UnicodeError):
        pass
    return {"待核对": "本地切片参考库缺失或不完整，请核对安装包。"}


def concise(data):
    """Retain the full machine-readable evidence on disk."""
    if "layout" in data:
        summary = {k:v for k,v in data.items() if k not in ("changes", "projects")}
        summary["projects"] = [{k:v for k,v in project.items() if k != "settings"}
                               for project in data["projects"]]
        return summary
    if "comparison" in data:
        rows=[]
        for row in data["rows"]:
            card={k:row[k] for k in ("name","time_s","grams","eligible","vs_base","cli_seconds","observed") if k in row}
            card["problems"]=row["problems"][:4]
            card["problem_count"]=len(row["problems"])
            card["notes"]=list(dict.fromkeys(n for n in row.get("notes",[]) if "已核对" not in n))[:4]
            rows.append(card)
        return dict(data, rows=rows)
    if "plan" in data:
        summary={k:v for k,v in data.items() if k not in ("request","inputs","profile_sha256","geometry")}
        summary["goal"]=data["request"]["goal"]
        summary["review_checks"]=review_checks(data)
        if data["kind"]=="stl":
            summary["parts"]=[{"name":Path(p["file"]).name,**p["chosen"]} for p in data["inputs"][:8]]
            for part, item in zip(summary["parts"], data["inputs"]):
                if item["current"]["bridge_pct"] != part["bridge_pct"]:
                    part["original_bridge_pct"] = item["current"]["bridge_pct"]
            summary["part_count"]=len(data["inputs"])
        else:
            summary["geometry"]=data["geometry"][:12]
            summary["global_defaults"]=summary.pop("base")
            summary["selected_settings"]=data["selected_settings"][:8]
        return summary
    return data


def parser():
    main = argparse.ArgumentParser(description=__doc__)
    cmds = main.add_subparsers(dest="action",required=True)
    for name,title in (("doctor","检测本机拓竹和运行环境"),("profiles","搜索系统预设"),
                       ("plan","只分析，生成待确认的方案"),("stage","按确认方案生成可编辑工程，等待摆盘和参数验收"),
                       ("trial","按已验收的 layout.json 后台试切并比较"),
                       ("deliver","从已核验的候选提取工程和各盘路径")):
        p=cmds.add_parser(name,help=title,description=title)
        if name!="deliver":
            p.add_argument("--bambu",type=Path,help="Bambu Studio 可执行文件")
        if name=="profiles":
            p.add_argument("kind",choices=["machine","process","filament"])
            p.add_argument("--search",default="")
            p.add_argument("--limit",type=int,default=20)
        if name=="plan":
            p.add_argument("inputs",nargs="+",type=Path)
            p.add_argument("--machine",help="STL 机型和喷嘴预设完整名称")
            p.add_argument("--process",help="STL 工艺预设，默认使用机型推荐工艺")
            p.add_argument("--filament",help="STL 耗材预设")
            p.add_argument("--bed",choices=BEDS)
            p.add_argument("--orient",help="STL 方向 auto/original/flip/x90/x-90/y90/y-90，多件用逗号分隔")
            p.add_argument("--support",choices=["auto","normal","tree","off"])
            p.add_argument("--goal",choices=GOALS,default="standard")
            p.add_argument("--object-id",type=int,help="局部方案的 3MF 对象编号，不是分盘编号")
            p.add_argument("--layer-band",action="append",metavar="FROM:TO:STEP",
                           help="模型底部起始和终止高度、分段层高，单位毫米，可重复，如 90:117:0.12")
            p.add_argument("--seam",choices=["back","paint"],help="整件接缝靠后或按方向绘制局部接缝")
            p.add_argument("--seam-angle",type=float,help="俯视打印板，右方 0 度，后方 90 度")
            p.add_argument("--seam-width",type=float,help="绘制范围的总角宽，默认 6 度")
            p.add_argument("--plates",default="all",help="all 或原工程一个盘号")
            p.add_argument("--out",required=True,type=Path,help="新方案 JSON 文件")
        if name in ("stage","trial","deliver"):
            p.add_argument("input",type=Path,help={"stage":"plan.json","trial":"layout.json","deliver":"comparison.json"}[name])
            p.add_argument("--accepted",required=True,help="已确认文件的 SHA-256")
            p.add_argument("--out",required=True,type=Path,help="新目录")
        if name in ("stage","trial"):
            p.add_argument("--timeout",type=int,default=600)
        if name=="deliver":
            p.add_argument("--choice",choices=["base","alternative"],required=True)
    return main


def main(args):
    if args.action=="deliver":
        return deliver(args.input,args.accepted,args.choice,args.out)
    exe = locate(args.bambu)
    if args.action=="doctor":
        import numpy
        profiles = Profiles(exe)
        return {"version":VERSION,"slice_master_base":SLICE_MASTER_BASE,
                "bambu":str(exe),"build":executable_version(exe),
                "python":sys.version.split()[0],"numpy":numpy.__version__,"print_send":False,
                "profiles":{k:len(profiles.index(k)) for k in ("machine","filament","process")}}
    if args.action=="profiles":
        lib = Profiles(exe)
        names = sorted(k for k in lib.index(args.kind) if args.search.casefold() in k.casefold())
        return {"count":len(names),"names":names[:max(1,min(args.limit,100))]}
    if args.action=="stage":
        return stage(args.input,args.accepted,args.out,exe,args.timeout)
    if args.action=="trial":
        return trial(args.input,args.accepted,args.out,exe,args.timeout)
    request = {k:v for k,v in vars(args).items() if k not in ("out","bambu","action","inputs")}
    request["inputs"] = [str(p.resolve(strict=True)) for p in args.inputs]
    plan = make_plan(request,exe)
    out = writable_destination(args.out)
    write_json(out,plan)
    return dict(plan,plan=str(out),plan_sha256=digest(out),status="pending_confirmation")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        result=main(parser().parse_args())
        print(json.dumps(concise(result),ensure_ascii=False,allow_nan=False))
        sys.exit(3 if result.get("status")=="review_required" else 0)
    except (ValueError,OSError,KeyError,IndexError,TypeError,OverflowError,zipfile.BadZipFile,
            subprocess.TimeoutExpired,ET.ParseError) as exc:
        print(json.dumps({"status":"stopped","error":str(exc),"print_sent":False},ensure_ascii=False))
        sys.exit(2)
