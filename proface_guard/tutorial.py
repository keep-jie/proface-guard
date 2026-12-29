"""Offline exercises backed by actual Guard reports, with no external resources."""
from html import escape

from . import __version__
from .address import require
from .files import output

# (report directory, proposed changes, independent evidence)
CASES = (
    ("uncovered", "label-wrong.xlsx", "address-map.xlsx"),
    ("wrong", "label-wrong.xlsx", "field-map.xlsx"),
    ("omitted", "label-blank.xlsx", "field-map.xlsx"),
    ("matched", "label-ready.xlsx", "field-map.xlsx"),
)
GUIDES = ("index.html", "index.en.html", "feedback.txt")
FEEDBACK = f"""Proface Guard v{__version__}  /  10 分钟试用 · Offline trial

只写虚构例子。不要附工程、点表、截图、路径、日志、账号或公司信息。
Use synthetic data only. No files, screenshots, paths, logs, accounts or company details.
这里不会上传任何内容。愿意公开反馈时，可手动复制以下简短回答。
Nothing is sent. Optionally copy your short answers into a public issue.

版本和方式 / Version and method    v{__version__}  (browser only / CLI / MCP / retest)
用时 / Minutes
第一处卡住的步骤 / First unclear step    (1 / 2 / 3 / none)
预期 / Expected
实际 / Observed
愿意复测 / Would try again    (yes / no)

https://github.com/keep-jie/proface-guard/issues/new?template=trial.md
"""

STYLE = """
*{box-sizing:border-box}body{margin:0;background:#f3f6f9;color:#162f45;
font:16px/1.62 "Segoe UI","Microsoft YaHei",sans-serif}
nav,main,footer{max-width:960px;padding:0 22px;margin:auto}
nav{display:flex;align-items:center;gap:12px;padding-block:16px;font-size:14px}
nav b{letter-spacing:1.1px}nav a{margin-left:auto}
a{color:#07695f;text-decoration-thickness:1px;text-underline-offset:4px;font-weight:600}
a:hover{text-decoration-thickness:2px}:focus-visible{outline:3px solid #db8500;outline-offset:3px}
header{background:#102e47;color:white;border-radius:14px;padding:25px 30px}
header b{font-size:14px;color:#8de5d4;letter-spacing:1px}
h1,h2,p{margin:0}h1{font-size:clamp(24px,4vw,34px);line-height:1.3;margin:6px 0}
header p{color:#dfecf6}h2{font-size:21px;line-height:1.4}
section{margin-top:16px;padding:22px 28px;background:white;border:1px solid #dce5ec;border-radius:14px}
.step{display:flex;align-items:center;gap:12px;margin-bottom:10px}
.step b{border-radius:7px;background:#e0f5f1;color:#075d50;padding:4px 10px}
.step small{margin-left:auto;white-space:nowrap;color:#506881}
.actions{display:flex;gap:8px 18px;align-items:center;flex-wrap:wrap;margin:14px 0}
.actions a:first-child{padding:7px 14px;border-radius:7px;color:white;background:#086958;text-decoration:none}
.actions a:first-child:hover{background:#054d45}
details{border-top:1px solid #e3eaf0;padding-top:10px}summary{cursor:pointer;font-weight:600;color:#224b6b}
details p{margin-top:8px}code{font:600 .93em/1.4 Consolas,monospace;color:#133c58}
.cases{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin:14px 0}
article{border:1px solid #dce5ec;border-radius:9px;padding:15px;min-width:0}
article b{display:block;font-size:18px}article p{font-size:14px;margin:6px 0}
article a{display:inline-block;margin-right:10px;font-size:14px}
.warn{color:#9d361b}.ok{color:#066352}.hint{color:#825000}
aside,footer{color:#425f76;font-size:14px}aside{padding:16px 4px}footer{padding-bottom:36px}
@media(max-width:650px){nav,main,footer{padding-inline:12px}.cases{grid-template-columns:1fr}
header,section{padding:18px}.step{gap:8px}h2{font-size:18px}body{font-size:15px}nav b{letter-spacing:0}}
"""


def _guide(cases, zh):
    def t(chinese, english):
        return chinese if zh else english

    def step(number, minutes, title):
        return (f'<div class="step"><b>0{number}</b><h2>{title}</h2>'
                f'<small>{minutes} {t("分钟", "min")}</small></div>')

    def link(path, title):
        return f'<a href="{path}">{title}</a>'

    def counts(report):
        return (f'{t("拦截", "Blocked")} {report["blocked"]} · '
                f'{t("待核", "Review")} {report["review_count"]}')

    partial = cases["uncovered"]
    ref = partial["reference"]
    titles = {"wrong": t("错改", "Wrong"), "omitted": t("漏改", "Omitted"), "matched": t("相符", "Match")}
    cards = []
    for name, book, _ in CASES[1:]:
        case = cases[name]
        value = escape(case["rows"][3]["new"]) or t("留空", "blank")
        color = "ok" if name == "matched" else "warn"
        cards.append(f'<article><code>G5 · {value}</code><b class="{color}">{titles[name]}</b>'
                     f'<p>{counts(case)}</p>{link(name + "/report.html#G5", t("定位 G5", "View G5"))}'
                     f'{link(book, t("草案", "Draft"))}</article>')

    return f"""<!doctype html>
<html lang="{t('zh-CN', 'en')}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline'">
<title>Proface Guard · {t("批量改址练习", "Batch editing exercise")}</title>
<style>{STYLE}</style></head><body>
<nav><b>PROFACE GUARD</b> v{__version__}
{link("index.en.html", "English") if zh else link("index.html", "简体中文")}</nav>
<main><header><b>{t("10 分钟  /  离线练习", "10 MIN  /  OFFLINE EXERCISE")}</b>
<h1>{t("批量改址后，哪些修改还要核对？", "Which edits still need review?")}</h1>
<p>{t("直接用浏览器读报告。全程使用虚构数据，没有打开 PRX 工程或连接设备。",
      "Read the reports in your browser. All data is synthetic. No PRX project or equipment was accessed.")}</p>
</header>
<section>{step(1, 2, t("找出三行拦截", "Find three blocked rows"))}
<p>{t("计数值从 D220 开始，预设值写入 D221。两个起始地址不同，为什么仍有冲突？",
      "The counter starts at D220 and the preset starts at D221. Why do they conflict?")}</p>
<div class="actions">{link("blocked/report.html", t("查看冲突报告", "Open conflict report"))}
{link("preview/report.html", t("对比修正结果", "See corrected preview"))}
{link("conflicts.xlsx", t("原始练习表", "Practice workbook"))}</div>
<details><summary>{t("查看答案与修正方法", "Show explanation and fix")}</summary>
<p>{t("G2 的 32 位值占用 D220 和 D221，与 G3 重叠。G6 在 FX 驱动下按八进制读 X 地址，X8 无效。",
      "G2 spans two words, D220 and D221, overlapping G3. FX uses octal X addresses, so G6 cannot use X8.")}</p>
<p>{t("在副本把 G3 改为 [PLC1]D230，G6 改为 [PLC2]X10。修正后有 6 处修改、1 项保留。",
      "On a copy set G3 to [PLC1]D230 and G6 to [PLC2]X10. Expect six edits and one retained field.")}</p>
</details></section>
<section>{step(2, 4, t("核对两列地址表", "Check a two-column address list"))}
<p>{t("这份新草案改了 G2、G3 两个地址，还改了 G5 的亮灯文字。零拦截能证明三处都有依据吗？",
      "A new draft changes addresses G2 and G3 and the lamp caption G5. Does zero blocked mean all three are supported?")}</p>
<div class="actions">{link("uncovered/report.html", t("查看两列核对结果", "Open two-column check"))}
{link("address-map.xlsx", t("两列地址表", "Address list"))}
{link("label-wrong.xlsx", t("三处修改的草案", "Draft with three edits"))}</div>
<details><summary>{t("查看缺依据的那一格", "Reveal the unsupported edit")}</summary>
<p><b class="hint">{counts(partial)} · {t("有依据", "Covered")} {ref["covered_changes"]}/{ref["proposed_changes"]}</b></p>
<p>{t("两列点表只提供地址，无法判断 G5 从 OK 改为“故障”是否正确。先找独立的文字要求。",
      "The address list cannot justify changing G5 from OK to 故障 (Fault). Check an independent caption specification.")}</p>
</details></section>
<section>{step(3, 4, t("用五列明细查错改与漏改", "Check the caption against five columns"))}
<p>{t("独立明细指定了画面、部件、字段、旧值和新值。B1 的 SL_0002 亮灯文字要求由 OK 改为 Ready。",
      "The independent list gives screen, part, field, old and new values. B1 / SL_0002 requires OK to become Ready.")}</p>
<div class="cases">{''.join(cards)}</div>
<p>{t("G5 留空会保留 OK。只有明细明确要求修改时，才能判定为漏改。",
      "Leaving G5 blank keeps OK. It counts as an omission because the reference explicitly requires a change.")}</p>
<div class="actions">{link("field-map.xlsx", t("查看五列明细", "Open field list"))}
{link("comparison/report.html", t("第一步的模拟回读对比", "Step 1 simulated comparison"))}</div>
</section>
<aside>{t("报告是静态快照。修改练习表后，用 guard_preview 指定独立点表并输出到新目录。表格相符仍需另做工程回读。",
          "Reports are snapshots. After editing a copy, rerun guard_preview with the reference in a new folder. Project readback is a separate check.")}</aside>
</main><footer>{link("feedback.txt", t("可选反馈模板", "Optional feedback form"))}
　{t("只记录步骤和预期差异。请勿附真实工程、点表或截图。不会自动提交。",
     "Describe the step and expected result. No project files, real data or screenshots. Nothing is sent.")}</footer>
</body></html>"""


def write_guide(folder, cases):
    for name, _, _ in CASES:
        report = cases[name]
        label = report["rows"][3]
        blocked = name in ("wrong", "omitted")
        require(label["row"] == 5 and label["reference_status"] == name
                and report["status"] == ("blocked" if blocked else "preview")
                and report["blocked"] == int(blocked) and report["review_count"] == int(name == "uncovered")
                and report["reference"]["matched_changes"] == (3 if name == "matched" else 2)
                and report["native_verified"] is False, "G5 exercise self-check failed")
    output(folder / "index.html", _guide(cases, True).encode())
    output(folder / "index.en.html", _guide(cases, False).encode())
    output(folder / "feedback.txt", FEEDBACK.encode("utf-8-sig"))
