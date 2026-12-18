"""Small, self-contained audit reports. No external assets or dynamic HTML input."""
from html import escape
from pathlib import Path

from .files import output, json_bytes


def e(value):
    return escape("" if value is None else str(value), quote=True)


def _title(report):
    status = report["status"]
    kind = report.get("verification_kind")
    if status == "blocked":
        return "检查已拦截 / Blocked"
    if status == "preview":
        return ("工程修改预览 / Project preview" if kind == "native_preview"
                else "表格修改预览 / Spreadsheet preview")
    if kind == "spreadsheet_comparison":
        if status != "verified":
            return "表格不符 / Table mismatch"
        if report.get("inventory_integrity") != "matched":
            return "仅所列字段相符 / Listed rows match"
        return "表格相符 / Table match"
    if kind == "native_readback":
        if status == "verified" and report.get("native_verified") is True:
            return "工程已回读 / Verified"
        return "工程核验未通过 / Native check failed"
    # Older reports do not identify the source of their evidence.
    return "字段相符 / Fields match" if status == "verified" else "核对未通过 / Failed"


def html_report(report):
    status = report["status"]
    title = _title(report)
    sample = report.get("scope", "仅核对所列字段 / Listed fields only")
    table = report.get("verification_kind", "").startswith("spreadsheet_")
    integrity = report.get("inventory_integrity")
    inventory = {
        "matched": "导出清单一致 / Export inventory matches",
        "mismatch": "导出清单不符 / Inventory mismatch",
        "unknown": "表内清单完整性未知 / Inventory completeness unknown",
    }.get(integrity, "")
    if integrity == "matched" and report.get("verification_kind") == "spreadsheet_comparison":
        inventory = "与各自导出清单一致 / Each inventory matches"
    if integrity == "unknown" and report.get("verification_kind") in ("native_preview", "native_readback"):
        inventory = "旧表无清单，另按工程核对 / Legacy workbook checked against project"
    badge = f'<span class="stamp {e(integrity)}">{e(inventory)}</span>' if inventory else ""
    observed = status in ("verified", "failed")
    stopped = status == "blocked"
    if stopped:
        badge += '<span class="stamp mismatch">整批拦截，未写入工程 / No project written</span>'
    lines = []
    for r in report["rows"]:
        state = r["state"]
        if observed:
            state = "matched" if r.get("verified") else "failed"
        label = {"keep": "保留", "edit": "修改", "blocked": "拦截",
                 "matched": "相符", "failed": "不符"}[state]
        if stopped and state == "edit":
            state, label = "pending", "拟改"
        values = (r["row"], r["screen"], r["part"], r["field"], r["driver"],
                  r["width"] or "文字", r.get("radix", "—"), r["old"], r["new"] or "—")
        cols = "".join(f"<td>{e(v)}</td>" for v in values[:-1])
        resolution = (f'<small class="resolved">→ {e(r["normalized"])}</small>'
                      if r.get("resolved_node") else "")
        cols += f"<td>{e(values[-1])}{resolution}</td>"
        if observed:
            cols += f'<td>{e(r.get("actual"))}</td>'
        notice = " · ".join(r["issues"]) or r["note"]
        lines.append(f'<tr class="{state}"><td><b>{label}</b></td>{cols}<td>{e(notice)}</td></tr>')
    headings = ["状态", "行", "画面", "部件", "字段", "驱动", "位宽", "进制", "旧值", "新值"]
    if observed:
        headings.append("对照表值 · Compared" if table else "回读 · Actual")
    headings.append("说明 / Notes")
    terms = ["Status", "Row", "Screen", "Part", "Field", "Driver", "Bits", "Base", "Old", "New"]
    head = "".join(f"<th>{e(t)}<small>{terms[i] if i < len(terms) else ''}"
                   f"</small></th>" for i, t in enumerate(headings))
    faults = "".join(f"<li>{e(a)}</li>" for a in report.get("errors", []))
    excluded = "".join(f"<li>{e(a)}</li>" for a in report.get("excluded", []))
    error_count = report.get("mismatches", report["blocked"] + len(report.get("errors", [])))
    trace = ""
    for key in ("source_sha256", "observed_source_sha256", "output_sha256", "approval"):
        if not report.get(key):
            continue
        label = "表格摘要 · Table digest (no PRX approval)" if table and key == "approval" else key
        trace += f"<p>{e(label)} <code>{e(report[key])}</code></p>"
    checks = report.get("native_check")
    if checks:
        trace += f'<p>GP-Pro EX　错误 {e(checks["error_count"])}　警告 {e(checks["warning_count"])}</p>'
    return f"""<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline'">
<title>Proface Guard · {title}</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;color:#122f44;background:#f1f5f8;font:15px/1.5 "Segoe UI","Microsoft YaHei",sans-serif}}
header{{background:#0c253b;color:white;padding:27px 4vw 36px}}h1{{margin:16px 0 4px;font-size:30px}}
header small{{letter-spacing:2px;color:#76dfca;font-weight:700}}header p{{color:#e3eff7;margin:6px 0;font-size:16px}}
.stamp{{display:inline-block;margin-top:8px;padding:5px 10px;border-radius:6px;background:#cef7ed;color:#075d50;font-weight:650}}
.stamp + .stamp{{margin-left:8px}}
.stamp.unknown,.pending{{background:#fff0ca;color:#744311}}.stamp.mismatch{{background:#ffe4dc;color:#912c12}}
.resolved{{display:block;color:#175279;font-weight:600}}
main{{margin:0 4vw 30px}}section{{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:-17px 0 22px}}
article,details,div{{background:white;border:1px solid #dce5ed;border-radius:10px}}
article{{padding:14px 18px;color:#435f75}}strong{{display:block;font-size:29px;color:#0b756b}}
div{{overflow:auto;max-height:64vh}}table{{border-spacing:0;width:100%;text-align:left;font-size:14px}}
td,th{{padding:12px 10px;white-space:nowrap;border-bottom:1px solid #e3eaf0}}th{{position:sticky;top:0;background:#e3ecf4}}
th small{{display:block;color:#46617a;font-size:11px;font-weight:500}}td:nth-child(9),td:nth-child(10),td:last-child{{white-space:pre-wrap;overflow-wrap:anywhere;min-width:130px}}
tr:hover{{background:#f2f9ff}}b{{display:inline-block;color:#517088}}
.edit,.matched{{background:#edfbf7}}.edit b,.matched b{{color:#087465}}
.failed,.blocked{{background:#fff2eb}}.blocked b,.failed b,.bad,ul{{color:#ad361c}}
details{{padding:11px 18px;margin-top:16px}}summary{{cursor:pointer}}code{{overflow-wrap:anywhere}}
footer{{margin:14px 0;color:#46617a}}@media(max-width:680px){{section{{grid-template-columns:1fr 1fr}}}}
@media print{{div{{overflow:visible;max-height:none}}table{{font-size:8pt}}td,th{{padding:5px;white-space:normal}}}}
</style>
<header><small>PROFACE GUARD　 /　 OFFLINE REVIEW</small><h1>{title}</h1><p>{e(sample)}</p>{badge}</header>
<main><section><article>已列字段 · Fields<strong>{len(lines)}</strong></article>
<article>{'拟改 · Planned' if stopped else '修改 · Edits'}<strong>{report["changes"]}</strong></article>
<article>保留 · Keep<strong>{report["kept"]}</strong></article>
<article>问题 · Issues<strong class="{'bad' if error_count else ''}">{error_count}</strong></article></section>
<ul>{faults}</ul><div><table><thead><tr>{head}</tr></thead><tbody>{''.join(lines)}</tbody></table></div>
<details {'open' if excluded else ''}><summary>未覆盖 · Excluded ({len(report.get('excluded', []))})</summary><ol>{excluded}</ol></details>
<details><summary>校验记录 · Evidence</summary>{trace}</details>
<footer>仅核对已列字段。请另核脚本、间接寻址、联锁及设备行为。<br>
Decoded fields only. Review scripts, indirect references, interlocks and machine behavior separately.</footer></main></html>"""


def save_reports(folder, report):
    folder = Path(folder)
    output(folder / "report.json", json_bytes(report))
    output(folder / "report.html", html_report(report).encode())
