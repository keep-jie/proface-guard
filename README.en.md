# Proface Guard · Offline Pro-face HMI review and MCP server

[![CI](https://github.com/keep-jie/proface-guard/actions/workflows/ci.yml/badge.svg)](https://github.com/keep-jie/proface-guard/actions/workflows/ci.yml)
[![MIT](https://img.shields.io/badge/license-MIT-087D72)](LICENSE)
[简体中文](README.md) · [Download v0.2.1](https://github.com/keep-jie/proface-guard/releases/tag/v0.2.1) · [Tool catalog](tools.json) · [47-second walkthrough · v0.1.0](https://github.com/keep-jie/proface-guard/releases/download/v0.1.0/proface-guard-demo-v0.1.0.mp4)

**Catch PLC address conflicts before editing a GP-Pro EX project.** Review Excel changes to HMI addresses and labels with a CLI, a local Model Context Protocol (MCP) server or a Codex Skill. Spreadsheet review works without GP-Pro EX. A compatible Windows installation can also create a new PRX copy and reopen it to check each decoded field. No PLC or panel connection.

**v0.2.1**　Review flags remain visible even when no rows are blocked. If a reference covers two addresses but leaves a caption unconfirmed, the report points to the caption cell. Use an independent field list to distinguish wrong targets from omissions and page through batch errors.

[Import a point list or draft a batch](docs/batch.md). Check split references, keep conflicting fields, compare against an independent map, or edit supported switch steps, stock colors and positions in a separate pass.

**Why would D220 collide with D221?** A 32-bit counter moved from D100 to D220 occupies both words. If another 16-bit preset moves to D221, Guard flags both fields and blocks the batch. The third flagged row below uses X8, an invalid octal FX input.

| Goal | Start here | Requirements |
| --- | --- | --- |
| 10-minute trial without installation | [Download the sample workbooks and reports](https://github.com/keep-jie/proface-guard/releases/download/v0.2.1/proface-guard-samples-v0.2.1.zip), extract the entire ZIP and open `index.en.html` | Browser |
| Try ten tools with an assistant | [Install the portable MCPB](docs/portable.md) | A Python-capable MCPB client and Python 3.11+ |
| Use Codex or work with PRX files | [Download the full ZIP](https://github.com/keep-jie/proface-guard/releases/download/v0.2.1/proface-guard-v0.2.1.zip) and follow [setup](docs/setup.md) | Python 3.11+, plus GP-Pro EX 4.09.450 for PRX |
| Install offline | [Download the offline ZIP](https://github.com/keep-jie/proface-guard/releases/download/v0.2.1/proface-guard-v0.2.1-offline.zip), extract it and run `install-offline.cmd` | Windows with Python 3.11+ already installed. Includes three Python dependencies |

**Start with the lamp caption in G5.** Compare the same edit against two sources. An address list cannot confirm the caption. A field list can identify a wrong or missing caption. [Reproduce the four outcomes](docs/batch.md#trial) · [Share the first confusing step](https://github.com/keep-jie/proface-guard/issues/new?template=trial.md). Use synthetic data only.

![Sample review showing two fields sharing a word and an invalid FX input](docs/demo.png)

## Decode an address with just Python

Run these commands next to `guard.py` in the extracted full ZIP. They need only the Python standard library. Use `py -3` on Windows or `python3` on macOS and Linux if needed.

~~~sh
python -I guard.py address MIT_SLMP "[PLC1]X10" 1
python -I guard.py address MITFXETH "[PLC1]X10" 1
python -I guard.py tools
~~~

The same `X10` means decimal **16** for SLMP and **8** for FX. The third command prints the default MCP `tools/list` result without starting the server or changing its configuration.

## MCP Tools

With Codex CLI installed, run `.\install.cmd --codex` on Windows. For existing installations see [upgrade steps](docs/setup.md#upgrading-to-v021). Restart your client and try the prompt below. See [manual stdio configuration](docs/setup.md#codex) for other clients.

> Use $proface-guard to check the installation and create a tutorial in a new folder called trial. Explain why D221 and X8 were blocked and identify which cells to edit. Use synthetic data only.

> Use $proface-guard to import trial/address-map.xlsx against trial/inventory.xlsx into trial-import, show the two G cells and check the draft against the map. Stop at review.

| Tool | Purpose | Local effects |
| --- | --- | --- |
| `guard_doctor` | Report version, mode and native support | Status only |
| `guard_address` | Decode Mitsubishi or Modbus addresses with an explicit driver and width | Returns radix and address details |
| `guard_demo` | Generate synthetic conflicts and four G5 caption checks | Open the returned `start_here` guide and local reports |
| `guard_preview` | Check inventory, old values, radix, retained fields and overlaps | New HTML and JSON reports |
| `guard_verify` | Compare two spreadsheets | New reports, always `native_verified=false` |
| `guard_blueprint` | Preview GP-4601T controls and layout | New JSON preview |
| `guard_bulk_plan` | Apply offsets, text rules and exclusions to an inventory | Draft and reports |
| `guard_import_map` | Match pairs, station/axis data or exact slots | Draft and coverage evidence |
| `guard_consistency_check` | Check proposed values against an independent map | Read-only results |
| `guard_report` | Page through changes, conflicts, retained or flagged cells | Reads a saved report |
| `guard_export` | Read supported fields from a trusted PRX with the native adapter | New Excel inventory |
| `guard_parts` | Export supported properties of a trusted PRX | Separate Parts workbook |
| `guard_part_edit` | Probe steps, direction, position and stock colors on a temporary copy | Reports, no PRX output |
| `guard_apply` | Apply a reviewed plan to a copy and reopen it | New PRX and reports, opt-in |
| `guard_compose` | Create a project from a reviewed blueprint and reopen it | New PRX and verification record, opt-in |
| `guard_part_apply` | Apply reviewed component changes and verify the reopened copy | New PRX and reports, opt-in |

[Portable mode](docs/tools-portable.json) offers the first **10** tools without PRX access. [Default mode](tools.json) offers **13** including PRX export, component inspection and project-backed previews. [All 16 tools](docs/tools-with-write.json) require `serve --allow-write`. Each mode can create files. Use relative paths in a private workspace and fresh outputs. A digest detects changed plans. Obtain human approval separately.

CI compares each catalog to a real stdio session. See the [MCP examples](docs/mcp.md), [extension manifest](manifest.json) and [portable package metadata](server.json). Check the [release hashes](https://github.com/keep-jie/proface-guard/releases/download/v0.2.1/SHA256SUMS.txt) and your client's data-sharing settings before use.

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

3. Check old and new values, excluded fields, interlocks and text width changes. Use the digest for the accepted plan. For `needs_review=true` inspect the flagged rows before adding `--acknowledge-review` to the write command.

~~~powershell
$plan = Get-Content -Raw -Encoding UTF8 .\review-01\report.json | ConvertFrom-Json
.\guard.cmd apply original.prx map.xlsx checked-01 --approve $plan.approval
Start-Process .\checked-01\report.html
~~~

4. Inspect `checked-01/verified.prx` and `report.json`. Guard rechecks the source and plan, writes to a temporary copy and reopens it in another process. It publishes a project only if decoded fields, layout and native checks agree. Review label fit, interlocks, indirect references and scripts separately in the editor. The vendor's Save As operation may change unexamined metadata such as file headers.

To try the entire native workflow without sharing a project, run `.\.venv\Scripts\python.exe -I tools\native_demo.py native-review`. This fixed tutorial creates two screens with ten parts, edits 13 fields and verifies all 24. It then changes four component properties, re-exports both inventories and checks that the first pass was preserved. It only takes a fresh output directory.

## Coverage

| Task | Supported scope |
| --- | --- |
| Driver identification | Native channel IDs for MIT_QETH, MIT_SLMP, MITFXETH, MOD_GRE and MOD_TCPM. Q and SLMP use hexadecimal X/Y, FX uses octal. M/D are decimal in these three Mitsubishi profiles. |
| Excel review | Screen, part, slot, driver, width and old value. Flags duplicate slots, mixed nodes, retained destinations, word bits and second-word collisions. |
| Field changes | Supported Base/Window direct numeric displays, switches, two-state lamps, arithmetic bases, static text and state labels. Interlocks are read-only. |
| New project | The [GP-4601T example](examples/starter.json) covers constants, 16-bit add/subtract, bit and word lamps, feedback, frames and numeric displays. Checks include action, constant, base word, colors and geometry. |
| Evidence | Local HTML and JSON with old, proposed and observed values, exclusions and errors. Native errors and warnings block publication. |

**Limits**　Use a Guard export and one of the [three supported mapping formats](docs/batch.md). Match other formats explicitly first. Groups, shared text, indirect addressing, scripts, complex states and unsupported drivers need separate review. Collision coverage is limited to inventoried fields. A verified read-back does not establish operational safety.

## Help improve Proface Guard

If Guard helped you catch an address mistake, star the repository or share a synthetic driver case. Include the driver ID, width, input and expected result. [Codex Skill](skills/proface-guard/SKILL.md) · [MCP setup issues](https://github.com/keep-jie/proface-guard/issues/new?template=mcp.md)

- [Setup and MCP](docs/setup.md) · [Driver and workbook reference](docs/reference.md) · [Contributing](CONTRIBUTING.md) · [Changes](CHANGELOG.md) · [Security](SECURITY.md)
- Use the [issue templates](https://github.com/keep-jie/proface-guard/issues/new/choose) with synthetic reproductions. Keep actual projects, spreadsheets, reports and vendor binaries private.

Independent community project. The C# adapter is based on [jkdodin2003/proface-gpproex-mcp](https://github.com/jkdodin2003/proface-gpproex-mcp) with attribution retained under MIT. See [NOTICE](NOTICE.md) and [LICENSE](LICENSE).
