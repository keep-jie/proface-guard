"""GP-Pro EX 4.09.450 adapter. Every invocation uses a separate x86 process."""
from __future__ import annotations

import base64
import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass

from .address import BY_ID, NODE, PROFILES, parse, require
from .files import json_bytes, output, sha
from .diagnostics import label_review, refresh
from .mapping import check_reference
from .plan import BITS, WORDS, READ_ONLY, TEXT, Row, audit, plan, unique_rows, digest
from .report import save_reports
from .sheet import read_inventory, spreadsheet_info, write_book

ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / "native" / "bin" / "GuardWorker.exe"
FINGERPRINTS = ROOT / "native" / "4.09.450.json"
COVERAGE = "PRX · 已解码的地址和直接文字 / decoded address and direct text fields"


def installation():
    folder = os.environ.get("GPPROEX_DIR")
    if folder:
        return Path(folder)
    return Path(os.environ.get("ProgramFiles(x86)", "")) / "Pro-face" / "GP-Pro EX 4.09 SP2"


def mismatches(path):
    hashes = json.loads(FINGERPRINTS.read_text(encoding="utf-8-sig"))
    return [name for name, value in hashes.items()
            if not (path / name).is_file() or sha(path / name) != value]


def doctor(probe=True):
    gp = installation()
    problems = []
    if sys.platform != "win32":
        problems.append("PRX adapter requires Windows")
    elif not gp.is_absolute() or not gp.is_dir():
        problems.append("GP-Pro EX not found. Set GPPROEX_DIR")
    else:
        diff = mismatches(gp)
        if diff:
            problems.append("4.09.450 fingerprint mismatch: " + ", ".join(diff))
    if not WORKER.is_file() or not WORKER.with_suffix(".exe.config").is_file():
        problems.append("Native worker missing. Run pwsh -File native/build.ps1")
    result = dict(spreadsheet_info(), powershell7=bool(shutil.which("pwsh")),
                  native_ready=not problems, issues=problems)
    if probe and not problems:
        try:
            result["engine"] = _call("gppro_doctor")
            require(result["engine"]["status"] == "healthy", "Native self-check failed")
        except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as exc:
            result["native_ready"] = False
            problems.append(str(exc))
    return result


def _call(job, **args):
    require(sys.platform == "win32" and WORKER.is_file(), "Native worker unavailable. Run doctor.")
    gp = installation()
    require(gp.is_absolute() and not str(gp).startswith("\\\\") and not mismatches(gp),
            "Unsupported GP-Pro EX installation. Run doctor.")
    req = json.dumps(dict(tool=job, arguments=args), allow_nan=False).encode()
    raw = b"@@GPPRO_REQ@@" + base64.b64encode(req) + b"\n"
    run = subprocess.run([str(WORKER), "--gp-dir", str(gp)], input=raw,
                         capture_output=True, timeout=300, cwd=str(WORKER.parent),
                         creationflags=subprocess.CREATE_NO_WINDOW)
    messages = []
    for line in run.stdout.splitlines():
        for tag in (b"@@GPPRO_RES@@", b"@@GPPRO_FATAL@@"):
            if line.startswith(tag):
                messages.append(json.loads(base64.b64decode(line[len(tag):], validate=True)))
    if len(messages) != 1 or run.returncode or not messages[0].get("ok"):
        reason = messages[0].get("error") if messages else f"Worker exit {run.returncode}"
        raise RuntimeError(str(reason)[:450])
    return messages[0]["data"]


def snapshot(project, expect=None):
    src = Path(project)
    require(src.suffix.lower() == ".prx" and src.is_file() and not str(src.resolve()).startswith("\\\\"),
            "Use a local, saved .prx file")
    digest = sha(src)
    require(not expect or digest == expect, "Source changed since export")
    with tempfile.TemporaryDirectory(prefix="guard-") as temp:
        stage = Path(temp) / "input.prx"
        shutil.copyfile(src, stage)
        require(sha(stage) == digest, "Source changed during copy")
        result = _call("snapshot", folder=temp)
        require(sha(src) == digest, "Source changed during inspection")
    require(result["pages"] and "plc_devices" in result["hardware"], "Incomplete project information")
    return result, digest


def project_check(data):
    check = data.get("check", {})
    require(check.get("passed") is True and check.get("error_count") == 0 and
            check.get("warning_count") == 0, "Native errors or warnings. No project published.")


@dataclass
class Inventory:
    rows: list[Row]
    slots: dict
    excluded: list[str]
    blockers: list[str]


def inventory(data):
    """Identify nodes by channel driver ID, not by PLC1, model name or leading zeroes."""
    nodes = {}
    known = set()
    exclusions, blockers, rows, slots = [], [], [], {}
    for device in data["hardware"]["plc_devices"]:
        name = device["device_name"]
        folded = name.casefold()
        require(folded not in known, f"设备名有歧义 / Ambiguous PLC name: {name}")
        known.add(folded)
        if device["is_internal"]:
            continue
        driver_id = device["driver_id"]
        if driver_id not in BY_ID:
            blockers.append(f"{name} 未知驱动 / unknown driver ID {driver_id}")
            continue
        nodes[folded] = (name, BY_ID[driver_id])
    if not nodes:
        blockers.append("无法可靠识别 PLC / no supported PLC")
    if (data["check"].get("passed") is not True or data["check"].get("error_count") != 0
            or data["check"].get("warning_count") != 0):
        blockers.append("原生错误检查含错误或警告 / review GP-Pro EX diagnostics")
    for page_idx, page in enumerate(data["pages"]):
        kind, num = page["screen_type"], page["screen"]
        if kind not in ("Base", "Window"):
            exclusions.append(f"{kind} {num}: unsupported screen type")
            continue
        screen = ("B" if kind == "Base" else "W") + str(num)
        names = Counter(p["parts_id"] for p in page["parts"] if p["parts_id"])
        for pos, part in enumerate(page["parts"]):
            typ, name = part["type"], part["parts_id"] or f"@{pos}"
            key = screen + "/" + name
            require(pos == part["index"] and names[name] <= 1, key + " ambiguous part identity")
            if part.get("unreadable") or part.get("actions", 0) > 1 or typ == "group":
                exclusions.append(key + " complex/grouped part")
                continue
            if typ not in ("data_display", "switch_lamp", "text"):
                if typ not in ("rectangle", "circle", "line"):
                    exclusions.append(key + " " + typ)
                continue
            if typ == "switch_lamp" and (
                part.get("word_action_code", 0) not in (0, 1, 2)
                or part.get("bit_action_code", 0) not in (0, 1, 2, 3)
                or part.get("lamp") and (part.get("lamp_bit_count") != 2 or
                                          part.get("lamp_word_count") != 2)
            ):
                exclusions.append(key + " complex switch/lamp")
                continue

            def add(field, addr, driver="", width=0):
                note = f"{page['title']} · {typ}"
                if field in READ_ONLY:
                    note += " · 只读 / read only"
                row = Row(screen, name, field, driver, width, addr, "", note)
                rows.append(row)
                slots[row.key] = (page_idx, pos)

            for field, addr in part.get("addresses", {}).items():
                node = NODE.fullmatch(addr)
                channel = nodes.get(node[1].casefold()) if node else None
                if not channel or field not in BITS | WORDS:
                    exclusions.append(f"{key}/{field} unsupported address or node")
                    if node and node[1].casefold() not in known and field in BITS | WORDS:
                        blockers.append(f"{key}/{field} 未找到设备 / unresolved PLC [{node[1]}]")
                    continue
                name_on_project, driver = channel
                addr = f"[{name_on_project}]{node[2]}"
                width = 1 if field in BITS else 16
                if typ == "data_display":
                    code = part.get("data_code")
                    if part.get("address_type") != 0 or code not in range(5, 15):
                        exclusions.append(key + " indirect or unknown data type")
                        continue
                    width = 32 if code >= 10 else 16
                elif field in ("word_address", "base_address"):
                    bits = part.get("word_length_code")
                    if bits not in (0, 1):
                        exclusions.append(key + " unsupported switch width")
                        continue
                    width = 32 if bits == 1 else 16
                try:
                    parse(driver, addr, width)
                except ValueError as exc:
                    exclusions.append(f"{key}/{field} {exc}")
                    continue
                add(field, addr, driver, width)
            if typ == "text":
                if part.get("indexed") is False and part.get("text_ref") == "StringTable#-1":
                    add("text", part["text"])
                else:
                    exclusions.append(key + " shared text")
            for idx, label in enumerate(part.get("labels", [])):
                if idx < 2 and part["label_refs"][idx] == "StringTable#-1":
                    add(f"label_{idx}", label)
                else:
                    exclusions.append(f"{key}/label_{idx} shared or extended state")
    unique_rows(rows)
    return Inventory(rows, slots, exclusions, blockers)


def export_book(project, workbook, chinese=False):
    data, source = snapshot(project)
    inv = inventory(data)
    write_book(workbook, inv.rows, source, chinese)
    return dict(source_sha256=source, fields=len(inv.rows), inventory_version=1, excluded=inv.excluded,
                blockers=inv.blockers, hardware=data["hardware"], check=data["check"])


def native_preview(project, workbook, *, reference=None, **policy):
    book = read_inventory(workbook)
    require(book.source, "Missing source fingerprint. Export the project workbook first.")
    data, source = snapshot(project, book.source)
    inv = inventory(data)
    blockers = inv.blockers + ([book.problem] if book.problem else [])
    report = plan(book.rows, source, inv.rows, inv.excluded, blockers, **policy)
    check_reference(report, book.rows, reference)
    for item in report["rows"]:
        if item["state"] == "edit" and item["field"] in ("label_0", "label_1"):
            pg, idx = inv.slots[item["key"]]
            label_review(item, data["pages"][pg]["parts"][idx])
    refresh(report)
    report.update(scope=COVERAGE, native_check=data["check"], verification_kind="native_preview",
                  inventory_integrity=book.integrity, native_verified=False)
    if report["status"] == "preview" and report["changes"]:
        try:
            jobs, _ = _changes(report, data, inv)
            with tempfile.TemporaryDirectory(prefix="guard-") as temp:
                stage = Path(temp) / "input.prx"
                shutil.copyfile(project, stage)
                require(sha(stage) == source, "Stale project")
                measured = validate_targets(temp, report, jobs)
                _text_layout(report, data, inv, measured)
        except ValueError as exc:
            if not any(item["issues"] for item in report["rows"]):
                report["errors"].append(str(exc))
            refresh(report)
    # Include verification scope and exclusions. Avoid volatile native log text.
    report["approval"] = digest({k: v for k, v in report.items() if k not in ("native_check", "approval")})
    return report, data, inv


def _changes(report, data, inv):
    expected = copy.deepcopy(data)
    jobs = []
    for item in report["rows"]:
        if item["state"] != "edit":
            continue
        pg, idx = inv.slots[item["key"]]
        page = expected["pages"][pg]
        part = page["parts"][idx]
        field = item["field"]
        new = item["new"]
        if field == "text":
            old = part["text"]
            part["text"] = new
            if "new_width" in item:
                part["width"] = item["new_width"]
        elif field in TEXT:
            state = int(field[-1])
            old = part["labels"][state]
            part["labels"][state] = new
        else:
            old = part["addresses"][field]
            new = item["normalized"]
            part["addresses"][field] = new
            if field == "bit_address" or (field == "word_address" and
                                          (part["type"] == "switch_lamp" or part.get("allow_input"))):
                require(parse(item["driver"], new, item["width"]).writable,
                        "Cannot write an input reference")
        jobs.append(dict(screen_type=page["screen_type"], screen=page["screen"],
                         parts_id=part["parts_id"], index=idx, field=field, old=old, new=new))
    return jobs, expected


def validate_targets(folder, report, jobs=()):
    items, owners = [], []
    for field in report["rows"]:
        if field["state"] != "edit" or field["field"] in TEXT:
            continue
        addr = parse(field["driver"], field["normalized"], field["width"])
        items.append(dict(address=addr.normalized, bit=field["width"] == 1))
        owners.append(field)
        if addr.width == 32:
            from dataclasses import replace
            items.append(dict(address=replace(addr, value=addr.value+1, width=16).normalized, bit=False))
            owners.append(field)
    texts = [j for j in jobs if j["field"] == "text"]
    if not items and not texts:
        return []
    native = _call("validate", folder=folder, items=items, texts=texts)
    validated = native["items"]
    require(len(items) == len(validated), "Native parser returned incomplete results")
    failures = []
    for candidate, found, field in zip(items, validated, owners, strict=True):
        address = candidate["address"]
        if address != found.get("input") or address != found.get("normalized"):
            message = f"原生解析未通过 / rejected or normalized differently: {address}"
            field.setdefault("issues", []).append(message)
            failures.append(message)
    if failures:
        raise ValueError(failures[0])
    require(len(native["texts"]) == len(texts), "Incomplete text measurements")
    return native["texts"]


def _area(a, b):
    dx = min(a["x"] + a["width"], b["x"] + b["width"]) - max(a["x"], b["x"])
    dy = min(a["y"] + a["height"], b["y"] + b["height"]) - max(a["y"], b["y"])
    return max(dx, 0) * max(dy, 0)


def _text_layout(report, data, inv, measured):
    """Check every resized text field so one preview can locate all rejected edits."""
    sizes = {(m["screen_type"], m["screen"], m["index"]): m for m in measured}
    changed, origins, failures = {}, {}, []

    def reject(item, message):
        item.setdefault("issues", []).append(message)
        failures.append(message)

    for item in report["rows"]:
        if item["state"] != "edit" or item["field"] != "text":
            continue
        pg, idx = inv.slots[item["key"]]
        page = data["pages"][pg]
        part = page["parts"][idx]
        info = sizes.get((page["screen_type"], page["screen"], idx))
        reason = item["key"] + " 文字布局 / check text layout"
        if not info or info["height"] != part["height"] or not info["width"] or info["width"] <= 0:
            reject(item, reason + " (高度变化或测量失败 / height changed or missing measurement)")
            continue
        if part["width"] == info["width"]:
            continue
        if page["screen_type"] != "Base":
            reject(item, reason + " (窗口文字暂不调整宽度 / window resize disabled)")
            continue
        if part["x"] < 0 or part["x"] + info["width"] > data["hardware"]["width"]:
            reject(item, reason + f" ({info['width']} px 超出画面 / outside screen)")
            continue
        item.update(old_width=part["width"], new_width=info["width"])
        item["note"] += f' · 文字宽度 / width {part["width"]} → {info["width"]} px'
        changed[pg, idx] = dict(part, width=info["width"])
        origins[pg, idx] = item
    for (pg, idx), new in changed.items():
        page = data["pages"][pg]
        old = page["parts"][idx]
        for n, other in enumerate(page["parts"]):
            if n == idx or other["type"] in ("rectangle", "circle", "line"):
                continue
            if _area(new, changed.get((pg, n), other)) > _area(old, other):
                other_id = other.get("parts_id") or f"@{n}"
                reject(origins[pg, idx], f'文字加宽后重叠 / B{page["screen"]} text {idx} increases overlap '
                       f'with part {other_id}')
                break
    if failures:
        raise ValueError(failures[0])


def _same_pages(expected, actual):
    """Compare every decoded part property, including unrelated labels, actions and geometry."""
    issues = []
    if expected["hardware"] != actual["hardware"]:
        issues.append("Hardware or driver changed")
    if len(expected["pages"]) != len(actual["pages"]):
        issues.append("Screen count changed")
    for page, got in zip(expected["pages"], actual["pages"]):
        name = f'{page["screen_type"]} {page["screen"]}'
        if any(page[k] != got[k] for k in ("screen_type", "screen", "title")):
            issues.append(name + " page identity changed")
        if len(page["parts"]) != len(got["parts"]):
            issues.append(name + " part count changed")
        for x, y in zip(page["parts"], got["parts"]):
            for key in sorted(set(x) | set(y)):
                if x.get(key) != y.get(key):
                    issues.append(f"{name}/{x['parts_id'] or x['index']} unexpected {key}")
    return issues


def apply(project, workbook, folder, approval, *, acknowledge_review=False, reference=None, **policy):
    src, folder = Path(project), Path(folder)
    report, data, inv = native_preview(src, workbook, reference=reference, **policy)
    require(report["approval"] == approval, "Preview is stale or not approved")
    require(report["status"] == "preview" and report["changes"], "Blocked or empty plan")
    require(not report.get("needs_review") or acknowledge_review is True,
            "待核项未确认 / review flagged rows and set acknowledge_review only after checking")
    report["review_acknowledged"] = bool(report.get("needs_review"))
    jobs, expected = _changes(report, data, inv)
    return write_checked(src, folder, report, jobs, expected, lambda r, _, i: audit(r, i.rows))


def write_checked(src, folder, report, jobs, expected, compare_fields):
    """One commit path for address, text and property plans. Stage, reopen, then publish."""
    folder.mkdir(parents=True, exist_ok=False)
    result = dict(report, verification_kind="native_readback", status="failed",
                  mismatches=1, errors=["Incomplete verification"])
    with tempfile.TemporaryDirectory(prefix="guard-") as temp:
        tmp = Path(temp)
        try:
            shutil.copyfile(src, tmp / "input.prx")
            require(sha(tmp / "input.prx") == report["source_sha256"], "Stale source")
            written = _call("patch", folder=temp, changes=jobs)
            require(written["applied"] == len(jobs), "Partial native write")
            project_check(written)
            staged = tmp / "result.prx"
            actual, checksum = snapshot(staged)
            readback = inventory(actual)
            result = compare_fields(report, actual, readback)
            result["verification_kind"] = "native_readback"
            unforeseen = _same_pages(expected, actual) + readback.blockers
            result["errors"].extend(unforeseen)
            result["batch_errors"] = len(result["errors"])
            result["mismatches"] += len(unforeseen)
            result["native_check"] = actual["check"]
            if result["mismatches"]:
                result["status"] = "failed"
                return result
            project_check(actual)
            require(sha(src) == report["source_sha256"] and sha(staged) == checksum, "File changed")
            output(folder / "verified.prx", staged.read_bytes())
            result.update(output_sha256=checksum, native_verified=True)
            return result
        except Exception as exc:
            result.update(status="failed", mismatches=1, errors=[str(exc)])
            raise
        finally:
            save_reports(folder, result)
