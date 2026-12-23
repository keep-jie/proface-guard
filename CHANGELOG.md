# Changelog / 版本记录

## v0.1.2 · 2026-12-23

- 公开每个 MCP 工具的完整名称、参数、用途和文件写入范围。新增 `guard.py tools`，查看清单和解析单个地址只需 Python 标准库。
- 完整安装默认仍为 7 项工具。显式开启工程创建后有 9 项。新增 6 项工具的便携 MCPB，不含原生适配器，不能打开或生成 PRX。
- 新增可直接查看的虚构 Excel 点表、HTML 和 JSON 示例包。更新中英文上手文档和 Codex Skill，说明表格比对与工程回读的区别。
- Windows workspace checks reject reparse points on Python 3.11 as well as newer versions. The CLI and all three MCP catalogs share one definition. CI compares the catalogs to live stdio, rebuilds the portable bundle from pinned wheels and exercises the extracted extension.
- New portable MCPB and sample ZIP downloads. The full installation retains the original CLI, tool names, argument names, workbook format and default PRX creation restrictions. `guard_doctor` reports the MCP mode. No controller or panel transport is included.

## v0.1.1 · 2026-12-18

- 新点表校验 A–F 列和记录数，表格比对分别检查两侧。旧表仍可读，完整性未知时会提示。Excel 打印设置和 WPS 的空目录记录不会再触发误报。
- 设备名按唯一通道匹配，原生解析使用工程中的拼写。保留原始输入并在报告中显示解析后的地址。
- 表格相符与工程回读分开显示。兼容原有 JSON 状态，新增核验类型、清单完整性和原生核验标志。更新配套 Skill。
- Workbook review detects deleted or added records and changes to the original A–F values. Whole-row sorting and G edits are supported. The reader accepts old exports and explicitly reports unknown completeness. Excel print settings and empty WPS directory records are handled separately.
- Resolve PLC capitalization against a unique project device. Reject conflicting drivers, ambiguous identities and actual device changes.
- Table matches and native read-back have distinct evidence. Check `verification_kind`, `inventory_integrity` and `native_verified`. A table match still returns `status=verified` for existing integrations.

Use this version to read new exports. The v0.1.0 reader only understands the previous one-row Source sheet. Re-run project preview before applying any existing plan.

## v0.1.0 · 2026-12-18

First public preview. 首个公开测试版。

- Excel point-list export and review, bilingual headers, conflict reporting and offline HTML/JSON evidence.
- Five driver profiles with explicit radix and word-width rules. Covers double-word overlap, retained owners and word-bit aliases.
- Experimental GP-Pro EX 4.09.450 adapter for saved PRX copies. Supports direct addresses, labels, read-only interlock inventory and static text reflow checks.
- Two-screen GP-4601T blueprint with verified add/subtract base addresses, constants, two-state lamps, feedback, frame colors and digit-dependent sizing.
- Stdio MCP server, optional Codex Skill, isolated installer, local checks and a Windows/Linux CI matrix.
- Synthetic spreadsheet demo and a separate opt-in native rehearsal. No customer project or vendor runtime is bundled.

### Known limits

Only the documented areas, state counts and direct bindings are covered. Unsupported and complex fields require manual review. No live device functions. Native testing is performed separately on a local licensed installation. See [scope](docs/reference.md).
