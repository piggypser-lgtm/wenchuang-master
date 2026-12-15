"""Handle editable projects. Staging accepts only direct, unsliced exports."""
from __future__ import annotations

import json
import re
from pathlib import Path

import bambu_3mf as mf
from bambu_3mf import Bambu3MFError

_SLICE = "Metadata/slice_info.config"
_SEQUENCE = "Metadata/filament_sequence.json"
_RELS = "Metadata/_rels/model_settings.config.rels"
_THUMBS = {"thumbnail_file", "thumbnail_no_light_file", "top_file", "pick_file"}


def copy_arranged(source: Path, output: Path) -> dict:
    """Do not recover a mixed archive during staging, even on other Studio builds."""
    info = mf.inspect_project(source)
    if info["file_role"] != "editable_project" or info["gcode"] or info["geometry_equivalence_unverified"]:
        raise Bambu3MFError("排盘结果不是可核验的未切片工程，请检查当前拓竹版本。")
    with output.open("xb") as dst:
        dst.write(source.read_bytes())
    saved = mf.inspect_project(output)
    if saved["sha256"] != info["sha256"]:
        raise Bambu3MFError("排盘工程复制时发生变化。")
    return saved


def _without(data, predicate):
    # Preserve attribute spelling, comments and unknown settings byte for byte.
    return mf._replace_ranges(data, [(t["start"], t["end"], b"")
                                     for t in mf._xml_tokens(data) if predicate(t)])


def extract_project(source: Path, output: Path) -> dict:
    """Write a new editable 3MF only for complete, verified mixed projects."""
    output = Path(output)
    if (output.suffix.lower() != ".3mf" or output.name.lower().endswith((".gcode.3mf", ".bgcode.3mf"))
            or output.exists() or output.is_symlink()):
        raise Bambu3MFError("Choose a new project.3mf path.")
    src, infos, blobs, config = mf._load(source)
    mf._require_version(blobs, config)
    before = mf._inventory(src, blobs, config)
    if before["file_role"] != "mixed_project" or not mf._supported_parameter_layout(config):
        raise Bambu3MFError("Need a full sliced Bambu project with editable geometry.")
    if any(not row["size"] or not row["md5_valid"] for row in before["gcode"]):
        raise Bambu3MFError("Missing or damaged G-code checksums.")
    if not {_SLICE, _RELS, "_rels/.rels", "[Content_Types].xml"} <= blobs.keys():
        raise Bambu3MFError("Incomplete Bambu package metadata.")

    plates = before["plates"]
    paths = set()
    for plate in plates:
        pid = plate["id"]
        path = f"Metadata/plate_{pid}.gcode"
        if (not re.fullmatch(r"[1-9]\d*", pid) or not plate["instances"]
                or plate["metadata"].pop("gcode_file", None) != path):
            raise Bambu3MFError("Incomplete plate or inconsistent G-code link.")
        paths.add(path)
        # A headless export can omit thumbnails. Keep all real model thumbnails.
        for key in _THUMBS:
            if plate["metadata"].get(key) not in blobs:
                plate["metadata"].pop(key, None)
    if paths != {entry["path"] for entry in before["gcode"]}:
        raise Bambu3MFError("Unexpected G-code coverage.")
    links = mf._xml(blobs[_RELS])
    if links.tag.split("}")[-1] != "Relationships" or len(links) != len(paths) or any(
            node.tag.split("}")[-1] != "Relationship" or len(node)
            or node.get("Type") != "http://schemas.bambulab.com/package/2021/gcode"
            or node.get("TargetMode", "Internal") != "Internal" for node in links):
        raise Bambu3MFError("Unrecognized plate relationships.")
    targets = [node.get("Target", "") for node in links]
    if {t[1:] if t.startswith("/") else "Metadata/" + t for t in targets} != paths:
        raise Bambu3MFError("Mismatched plate relationship targets.")
    info = mf._xml(blobs[_SLICE])
    if info.tag != "config" or any(node.tag not in ("header", "plate") for node in info):
        raise Bambu3MFError("Unsupported slice metadata.")
    ids = [mf._metadata(p).get("index") for p in info.findall("plate")]
    if len(ids) != len(plates) or set(ids) != {p["id"] for p in plates}:
        raise Bambu3MFError("Mismatched slice metadata.")

    removed = paths | {p + ".md5" for p in paths} | {_RELS}
    removed.update(k for k in blobs if re.fullmatch(r"Metadata/plate_\d+\.json", k))
    if any(k.lower().endswith((".gcode.md5", ".bgcode.md5")) for k in blobs.keys() - removed):
        raise Bambu3MFError("Unexpected toolpath digest.")
    cleaned = {
        mf.SETTINGS: _without(blobs[mf.SETTINGS], lambda t:
            t["ancestors"] == ("config", "plate") and t["name"] == "metadata" and (
                t["attrs"].get("key") == "gcode_file" or
                (t["attrs"].get("key") in _THUMBS and t["attrs"].get("value") not in blobs))),
        _SLICE: _without(blobs[_SLICE], lambda t: t["ancestors"] == ("config",) and t["name"] == "plate"),
        "_rels/.rels": _without(blobs["_rels/.rels"], lambda t:
            t["attrs"].get("Type", "").endswith(("/thumbnail", "/cover-thumbnail-middle", "/cover-thumbnail-small"))
            and t["attrs"].get("Target", "").lstrip("/") not in blobs),
    }
    if _SEQUENCE in blobs:
        sequence = mf._json(blobs[_SEQUENCE])
        if not isinstance(sequence, dict) or any(
                not isinstance(record, dict) or set(record) - {"sequence", "nozzle_sequence", "optimal_assignment"}
                or not all(isinstance(items, list) for items in record.values()) for record in sequence.values()):
            raise Bambu3MFError("Unknown filament sequence format.")
        cleaned[_SEQUENCE] = json.dumps({pid: {key: [] for key in record}
                                         for pid, record in sequence.items()}).encode()
    for name in blobs.keys() - removed:
        if name.endswith(".rels") or name == "[Content_Types].xml":
            for node in mf._xml(cleaned.get(name, blobs[name])):
                target = node.get("Target", node.get("PartName", "")).lstrip("/")
                if target in removed or target.endswith((".gcode", ".bgcode", ".gcode.md5")):
                    raise Bambu3MFError("Dangling toolpath reference in " + name)

    dest = mf._write_copy(src, output, infos, blobs, cleaned, removed)
    try:
        after = mf.inspect_project(dest)
        fields = ("three_d_sha256", "objects", "transforms", "plates", "global_settings")
        if not after["supported_for_mutation"] or any(before[k] != after[k] for k in fields):
            raise Bambu3MFError("Editable project verification failed.")
        return after
    except Exception:
        dest.unlink()
        raise
