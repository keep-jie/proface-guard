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

Use `[device]address` by default. The Mitsubishi word-bit suffix is one hexadecimal digit, for example `[PLC1]D12.F`. `[PLC1]X10` is decimal 16 on Q/SLMP, decimal 8 on FX. `[PLC1]M10` is decimal 10 for these Mitsubishi profiles. A Modbus reference includes a table digit and a five-digit one-based index from 00001 to 65536. Word and bit tables remain distinct. The tool treats Mitsubishi X and Modbus tables 1/3 as inputs.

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

## Batch inputs

See [batch editing](batch.md) for supported point lists, geometry, switch constants, scope and examples. Files used as external maps have one visible sheet. They are matched against a complete Changes inventory. The separate Parts workbook uses the same G-only convention with part type in D and original part index in E. Re-export from the exact copy being changed.

`resolve_short` expands bare G addresses using the device in F. `allow_d_zr` permits only D/ZR whole-word moves on MIT_QETH or MIT_SLMP with the same node and 16- or 32-bit width. Both default to false. Input order, policy, source and any independent reference are rechecked for a project write.

`review_count` counts distinct flagged fields. `needs_review` signals possible split references, command/feedback order changes, estimated label clipping or a changed arithmetic direction. Review warnings indicate a need for verification. They cannot prove process correctness. For a known-good external list pass `reference` to both preview and apply. Only covered fields are checked. `held_count` counts withdrawn proposals, while `held_owners` includes the affected retained owners too. Review the original draft report before a second preview.

With an independent reference, `proposed_changes` counts valid changes after normalization, including changes blocked by overlaps. It equals `covered_changes` plus `uncovered_changes`. Covered changes split into `matched_changes` and `wrong_changes`. A required change left at its old value counts separately as `omitted_changes`. Inventory counts include retained rows. A matching target may still conflict with another field.

Row `reference_status` is `matched`, `wrong`, `omitted`, `uncovered`, `kept` or `invalid`. Wrong and omitted values block. Uncovered changes raise a `missing_reference` review. Without a reference, the summary sets `reference_checked=false` and no independent target comparison is made. Older reports can lack these fields.

## Review results

从 v0.1.1 起，`Source` 保留工程哈希并增加清单版本、记录数和 A–F 摘要。始终用整行排序，只填写 G 列。删除、增加或替换字段会拦截整批。两表比对分别检查各自的清单。旧表无清单时，表内比对可能漏掉删行，请优先带原工程预览。原生操作仍要求工程指纹和项目内完整字段核对。修改、删除元数据或自行重算摘要会破坏检查依据。

The v1 inventory stores `inventory_version`, `inventory_count` and `inventory_sha256` after `project_sha256` on the visible Source sheet. It hashes the project fingerprint and sorted tuples of screen, part, field, driver, integer width and literal old value. G and H are excluded. Sort whole rows only. Reordering G alone can assign edits to the wrong fields. This is an accidental-edit check. Anyone with file access could regenerate or remove it. A workbook has no independent proof of origin.

| Result | Meaning |
| --- | --- |
| `inventory_integrity=matched` | A–F match their export record. This alone cannot verify project coverage. |
| `inventory_integrity=mismatch` | Changed record count or digest. Stop, restore the original export and re-enter the intended changes in G. |
| `inventory_integrity=unknown` | No inventory, including v0.1.0 or a removed Source sheet. Re-export or bind a legacy workbook with a valid project fingerprint to the original PRX. |
| `verification_kind=spreadsheet_preview` | Current rows only. The table digest cannot authorize a native write. |
| `verification_kind=spreadsheet_comparison` | Two workbooks compared by slot. Check `input_integrity.planned` and `input_integrity.observed`. A match retains `status=verified` for compatibility and always has `native_verified=false`. |
| `verification_kind=native_preview` | Checked against the source project. Review the status, exclusions and changes before using the new digest. |
| `native_readback` or `native_composition` | For successful native output require `native_verified=true`, `status=verified`, successful diagnostics and a new output file. |

自动化调用应同时读取 `status`、`verification_kind`、`native_verified` 和 `inventory_integrity`。即使 `blocked` 行数是 0，整表错误仍会让 `status` 变成 `blocked`。缺少新字段的旧报告不能据此认定已重开工程。

Known mismatches block the batch even when zero individual rows are marked. Invalid structures such as duplicate slots, broken metadata or forbidden workbook objects can fail before a report is created. The native preview separately checks the project even when the workbook inventory matches. Legacy exports still require the original project hash for native operations. v0.1.0 cannot read the new multi-row Source format. Re-run preview when upgrading.

设备名比较允许大小写差异，工程绑定时使用唯一通道的原名。比如 `[plc1]D212` 在工程中可解析为 `[PLC1]D00000212`。大小写变化本身不会修改地址。文字和部件 ID 仍区分大小写。

For table-only checks the first old spelling of each device is used for display. Bound edits use the unique project device name, validate the target through the native driver and compare decoded part properties after saving. Different devices, conflicting drivers and ambiguous project names are rejected. A case-only edit cannot change a read-only interlock. Blueprint creation still requires the explicit starter channel `PLC1`.

## Verification contract

1. The inventory derives a driver ID from each non-internal channel. Unknown drivers, missing records, stale old values and duplicate identities prevent application. Read the list of excluded controls before interpreting the coverage.
2. Address changes stay on the same PLC. Area changes are blocked by default, with the explicit D/ZR exception described above. A collision is checked against the proposed final map, including retained fields. Shared identical references can remain shared. Two distinct signals cannot merge automatically. Double words occupy two consecutive registers. A whole-word binding overlaps every bit of that word.
3. `preview --project` reopens a temporary copy. The SHA-256 digest binds the source and change plan. A blocked or empty plan cannot be applied. Existing destinations are never overwritten.
4. `apply` replans from the saved files, writes to a temporary directory, runs GP-Pro EX diagnostics and reopens the result in a new worker process. It compares inventoried values, untouched fields and decoded hardware, screen identities, part geometry, switch actions, constants, labels and state colors. Native errors, warnings or unexpected differences prevent publication. Preflight errors can stop before a report directory is created.
5. A successful apply or approved `part-edit` creates `verified.prx`, `report.json` and `report.html`. A successful `compose` creates `verified.prx` and `composition.json`. `verify plan.xlsx actual.xlsx report-dir` compares two workbooks by slot. In the second workbook `old` holds the observed value and `new` must be empty. This comparison alone is not proof of a native save.

### Scope and limitations

The adapter uses a narrow set of version-specific editor internals. It does not certify the vendor file format or all project contents. Excluded parts, alarms, script references, indirect addressing, internal devices, symbols, extended states and secondary aliases may contain undisclosed collisions. The adapter does not validate live wiring, PLC logic, physical limits or machine behavior. Keep originals and review changes offline with a qualified engineer.

The GP-4601T composer accepts the strict structure in [starter.json](../examples/starter.json), one `PLC1` channel, up to 32 Base screens and 100 supported objects per screen. For a word switch, use `write` with a constant or `add` / `subtract` with an explicit base word and a non-negative 16-bit step up to 32767. Arithmetic uses binary format. See the manufacturer's [Word Switch settings](https://www.pro-face.com/otasuke/files/manual/gpproex/new/refer/mergedProjects/switch/switch_sg_wordswfeature.htm). Fresh colored switches and lamps use editable graphics from the local parts library. The two state fills and the frame are checked separately. Existing project artwork is not replaced by this workflow.

CLI exit codes are 0 for success, 1 for failed or blocked comparisons, 2 for invalid input or execution errors and 3 for an unavailable adapter when `doctor --native-required` is requested.
