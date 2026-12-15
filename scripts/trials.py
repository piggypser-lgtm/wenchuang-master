"""Execute a fixed plan on copies. Compare only matching, validated estimates."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
import json
import subprocess
import zipfile
import time

from bambu_3mf import inspect_project, prepare_project
from bambu_project import run_slice, selected_plates, writable_destination, write_json
from plans import digest, make_plan, profile_hash, plate_settings
from profiles import Profiles
from editable import copy_arranged
from scoring import rank, summarize
from stl_import import bootstrap, empty_native_crash


def _checked_slice(args):
    run = args.run_dir
    state, code = run_slice(args)
    if (code == 4 and state.get("status") == "process_failed"
            and empty_native_crash(state.get("exit_code"),run/"output",[run/"stdout.log",run/"stderr.log"])):
        # First process has exited. Keep its manifest and never reuse a run directory.
        time.sleep(1)
        run = run/"retry"
        state, code = run_slice(SimpleNamespace(**{**vars(args),"run_dir":run}))
    return state, code, run


def read_approved(path, accepted):
    from hashlib import sha256
    data = path.read_bytes()
    if sha256(data).hexdigest() != accepted.lower():
        raise ValueError("文件与确认的 SHA-256 不一致，请重新核对。")
    approved = json.loads(data)
    if not isinstance(approved, dict):
        raise ValueError("请提供当前步骤生成的 JSON 记录。")
    return approved


def _sources(plan, folder):
    for i, item in enumerate(plan["inputs"],1):
        src = Path(item["file"])
        dest = folder / ("base.3mf" if plan["kind"] == "3mf" else f"input_{i:03d}{src.suffix.lower()}")
        dest.write_bytes(src.read_bytes())
        if digest(dest) != item["sha256"]:
            raise ValueError("输入已变化，请重新生成方案。")
        yield dest, item.get("chosen",{}).get("orientation","original")


def _baseline(plan, exe, folder, timeout):
    inputs = list(_sources(plan, folder))
    if plan["kind"] == "3mf":
        return inputs[0][0], plan["plates"]
    bundle = Profiles(exe).bundle(plan["machine"],plan["process"],plan["filaments"][0],plan["bed"])
    if profile_hash(bundle) != plan["profile_sha256"]:
        raise ValueError("本机预设已变化")
    bundle["process"].update(plan["base"])
    source = bootstrap(exe, inputs, bundle, plan["bed"], folder/"import",timeout)
    base = folder/"base.3mf"
    info = copy_arranged(source,base)
    expected = {"printer_settings_id":plan["machine"],"filament_settings_id":plan["filaments"],
                "print_settings_id":plan["process"],"curr_bed_type":plan["bed"], **plan["base"]}
    for k,v in expected.items():
        if info["global_settings"].get(k) != v:
            raise ValueError(f"排版后的 {k} 与预期不符，请检查导入结果。")
    objects = {o["name"].replace(chr(92),"/").split("/")[-1]:o for o in info["objects"]}
    ids = sorted(oid for p in info["plates"] for oid in p["object_ids"])
    if len(objects)!=len(inputs) or sorted(o["id"] for o in info["objects"])!=ids:
        raise ValueError("自动摆盘后的对象数量、名称或实例不一致。")
    for i,item in enumerate(plan["inputs"],1):
        obj = objects.get(f"part_{i:03d}.stl")
        if not obj or sum(c["mesh"]["triangles"] for c in obj["geometry"]) != item["triangles"]:
            raise ValueError(f"导入后第 {i} 件网格数量发生变化，需复核。")
    return base, selected_plates("all",info)


def _confirmed_plan(path, accepted, exe, timeout):
    plan = read_approved(path,accepted)
    if make_plan(plan["request"],exe) != plan:
        raise ValueError("模型、预设、程序或方案已改变，请重新生成计划。")
    if not 1 <= timeout <= 3600:
        raise ValueError("超时需在 1 至 3600 秒之间")
    return plan


def stage(path, accepted, folder, exe, timeout):
    """Export real, unsliced candidates and stop before calculating toolpaths."""
    plan = _confirmed_plan(path, accepted, exe, timeout)
    folder = writable_destination(folder)
    folder.mkdir(parents=True,exist_ok=False)
    snapshot = folder / "plan.json"
    snapshot.write_bytes(path.read_bytes())
    if digest(snapshot) != accepted.lower():
        raise ValueError("方案在复制时发生变化。")
    base, ids = _baseline(plan,exe,folder,timeout)
    projects = [base]
    edits = plan["alternate"]
    changes = None
    if edits:
        alt = folder / "alternative.3mf"
        if edits[0]["scope"] == "detail":
            from detail import apply_detail
            changes = apply_detail(base, alt, edits[0])
        else:
            changes = prepare_project(base, alt, edits)
        projects.append(alt)

    candidates = []
    for project in projects:
        info = inspect_project(project)
        if (info["file_role"] != "editable_project" or info["gcode"] or info["geometry_equivalence_unverified"]
                or selected_plates(plan["request"]["plates"],info) != ids):
            raise ValueError("工程类型或盘号与计划不符，请重新核对。")
        candidates.append({"name":project.stem, "file":project.name, "sha256":info["sha256"],
                           "settings":plate_settings(info,ids)})
    layout = {"status":"pending_layout_confirmation", "plan_sha256":accepted.lower(),
              "plate_ids":ids, "projects":candidates, "changes":changes, "print_sent":False,
              "import_retry":(folder/"import"/"first-exit.json").is_file()}
    output = folder / "layout.json"
    write_json(output, layout)
    return dict(layout, layout=str(output), layout_sha256=digest(output))


def trial(path, accepted, folder, exe, timeout):
    """Only slice previously reviewed bytes. Never rearrange or regenerate a candidate here."""
    layout = read_approved(path,accepted)
    if layout.get("status") != "pending_layout_confirmation":
        raise ValueError("请先用 stage 生成工程，验收摆盘与参数后向 trial 提供 layout.json。")
    staged = path.resolve().parent
    plan = _confirmed_plan(staged/"plan.json",layout["plan_sha256"],exe,timeout)
    labels = ["base", "alternative"] if plan["alternate"] else ["base"]
    if [item["name"] for item in layout["projects"]] != labels:
        raise ValueError("候选工程清单与方案不符。")
    ids = layout["plate_ids"]
    if plan["kind"] == "3mf" and ids != plan["plates"]:
        raise ValueError("盘号与已确认方案不一致。")
    for item in layout["projects"]:
        project = staged / (item["name"] + ".3mf")
        if project.name != item["file"] or digest(project) != item["sha256"]:
            raise ValueError("摆盘或参数验收后工程已改变，请重新核对。")
    folder = writable_destination(folder)
    folder.mkdir(parents=True,exist_ok=False)
    write_json(folder/"plan.json",plan)
    write_json(folder/"layout.json",layout)
    started = time.monotonic()
    changes = layout["changes"]
    rows = []
    for item in layout["projects"]:
        label, sha = item["name"], item["sha256"]
        project = staged / item["file"]
        run = folder / label
        try:
            state,code,run = _checked_slice(SimpleNamespace(input=project,accepted_sha256=sha,bambu=exe,
                                run_dir=run,plates=plan["request"]["plates"],timeout=timeout))
            if code not in (0,3):
                raise ValueError(f"切片未完成 {state['status']}，请检查 {run}")
            row = summarize(run,ids)
            retried = run.name == "retry"
            if retried or layout["import_retry"]:
                row["notes"].insert(0,"拓竹后台进程曾异常退出且无产物，已在新目录重试。")
            row.update(name=label,project_sha256=sha,estimate_only=True,retried=retried,
                       project=str(run/"accepted-input.3mf"),verification=str(run/"verification.json"),
                       cli_seconds=state["elapsed_seconds"],checks={f:digest(run/f) for f in
                           ("verification.json","output/result.json","output/sliced.3mf")})
            if label == "alternative" and plan["alternate"][0]["scope"] == "detail" and row["eligible"]:
                from path_check import check_paths
                try:
                    row["observed"] = check_paths(run/"output/sliced.3mf",changes)
                    row["detail"] = changes
                    if "seam" in changes:
                        row["notes"].insert(0,"每层仅抽取首个外墙起点，需结合预览判断其他轮廓与可见面。")
                except ValueError as err:
                    row["eligible"] = False
                    row["problems"].append(str(err))
            rows.append(row)
        except (ValueError, OSError, KeyError, zipfile.BadZipFile) as err:
            rows.append({"name":label,"eligible":False,"problems":[str(err)]})
            if not (run/"verification.json").exists() and label=="base":
                break
    goal = plan["request"]["goal"]
    best = rank(rows,goal) if len(rows)>1 and all(r["eligible"] for r in rows) else None
    if len(rows)>1 and all(r["eligible"] for r in rows):
        rows[1]["vs_base"] = {"time_s":rows[1]["time_s"]-rows[0]["time_s"],
                              "grams":round(rows[1]["grams"]-rows[0]["grams"],2)}
    summary = {"status":"pending_preview" if any(r["eligible"] for r in rows) else "review_required",
               "goal":goal,"recommended_by_estimate":best, "plate_ids":ids, "plan_sha256":layout["plan_sha256"],
               "layout_sha256":accepted.lower(),"import_retry":layout["import_retry"],
               "rows":rows,"elapsed_s":round(time.monotonic()-started,2),"print_sent":False}
    output = folder/"comparison.json"
    write_json(output,summary)
    return dict(summary,comparison=str(output),comparison_sha256=digest(output))


def deliver(path, accepted, choice, destination):
    report = read_approved(path,accepted)
    run = path.resolve().parent/choice
    selected = next((r for r in report["rows"] if r["name"]==choice),None)
    if choice not in ("base","alternative") or not selected or not selected["eligible"]:
        raise ValueError("候选有未处理的问题或不存在，请先复核。")
    if selected.get("retried") is True:
        run = run/"retry"
    checks = {f:digest(run/f) for f in ("verification.json","output/result.json","output/sliced.3mf")}
    if checks != selected["checks"] or digest(run/"accepted-input.3mf") != selected["project_sha256"]:
        raise ValueError("试切文件发生了变化")
    fresh = summarize(run, report["plate_ids"])
    if not fresh["eligible"] or fresh["plates"] != selected["plates"]:
        raise ValueError("复核未通过，不能交付。")
    verification = json.loads((run/"verification.json").read_bytes())
    if verification["configuration_comparison"]["before"]["sha256"] != selected["project_sha256"]:
        raise ValueError("核验记录与工程不一致")
    if "detail" in selected:
        from path_check import check_paths
        if check_paths(run/"output/sliced.3mf",selected["detail"]) != selected["observed"]:
            raise ValueError("局部方案的路径复核未通过")
    dest = writable_destination(destination)
    dest.mkdir(parents=True,exist_ok=False)
    project = dest/"01-editable.3mf"
    project.write_bytes((run/"accepted-input.3mf").read_bytes())
    info = inspect_project(project)
    if info["file_role"] != "editable_project" or info["sha256"] != selected["project_sha256"]:
        raise ValueError("工程副本回读不通过")
    results = []
    with zipfile.ZipFile(run/"output/sliced.3mf") as package:
        for g in sorted(verification["gcode"],key=lambda x:x["plate"]):
            pid = g["plate"]
            target = dest/f"02-plate-{pid:02d}.gcode"
            target.write_bytes(package.read(f"Metadata/plate_{pid}.gcode"))
            if digest(target)!=g["sha256"]:
                raise ValueError("独立 G-code 与已核验路径不一致。")
            results.append({"plate":pid,"file":target.name,"sha256":g["sha256"]})
    manifest = {"project":project.name,"project_sha256":info["sha256"],"paths":results,
                "machine":info["global_settings"]["printer_settings_id"],"candidate":choice,
                "comparison_sha256":accepted,"notes":fresh["notes"],"estimates":fresh["plates"],
                "slice_retry":selected.get("retried",False),"import_retry":report.get("import_retry",False),
                "plan_sha256":report["plan_sha256"], "layout_sha256":report["layout_sha256"],
                "preview_verified":False,"print_sent":False}
    if "detail" in selected:
        manifest.update(detail=selected["detail"],observed=selected["observed"])
        manifest["notes"] = selected["notes"]
    write_json(dest/"manifest.json",manifest)
    (dest/"使用说明.txt").write_text(
        "01-editable.3mf 是共用的可编辑工程。在拓竹「准备」页调整耗材、参数或摆放后，请重新切片。\n"
        "02-plate-XX.gcode 是对应盘的固定打印路径，不能随工程自动更新。仅导出了本次选择的盘。\n"
        "这是离线试切输出。请核对实际打印机、喷嘴、耗材、热床和逐层预览，确认支撑可拆除。未发送打印。\n"
        + "\n".join(manifest["notes"]),encoding="utf-8-sig")
    return {"editable":str(project),"paths":[str(dest/g["file"]) for g in results],
            "print_sent":False,"preview_verified":False}
