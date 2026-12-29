"""Small, self-contained audit reports. No external assets or dynamic HTML input."""
from html import escape
from pathlib import Path

from .diagnostics import finding_counts
from .files import output, json_bytes


def e(value):
    return escape("" if value is None else str(value), quote=True)


def _reference_note(row):
    """Show a compact, escaped comparison above the scrollable field table."""
    verdict = {"wrong": "错改 / Wrong", "omitted": "漏改 / Omitted",
               "uncovered": "缺依据 / Uncovered"}.get(row.get("reference_status"))
    if not verdict:
        return ""

    def short(text):
        return e(text[:70] + ("…" if len(text) > 70 else ""))

    new = short(row["new"]) if row["new"] else "留空保留 / Blank keeps old"
    target = (" · 目标 / Target <code>" + short(row["reference_target"]) + "</code>"
              if "reference_target" in row else "")
    return (f'<small class="difference">{verdict} · <code>{short(row["old"])}</code>'
            f' → <code>{new}</code>{target}</small>')


def _title(report):
    status = report["status"]
    kind = report.get("verification_kind")
    if status == "blocked":
        return "检查已拦截 / Blocked"
    if status == "preview":
        if kind == "spreadsheet_draft":
            return "批量修改草案 / Batch draft"
        if report.get("kind") == "properties":
            return "部件属性预览 / Property preview"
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
    counts = finding_counts(report)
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
    properties = report.get("kind") == "properties"
    if counts["review_count"]:
        caption = "已确认待核项 / Acknowledged" if report.get("review_acknowledged") else "需人工核对 / Review"
        badge += f'<span class="stamp unknown">{caption}　{counts["review_count"]}</span>'
    if report.get("held_owners"):
        badge += f'<span class="stamp unknown">冲突保留 / Held　{e(report["held_owners"])}</span>'
    if report.get("cross_area_count"):
        badge += f'<span class="stamp unknown">跨区 / D ↔ ZR　{e(report["cross_area_count"])}</span>'
    lines, highlights = [], []
    for r in report["rows"]:
        state = r["state"]
        if observed:
            state = "matched" if r.get("verified") else "failed"
        label = {"keep": "保留", "edit": "修改", "blocked": "拦截",
                 "matched": "相符", "failed": "不符"}[state]
        if stopped and state == "edit":
            state, label = "pending", "拟改"
        cell = f"G{r['row']}"
        values = (cell, r["screen"], r["part"], r["field"], r["driver"],
                  r["width"] if properties else r["width"] or "文字", r.get("radix", "—"), r["old"],
                  r["new"] or "—")
        cols = "".join(f"<td>{e(v)}</td>" for v in values[:-1])
        resolution = (f'<small class="resolved">→ {e(r["normalized"])}</small>'
                      if r.get("resolved_node") else "")
        cols += f"<td>{e(values[-1])}{resolution}</td>"
        if observed:
            cols += f'<td>{e(r.get("actual"))}</td>'
        warnings = [w["message"] + " · " + ", ".join(w["cells"]) for w in r.get("review", [])]
        notes = [*r["issues"], *warnings, r.get("held"), r.get("cross_area"), r.get("evidence"), r["note"]]
        notice = " · ".join(x for x in notes if x)
        if r.get("held") or warnings or r["issues"]:
            if len(highlights) < 40:
                highlights.append(f'<li><a href="#{cell}">{cell} · {e(r["key"])}</a>'
                                  f'{_reference_note(r)}　{e(notice[:260])}</li>')
            if not r["issues"] and not observed:
                state, label = "pending", "保留" if r.get("held") else "待核"
        lines.append(f'<tr id="{cell}" class="{state}"><td><b>{label}</b></td>{cols}<td>{e(notice)}</td></tr>')
    headings = ["状态", "行", "画面", "部件", "字段", "驱动", "位宽", "进制", "旧值", "新值"]
    if observed:
        headings.append("对照表值 · Compared" if table else "回读 · Actual")
    headings.append("说明 / Notes")
    terms = ["Status", "Row", "Screen", "Part", "Field", "Driver", "Bits", "Base", "Old", "New"]
    if properties:
        headings[3:7] = ["部件", "属性", "类型", "索引"]
        terms[3:7] = ["Part", "Property", "Type", "Index"]
    head = "".join(f"<th>{e(t)}<small>{terms[i] if i < len(terms) else ''}"
                   f"</small></th>" for i, t in enumerate(headings))
    faults = "".join(f"<li>{e(a)}</li>" for a in report.get("errors", []))
    excluded = "".join(f"<li>{e(a)}</li>" for a in report.get("excluded", []))
    issue_count = counts["issue_count"]
    hard_errors = report.get("mismatches", report["blocked"] + counts["batch_errors"])
    issue_style = "bad" if hard_errors else "caution" if issue_count else ""
    breakdown = ""
    if issue_count:
        label = "不符 · Mismatches" if observed else "拦截行 · Blocked rows"
        detail = report.get("mismatches", report["blocked"])
        breakdown = f'<small>{label} {e(detail)}<br>人工核对 · Review {counts["review_count"]}</small>'
    trace = ""
    reference = report.get("reference")
    map_info = report.get("mapping") or reference
    context = ""
    if reference and "proposed_changes" in reference:
        warning = "caution" if reference["uncovered_changes"] else ""
        context = (
            '<article class="coverage"><b>独立点表核对 · Reference check</b>'
            f'<p>拟改 {e(reference["proposed_changes"])} Proposed · 有依据 {e(reference["covered_changes"])} Covered'
            f' · <b class="{warning}">'
            f'缺依据 {e(reference["uncovered_changes"])} Uncovered</b></p>'
            f'符合目标 {e(reference["matched_changes"])} Matched · 错改 {e(reference["wrong_changes"])} Wrong'
            f' · 漏改 {e(reference["omitted_changes"])} Omitted'
            '<small>拟改按有效的新旧值差异统计，含因冲突被拦截的修改。漏改单独计数。'
            ' / Proposed changes include valid changes blocked by conflicts. Omissions count separately.</small>'
            '</article>')
    elif not properties and not reference:
        context = '<p>未做独立核对 / No independent reference check.</p>'
    if map_info:
        context += (f'<p>点表 {e(map_info["input_rows"])} 行 · 清单匹配 {e(map_info["matched_fields"])} 项 · '
                    f'清单未覆盖 {e(map_info["unmatched_fields"])} 项（含保留项） / Inventory coverage</p>')
        if map_info.get("unassigned_labels"):
            samples = " · ".join(e(k) for k in map_info["unassigned_examples"])
            context += (f'<p>同名文字未关联 / Unassigned labels {e(map_info["unassigned_labels"])}'
                        f' · {samples}</p>')
        trace += f'<p>map_sha256 <code>{e(map_info["sha256"])}</code></p>'
    omissions = "".join(f"<li>{e(a)}</li>" for a in report.get("map_omissions", []))
    if omissions:
        context += f"<details open><summary>点表未处理 / Skipped</summary><ol>{omissions}</ol></details>"
    if highlights:
        context += ('<details open><summary>定位到单元格 · 前 40 条 / Jump to cell</summary>'
                    f'<ol>{"".join(highlights)}</ol></details>')
    if faults:
        context += f'<p class="bad">整批错误 / Batch errors · {len(report["errors"])}</p>'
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
tr:target{{background:#ffedab;outline:2px solid #b26a00}}tr{{scroll-margin-top:75px}}
ol{{max-height:230px;overflow:auto;line-height:1.85}}a{{color:#075d50;font-weight:650}}
li{{overflow-wrap:anywhere}}.difference{{display:block;font-size:14px;font-weight:600;color:#163a55}}
.difference code{{background:#edf2f6;padding:2px 4px;white-space:pre-wrap}}
td:last-child{{max-width:340px;min-width:200px}}details+div{{margin-top:12px}}
main{{margin:0 4vw 30px}}section{{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:-17px 0 22px}}
article,details,div{{background:white;border:1px solid #dce5ed;border-radius:10px}}
article{{padding:14px 18px;color:#435f75}}strong{{display:block;font-size:29px;color:#0b756b}}
.caution{{color:#885300}}article small{{display:block}}
.coverage p{{margin:4px 0;font-size:18px;color:#122f44}}.coverage small{{display:block;margin-top:6px}}
div{{overflow:auto;max-height:64vh}}table{{border-spacing:0;width:100%;text-align:left;font-size:14px}}
td,th{{padding:12px 10px;white-space:nowrap;border-bottom:1px solid #e3eaf0}}th{{position:sticky;top:0;background:#e3ecf4}}
th small{{display:block;color:#46617a;font-size:11px;font-weight:500}}td:nth-child(9),td:nth-child(10),td:last-child{{white-space:pre-wrap;overflow-wrap:anywhere;min-width:130px}}
tr:hover{{background:#f2f9ff}}b{{display:inline-block;color:#517088}}
.edit,.matched{{background:#edfbf7}}.edit b,.matched b{{color:#087465}}
.failed,.blocked{{background:#fff2eb}}.blocked b,.failed b,.bad,ul{{color:#ad361c}}
details{{padding:11px 18px;margin-top:16px}}summary{{cursor:pointer}}code{{overflow-wrap:anywhere}}
footer{{margin:14px 0;color:#46617a}}@media(max-width:680px){{
section{{grid-template-columns:repeat(2,minmax(0,1fr))}}article{{padding:12px;overflow-wrap:anywhere}}
ol{{padding-left:22px}}header h1{{font-size:25px}}.stamp + .stamp{{margin-left:0}}}}
@media print{{div{{overflow:visible;max-height:none}}table{{font-size:8pt}}td,th{{padding:5px;white-space:normal}}}}
</style>
<header><small>PROFACE GUARD　 /　 OFFLINE REVIEW</small><h1>{title}</h1><p>{e(sample)}</p>{badge}</header>
<main><section><article>已列字段 · Fields<strong>{len(lines)}</strong></article>
<article>{'无行错误的修改 · Edits without row errors' if stopped else '修改 · Edits'}<strong>{report["changes"]}</strong></article>
<article>保留 · Keep<strong>{report["kept"]}</strong></article>
<article>问题 · Issues<strong class="{issue_style}">{issue_count}</strong>{breakdown}</article></section>
{context}<ul>{faults}</ul><div><table><thead><tr>{head}</tr></thead><tbody>{''.join(lines)}</tbody></table></div>
<details {'open' if excluded else ''}><summary>未覆盖 · Excluded ({len(report.get('excluded', []))})</summary><ol>{excluded}</ol></details>
<details><summary>校验记录 · Evidence</summary>{trace}</details>
<footer>仅核对已列字段。请另核脚本、间接寻址、联锁及设备行为。<br>
Decoded fields only. Review scripts, indirect references, interlocks and machine behavior separately.</footer></main></html>"""


def save_reports(folder, report):
    folder = Path(folder)
    output(folder / "report.json", json_bytes(dict(report, **finding_counts(report))))
    output(folder / "report.html", html_report(report).encode())
