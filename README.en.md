# Proface Guard

[![CI](https://github.com/keep-jie/proface-guard/actions/workflows/ci.yml/badge.svg)](https://github.com/keep-jie/proface-guard/actions/workflows/ci.yml)
[![MIT](https://img.shields.io/badge/license-MIT-087D72)](LICENSE)
[简体中文](README.md) · [Download v0.1.1](https://github.com/keep-jie/proface-guard/releases/tag/v0.1.1) · [v0.1.0 walkthrough · 47 seconds](https://github.com/keep-jie/proface-guard/releases/download/v0.1.0/proface-guard-demo-v0.1.0.mp4)

**Review Excel edits to Pro-face HMI addresses and labels, then reopen a new GP-Pro EX project to check the result.** Use the CLI directly or connect a local MCP client.

A 32-bit counter moved to D220 also occupies D221. A 16-bit preset moved to D221 conflicts even though the two starting addresses differ. Guard marks **both** fields and blocks the batch until you resolve the conflict.

![Synthetic point list with a double-word conflict and invalid FX input](docs/demo.png)

## What's new in v0.1.1

- **Detect missing records and changed old values.** New workbooks check the row count and A–F values. Sort entire rows and edit G. Older workbooks remain readable with an explicit warning when completeness is unknown.
- **Resolve device names against the project.** For example, an entry of `[plc1]D212` in G can resolve to a unique `PLC1` channel for native parsing. Moving to another PLC still blocks the plan.
- **Distinguish a table match from native read-back.** Integrations should check `verification_kind` and `native_verified`. [Report fields and compatibility](docs/reference.md#review-results)

## Try it with synthetic data

Use Python 3.11 or newer in a writable checkout. Versions 3.11–3.13 are tested. The installer creates a virtual environment and installs three hash-pinned Python dependencies. On Windows, double-click `install.cmd` or run these commands in PowerShell.

~~~powershell
.\install.cmd
.\guard.cmd doctor
.\guard.cmd demo review
Start-Process .\review\blocked\report.html
~~~

Use a new output directory each time. Open `review/conflicts.xlsx`, change G3 to `[PLC1]D230` and G6 to `[PLC2]X10`, save and close the workbook. Run `.\guard.cmd preview review\conflicts.xlsx review-fixed`. Expect six edits, one kept field and no blocked rows. On a copy of the corrected workbook, delete the retained field in row 7, then preview into a fresh directory. The batch should be blocked with a seven-versus-six record count. The tutorial uses a synthetic comparison workbook. A spreadsheet comparison alone cannot verify a PRX.

On Linux and macOS, run `python3 -I install.py` followed by `.venv/bin/python -I guard.py demo review`. The spreadsheet workflow and stdio server are portable.

## Review an actual project

The experimental native adapter needs a licensed local **GP-Pro EX 4.09.450** installation on Windows, PowerShell 7, .NET Framework 4.8 and matching fingerprints for 14 files. Use a saved, trusted, unencrypted local `.prx` copy. There is no panel transfer or controller communication feature.

1. Place a project copy named `original.prx` in a private workspace and export an inventory.

~~~powershell
.\guard.cmd doctor --native-required
.\guard.cmd export original.prx map.xlsx
~~~

2. Edit only column G (`new`) in `Changes`. Use explicit device names such as `[PLC1]M20`. Leave cells blank to keep existing values. Preserve every row, save and close Excel, then review the proposed edits.

~~~powershell
.\guard.cmd preview map.xlsx review-01 --project original.prx
Start-Process .\review-01\report.html
~~~

3. Check old and new values, excluded fields, interlocks and text width changes. When the preview is acceptable, use its digest for the exact plan.

~~~powershell
$plan = Get-Content -Raw -Encoding UTF8 .\review-01\report.json | ConvertFrom-Json
.\guard.cmd apply original.prx map.xlsx checked-01 --approve $plan.approval
Start-Process .\checked-01\report.html
~~~

4. Inspect `checked-01/verified.prx` and `report.json`. Guard rechecks the source and plan, writes to a temporary copy and reopens it in another process. It publishes a project only if decoded fields, layout and native checks agree. Review label fit, interlocks, indirect references and scripts separately in the editor. The vendor's Save As operation may change unexamined metadata such as file headers.

To try the entire native workflow without sharing a project, run `.\.venv\Scripts\python.exe -I tools\native_demo.py native-review`. This fixed tutorial creates two screens with ten parts, edits 13 fields and verifies all 24. It only takes a fresh output directory.

## Coverage

| Task | Supported scope |
| --- | --- |
| Driver identification | Native channel IDs for MIT_QETH, MIT_SLMP, MITFXETH, MOD_GRE and MOD_TCPM. Q and SLMP use hexadecimal X/Y, FX uses octal. M/D are decimal in these three Mitsubishi profiles. |
| Excel review | Screen, part, slot, driver, width and old value. Flags duplicate slots, mixed nodes, retained destinations, word bits and second-word collisions. |
| Field changes | Supported Base/Window direct numeric displays, switches, two-state lamps, arithmetic bases, static text and state labels. Interlocks are read-only. |
| New project | The [GP-4601T example](examples/starter.json) covers constants, 16-bit add/subtract, bit and word lamps, feedback, frames and numeric displays. Checks include action, constant, base word, colors and geometry. |
| Evidence | Local HTML and JSON with old, proposed and observed values, exclusions and errors. Native errors and warnings block publication. |

**Limits**　Use the exported Excel schema. Match unrelated customer tables explicitly first. Groups, shared text, indirect addressing, scripts, complex states and unsupported drivers need separate review. Collision coverage is limited to inventoried fields. A verified read-back does not establish operational safety.

## MCP and development

- Optionally run `.\install.cmd --codex` to install the [Skill](skills/proface-guard/SKILL.md) and restricted stdio MCP server. Seven tools are enabled by default, including local report and workbook creation. Two PRX creation tools are opt-in.
- [Setup and MCP](docs/setup.md) · [Driver and workbook reference](docs/reference.md) · [Contributing](CONTRIBUTING.md) · [Changes](CHANGELOG.md) · [Security](SECURITY.md)
- Use the [issue templates](https://github.com/keep-jie/proface-guard/issues/new/choose) with synthetic reproductions. Keep actual projects, spreadsheets, reports and vendor binaries private.

Independent community project. The C# adapter is based on [jkdodin2003/proface-gpproex-mcp](https://github.com/jkdodin2003/proface-gpproex-mcp) with attribution retained under MIT. See [NOTICE](NOTICE.md) and [LICENSE](LICENSE).
