# MCP 工具与权限 / Proface Guard MCP tools

[中文](../README.md) · [English](../README.en.md) · [配置 / Setup](setup.md#codex) · [结果字段 / Report fields](reference.md#review-results)

Proface Guard implements local [MCP tools over stdio](https://modelcontextprotocol.io/specification/2025-06-18/server/tools) using protocol `2025-06-18`. Each catalog below is the JSON-RPC **result** of `tools/list`, without a request ID or envelope. It can be reviewed offline. The actual session determines which tools are available.

| 模式 / Mode | Server arguments after `serve --root <workspace>` | Catalog | PRX |
| --- | --- | --- | --- |
| 便携 / Portable | `--portable` | [10 tools](tools-portable.json) | None |
| 默认 / Default | No extra arguments | [13 tools](../tools.json) | Read a trusted saved copy with native support |
| 显式启用 / Opt-in | `--allow-write` | [16 tools](tools-with-write.json) | Also create a new, verified copy after review |

`guard_doctor`、`guard_address`、`guard_consistency_check` 和 `guard_report` 只返回信息。其他工具会在工作目录中新增文件或目录。便携版不能接收 `project` 参数。默认版不能生成 PRX。兼容的 Windows 原生环境仍是导出和工程核验的前提。服务不会连接设备或开放网络端口。请确认客户端会将哪些信息发送给模型。

`guard_doctor`, `guard_address`, `guard_consistency_check` and `guard_report` are marked read-only. All other tools can create files. Use a private workspace, supply relative paths and choose fresh outputs. A model may send arguments and results to its provider. Keep production data out of issue reports.

## 核对公开清单 / Inspect the catalog

~~~sh
python -I guard.py tools
python -I guard.py tools --portable
python -I guard.py tools --allow-write
~~~

以上命令只打印清单并退出，不更改服务权限。工具名、参数、必填项与操作提示见 [Python 定义](../proface_guard/catalog.py)。默认模式在有原生支持时仍可导出工程清单。运行时请先查 `guard_doctor.mode` 和 `native_ready`。

The three commands print schemas without starting a server. For the MCPB distribution, [manifest.json](../manifest.json) declares the ten portable tools and startup arguments. [server.json](../server.json) describes that exact download and its SHA-256. Publishing metadata here makes no claim of inclusion in any registry or third-party certification.

## 一次本地会话 / Local session

使用完整安装的虚拟环境启动。`workspace` 必须事先存在。macOS 和 Linux 用 `.venv/bin/python`。客户端通常替你完成初始化。

~~~powershell
.\.venv\Scripts\python.exe -I -X utf8 guard.py serve --root workspace
~~~

Send one JSON object per line. Wait for the initialization reply before sending the initialized notification. This example creates a synthetic tutorial and an additional report under `trial-check`. Use new folder names if you run it again.

~~~jsonl
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"local-review","version":"1"}}}
{"jsonrpc":"2.0","method":"notifications/initialized"}
{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}
{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"guard_doctor","arguments":{}}}
{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"guard_address","arguments":{"driver":"MITFXETH","raw":"[PLC1]X10","width":1}}}
{"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":"guard_demo","arguments":{"folder":"trial","zh":true}}}
{"jsonrpc":"2.0","id":6,"method":"tools/call","params":{"name":"guard_preview","arguments":{"workbook":"trial/conflicts.xlsx","folder":"trial-check"}}}
{"jsonrpc":"2.0","id":7,"method":"tools/call","params":{"name":"guard_verify","arguments":{"workbook":"trial/changes.xlsx","observed":"trial/sample-readback.xlsx","folder":"trial-compare"}}}
~~~

| ID | 核对项 / Expected evidence |
| --- | --- |
| 1–3 | `serverInfo.version`, catalog for the chosen mode, `mode` and `native_ready` |
| 4 | `radix=8`, `decimal=8`, `normalized=[PLC1]X010` |
| 5 | Open `start_here` for the [G5 exercise](batch.md#trial). Expect `changes=6`, `blocked=3` in the intentionally broken sample and `mismatches=0` in the comparison |
| 6 | `isError=true`, `status=blocked`, `blocked=3`. Inspect `trial-check/report.html`. |
| 7 | `verification_kind=spreadsheet_comparison`, `mismatches=0` and `native_verified=false` |

Read `result.structuredContent` or parse the identical JSON in `result.content[0].text`. Handle protocol errors and `isError` before using any result. A blocked preview can still write reports. Preserve those files, fix the plan and preview into a new directory.

第 6 条请求故意触发拦截。打开报告查看 D220、D221 的双字重叠和 FX 的 X8。第 7 条只比对虚构表格。看到 `status=verified` 时仍需核对 `verification_kind` 与 `native_verified`。

## 批量操作 / Batch editing

运行上面的 `guard_demo` 后，用它返回的两份表练习。See [batch examples](batch.md) for the three map formats, conflict policy, precise selectors and independent checks. Use one argument object per call.

| Tool | Example arguments | Expected result |
| --- | --- | --- |
| `guard_import_map` | `{"workbook":"trial/inventory.xlsx","mapping":"trial/address-map.xlsx","folder":"via-map"}` | 2 address edits |
| `guard_bulk_plan` | `{"workbook":"trial/inventory.xlsx","folder":"via-rules","rules":{"node":"PLC1","offsets":{"D":120},"replacements":{"OK":"Ready"}}}` | 2 addresses and 1 caption |
| `guard_consistency_check` | `{"workbook":"via-rules/draft.xlsx","reference":"trial/address-map.xlsx"}` | 2 addresses covered. G5 has `missing_reference` and `needs_review=true`. |
| `guard_report` | `{"report":"via-map/report.json","view":"changes","limit":1}` | G2 and `next_offset=1` |

`guard_parts` exports a separate Parts workbook. Use `guard_part_edit` with that workbook or an explicit `edits` array. Only `guard_part_apply` writes those properties. A prior approval for addresses cannot authorize a property change. For `needs_review=true`, inspect related rows before setting `acknowledge_review=true`. Blocking errors cannot be acknowledged away.

`issue_count` 统计整份报告中有错误或待核原因的行数，再加整批错误数。同一行只计一次。`issue_rows` 最多展示 8 行。即使 `blocked=0` 或 `mismatches=0`，仍须检查 `needs_review`。只读旧报告不会重新核验工程。

`guard_report` pages row `results` and batch `errors` in parallel. Keep the same view, filters and limit. Use each `next_offset` until null, even if one list is empty. Only `total` and `results` are filtered. Across the whole report, `issue_count` counts each row with errors or review reasons once, plus `batch_errors`. Review rows can remain even with zero mismatches. The short summary shows up to eight `issue_rows`. Inspect `review_count`, `needs_review` and `report_status` even if no rows match. `recorded_kind` describes the saved file only. Messages are shortened for display. Use the local JSON for full text. Parsed addresses include `driver`, `width` and `radix`.

## 工程操作 / Native review

- `guard_export` reads a saved project and produces a new workbook. Review exclusions. Keep every row and enter changes only in G.
- `guard_preview` with `project` checks the plan against that source. Review the report with the engineer. An exact, current digest and explicit permission are both needed before `guard_apply`.
- `guard_blueprint` accepts the [GP-4601T example](../examples/starter.json) copied to the workspace. Review the expected actions, labels and positions before using `guard_compose`.
- Require a new file, successful native checks, `native_verified=true` and the matching `verification_kind`. For an edited copy require zero mismatches. Review unexamined fields, interlocks and device behavior independently.

预览摘要只能绑定某一份计划，客户端可以自行把摘要传回。需要独立人工复核时，保留默认 MCP 设置，按[工程操作说明](../README.md#用自己的-gp-pro-ex-工程)在本机手动执行最后一步。
