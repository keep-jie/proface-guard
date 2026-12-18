# 驱动、点表与验收 / Reference

[中文](../README.md) · [English](../README.en.md) · [Setup](setup.md)

## Address profiles

These profiles were exercised on separately generated offline GP-4601T projects using the targeted GP-Pro EX build. The named areas are a subset. Driver-specific device limits, alternate table modes and controller settings may be more restrictive. The native preview asks the installed driver parser to confirm each edited address, including both words of a 32-bit field.

| Driver | Channel ID | Bit areas | Word areas |
| --- | ---: | --- | --- |
| MIT_QETH | 131076 | X/Y/B hex, M decimal | D/R/ZR decimal, W hex |
| MIT_SLMP | 131085 | X/Y/B hex, M decimal | D/R/ZR decimal, W hex |
| MITFXETH | 131083 | X/Y octal, M decimal | D/R decimal |
| MOD_GRE | 2555905 | six digits, tables 0 and 1 | six digits, tables 3 and 4 |
| MOD_TCPM | 196609 | six digits, tables 0 and 1 | six digits, tables 3 and 4 |

Use `[device]address` throughout. The Mitsubishi word-bit suffix is one hexadecimal digit, for example `[PLC1]D12.F`. `[PLC1]X10` is decimal 16 on Q/SLMP, decimal 8 on FX. `[PLC1]M10` is decimal 10 for these Mitsubishi profiles. A Modbus reference includes a table digit and a five-digit one-based index from 00001 to 65536. Word and bit tables remain distinct. The tool treats Mitsubishi X and Modbus tables 1/3 as inputs.

~~~powershell
.\guard.cmd address MITFXETH "[PLC1]X7" 1 --offset 1
.\guard.cmd address MIT_SLMP "[PLC1]D19.A" 1 --offset 1
.\guard.cmd address MOD_TCPM "[PLC1]400001" 32
~~~

`--offset` adds a decimal count of device numbers, retaining the word-bit suffix. These commands do not access a controller or verify a hardware-specific address limit.

## Changes.xlsx

使用导出的模板。保留 `Changes`、`Source` 两个可见页签和原有字段。新值写在 G 列，地址用文本格式。定位键为画面、部件和槽位三项，不能按名称或行号猜测。

| Column | Chinese | Rule |
| --- | --- | --- |
| A · screen | 画面 | B1 for Base 1, W1 for Window 1 |
| B · part | 部件 | Exact part ID or `@` and the original zero-based position for an unnamed part |
| C · field | 字段 | Exact slot name from the export |
| D · driver | 驱动 | Exact profile for addresses, blank for text |
| E · width | 位宽 | 1, 16 or 32 for addresses, 0 for text |
| F · old | 旧值 | Value from the source, preserved as text |
| G · new | 新值 | Only editable value. Blank keeps F. Whitespace-only replacement labels are rejected |
| H · note | 备注 | Review context, never executed |

`word_address` and `bit_address` are the primary bindings. `base_address` is a separate arithmetic operand. `lamp_bit_address` and `lamp_word_address` represent indications. `interlock_address` is read-only. `text`, `label_0` and `label_1` are direct strings. References to shared strings are excluded. For static text, the planner measures native reflow in memory. It records allowed single-line width changes on Base screens, checks horizontal bounds and blocks an increase in intersection area with other decoded non-decorative parts. This does not detect all clipping or visual issues. Review fonts, button labels and layering in the editor.

A plain workbook may have only `Changes` for spreadsheet-only planning. A source-bound operation requires the `Source` sheet with `project_sha256` and the exact source fingerprint. Use the exact eight headers in English or Chinese. No formulas, merged cells, empty intervening rows, hidden rows or columns, external links, macros or additional objects. At most 50,000 records, 2,048 characters per text value, 16 MiB compressed and 48 MiB expanded. Close filtered views and save as plain XLSX before import.

## Verification contract

1. The inventory derives a driver ID from each non-internal channel. Unknown drivers, missing records, stale old values and duplicate identities prevent application. Read the list of excluded controls before interpreting the coverage.
2. Address changes stay on the same PLC and area. A collision is checked against the proposed final map, including retained fields. Shared identical references can remain shared. Two distinct signals cannot merge automatically. Double words occupy two consecutive registers. A whole-word binding overlaps every bit of that word.
3. `preview --project` reopens a temporary copy. The SHA-256 digest binds the source and change plan. A blocked or empty plan cannot be applied. Existing destinations are never overwritten.
4. `apply` replans from the saved files, writes to a temporary directory, runs GP-Pro EX diagnostics and reopens the result in a new worker process. It compares inventoried values, untouched fields and decoded hardware, screen identities, part geometry, switch actions, constants, labels and state colors. Native errors, warnings or unexpected differences prevent publication. Preflight errors can stop before a report directory is created.
5. A successful apply creates `verified.prx`, `report.json` and `report.html`. A successful `compose` creates `verified.prx` and `composition.json`. `verify plan.xlsx actual.xlsx report-dir` compares two workbooks by slot. In the second workbook `old` holds the observed value and `new` must be empty. This comparison alone is not proof of a native save.

### Scope and limitations

The adapter uses a narrow set of version-specific editor internals. It does not certify the vendor file format or all project contents. Excluded parts, alarms, script references, indirect addressing, internal devices, symbols, extended states and secondary aliases may contain undisclosed collisions. The adapter does not validate live wiring, PLC logic, physical limits or machine behavior. Keep originals and review changes offline with a qualified engineer.

The GP-4601T composer accepts the strict structure in [starter.json](../examples/starter.json), one `PLC1` channel, up to 32 Base screens and 100 supported objects per screen. For a word switch, use `write` with a constant or `add` / `subtract` with an explicit base word and a non-negative 16-bit step up to 32767. Arithmetic uses binary format. See the manufacturer's [Word Switch settings](https://www.pro-face.com/otasuke/files/manual/gpproex/new/refer/mergedProjects/switch/switch_sg_wordswfeature.htm). Fresh colored switches and lamps use editable graphics from the local parts library. The two state fills and the frame are checked separately. Existing project artwork is not replaced by this workflow.

CLI exit codes are 0 for success, 1 for failed or blocked comparisons, 2 for invalid input or execution errors and 3 for an unavailable adapter when `doctor --native-required` is requested.
