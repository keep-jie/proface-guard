# Proface Guard Portable · 离线点表检查

[下载 MCPB / Download](https://github.com/keep-jie/proface-guard/releases/download/v0.2.1/proface-guard-portable-v0.2.1.mcpb) · [SHA-256](https://github.com/keep-jie/proface-guard/releases/download/v0.2.1/SHA256SUMS.txt) · [10 个工具 / Ten tools](tools-portable.json) · [完整安装 / Full installation](https://github.com/keep-jie/proface-guard/blob/v0.2.1/docs/setup.md)

## 用模拟数据试一次

便携版适合在没有 GP-Pro EX 的电脑上试用。需要支持 **Python 型 MCPB** 的本地客户端和 Python 3.11+。客户端必须能找到 Windows 的 `python` 或 macOS、Linux 的 `python3`。包内已包含三个固定哈希的 Python 依赖，不含 Python 解释器、原生适配器或设备工程。

1. 下载上面的 `.mcpb` 和校验文件。Windows 可用 `Get-FileHash .\proface-guard-portable-v0.2.1.mcpb -Algorithm SHA256` 核对同名文件的摘要。
2. 在客户端导入扩展。选择一个**已存在、仅自己可写的本地空目录**，例如新建的 `GuardTrial`。请勿选择桌面、用户主目录、网盘或共享盘。
3. 让助手执行下面的提示。输出目录 `trial` 需要是新名称。报告只会在所选工作目录下生成。

> 先调用 guard_doctor 确认模式，再用 guard_demo 在 trial 生成中文点表。对比 MIT_SLMP 和 MITFXETH 下 [PLC1]X10 的数值，解释演示里的 D221 和 X8 为什么会被拦截。只用模拟数据。

`mode` 应为 `portable`，`native_ready` 应为 `false`。打开返回的 `start_here` 试用三步练习。第一步中，32 位的 D220 占用 D220 和 D221，所以会同时拦截两个字段。三菱 FX 的 X 用八进制，X8 无效，合计 **3 行拦截**。修正后有 **6 项修改、1 项保留**。接着用两列与五列点表核对 G5，注意零拦截时仍可能有待核项。表格相符只表示两份表的值一致。

练习两列导入时，让助手用 `guard_import_map` 读取 `trial/inventory.xlsx` 和 `trial/address-map.xlsx`，输出到新目录 `batch`。查看 `batch/draft.xlsx`，应只有 G2、G3 两处改址。用 `guard_report` 分页读取 `batch/report.json` 的 `changes`。

核对文字时另备五列明细。两列地址表未覆盖的文字修改会提示 `missing_reference`。读取报告时请检查 `errors` 和 `results`，按 `next_offset` 翻至末页。

## Try the spreadsheet edition

Use a client that supports Python-based MCPB extensions. Install Python 3.11+ on the client's PATH (`python` on Windows, `python3` on macOS and Linux). Verify the download against the release checksums, import it and choose a dedicated, existing local directory writable only by you. Start with an empty directory. No GP-Pro EX installation or pip download is needed for this edition.

> Run guard_doctor and check the mode. Run guard_demo with folder trial. Use guard_address to compare [PLC1]X10 under MIT_SLMP and MITFXETH at width 1. Explain all three blocked rows using only the synthetic data.

Expect `portable`, `native_ready=false`, decimal **16** for SLMP and **8** for FX. Open the returned `start_here` guide. A 32-bit counter at D220 occupies D221, so both fields conflict. FX X8 is the third blocked row. The corrected workbook has six changes and one retained field. Then check G5 against both maps. Zero blocked rows can still leave a caption for manual review.

| Tool | Purpose | Output in the workspace |
| --- | --- | --- |
| `guard_doctor` | Python and spreadsheet support | None |
| `guard_address` | Driver-specific radix and width | None |
| `guard_demo` | Synthetic workbooks, conflicts and a comparison | New tutorial folder |
| `guard_preview` | Inventory, edits and overlaps in one workbook | New HTML and JSON reports |
| `guard_verify` | Compare planned and observed tables | New HTML and JSON reports |
| `guard_blueprint` | Check a GP-4601T sample design | New JSON preview |
| `guard_import_map` | Match ordinary point lists to an inventory | Draft and reports |
| `guard_bulk_plan` | Apply rules or hold conflicting edits | Draft and reports |
| `guard_consistency_check` | Compare a draft with a separate reference | None |
| `guard_report` | Read a page of a report | None |

Try `guard_import_map` with `trial/inventory.xlsx`, `trial/address-map.xlsx` and a new folder. Expect two edits in `draft.xlsx`.

Use relative paths under the chosen directory and a new output name for every run. To try `guard_blueprint`, copy `examples/starter.json` from the bundle into the workspace. This edition omits PRX export, PRX creation and the `project` argument of `guard_preview`. It never connects to a PLC or panel. An assistant may send prompts, tool inputs and results to its provider. Check client settings before opening private data.

如果客户端不支持 MCPB，可用[完整源码包](https://github.com/keep-jie/proface-guard/releases/tag/v0.2.1)按手动配置启动，在 `serve` 参数末尾加 `--portable`。完整安装的默认模式可导出 PRX 点表，查看并预检部件属性，需要兼容的本机原生环境。请先确认助手的数据发送策略，再接触真实点表。

If your client cannot import MCPB, use the full ZIP, follow the manual stdio setup and append `--portable` to the server arguments for these same ten tools. The bundle includes the unmodified files from the three wheels pinned in `requirements.txt`, with their licenses under `lib/*.dist-info/`. The [source repository](https://github.com/keep-jie/proface-guard) documents reproducible builds.
