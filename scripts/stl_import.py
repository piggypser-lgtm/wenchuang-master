"""Bootstrap an editable Bambu project from STL inputs using an isolated CLI run."""
from __future__ import annotations
import json
import os
import subprocess
import time
from pathlib import Path
from bambu_project import writable_destination, write_json


def empty_native_crash(code, output, logs):
    """Studio sometimes exits immediately on Windows. Never retry partial output."""
    return (code in (3221225477, -1073741819) and output.is_dir() and not any(output.iterdir())
            and bool(logs) and all(p.is_file() and p.stat().st_size == 0 for p in logs))


def bootstrap(exe, inputs, bundle, bed, folder, timeout, *, can_retry=True):
    folder = writable_destination(Path(folder))
    folder.mkdir(parents=True, exist_ok=False)
    for sub in ("in", "out", "temp"):
        (folder / sub).mkdir()
    for kind, cfg in bundle.items():
        write_json(folder / (kind + ".json"), cfg)
    names = []
    for i, (source, orient) in enumerate(inputs, 1):
        target = folder / "in" / f"part_{i:03d}.stl"
        if orient == "original":
            target.write_bytes(source.read_bytes())
        else:
            from placement import rotate_stl
            rotate_stl(source, target, orient)
        names.append("in/" + target.name)
    cmd = [str(exe), "--debug", "1", "--load-settings", "machine.json;process.json",
           "--load-filaments", "filament.json", "--curr-bed-type", bed,
           "--arrange", "1", "--export-3mf", "seed.3mf", "--outputdir", "out", *names]
    env = dict(os.environ, **{k: str(folder / "temp") for k in ("TMP", "TEMP", "TMPDIR")})
    with (folder/"cli.log").open("wb") as log:
        proc = subprocess.run(cmd, cwd=folder, env=env, timeout=timeout, stdout=log,
                              stderr=subprocess.STDOUT, creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    result = folder / "out" / "result.json"
    seed = folder / "out" / "seed.3mf"
    if can_retry and empty_native_crash(proc.returncode, folder/"out", [folder/"cli.log"]):
        write_json(folder/"first-exit.json", {"exit_code":proc.returncode, "retry":"retry"})
        time.sleep(1)
        return bootstrap(exe,inputs,bundle,bed,folder/"retry",timeout,can_retry=False)
    stats = json.loads(result.read_text(encoding="utf-8-sig")) if result.is_file() else {}
    if proc.returncode or stats.get("return_code") != 0 or stats.get("sliced_plates") or not seed.is_file():
        raise ValueError(f"未能单独导出未切片的摆盘工程 {proc.returncode} {stats.get('error_string','')}，详见 {folder/'cli.log'}")
    return seed
