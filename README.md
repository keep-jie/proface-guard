# Proface Guard · Pro-face 触摸屏点表检查与 MCP Server

[![CI](https://github.com/keep-jie/proface-guard/actions/workflows/ci.yml/badge.svg)](https://github.com/keep-jie/proface-guard/actions/workflows/ci.yml)
[![MIT](https://img.shields.io/badge/license-MIT-087D72)](LICENSE)
[English](README.en.md) · [下载 v0.2.1](https://github.com/keep-jie/proface-guard/releases/tag/v0.2.1) · [工具清单](tools.json) · [47 秒流程演示 · v0.1.0](https://github.com/keep-jie/proface-guard/releases/download/v0.1.0/proface-guard-demo-v0.1.0.mp4)

**将 Excel 点表匹配到 GP-Pro EX 工程，批量改地址、中文标签和部件属性。** 支持命令行、本地 MCP（Model Context Protocol）和 Codex Skill。点表检查无需安装 GP-Pro EX。兼容的 Windows 环境还可以生成 PRX 副本，重开后逐项核对。全程离线处理，不连接 PLC 或触摸屏。

**v0.2.1**　零拦截时也能看到待核项。若 3 项修改中只有 2 个地址有依据，报告会标出缺少依据的文字单元格。换用独立明细，还能区分错改与漏改。整批错误可分页查看。

可按旧址和新址、工位轴表或指定部件导入，检查漏改和命令反馈错配。碰到重叠，可选择保留冲突各方。已支持单独批改简单字开关步长、标准图形颜色和位置。[看批改示例与支持范围](docs/batch.md)

**为什么 D220 和 D221 也会冲突？** 一个 32 位计数值从 D100 改到 D220，会同时占用 D220 和 D221。如果另一个 16 位参数也改到 D221，Guard 会标出两行，阻止这批修改。下图的第三处错误来自 FX 的八进制输入 X8。

| 你想做什么 | 从这里开始 | 需要什么 |
| --- | --- | --- |
| 10 分钟试用，无需安装 | [下载虚构点表和示例报告](https://github.com/keep-jie/proface-guard/releases/download/v0.2.1/proface-guard-samples-v0.2.1.zip)，完整解压后打开 `index.html` | 浏览器 |
| 让助手检查点表 | [安装便携 MCPB](docs/portable.md)，试用 10 个工具 | 支持 Python 扩展的 MCPB 客户端和 Python 3.11+ |
| 用 Codex 或处理 PRX | [下载完整 ZIP](https://github.com/keep-jie/proface-guard/releases/download/v0.2.1/proface-guard-v0.2.1.zip)，查看[安装说明](docs/setup.md) | Python 3.11+，PRX 另需 GP-Pro EX 4.09.450 |
| 在离线电脑安装 | [下载离线 ZIP](https://github.com/keep-jie/proface-guard/releases/download/v0.2.1/proface-guard-v0.2.1-offline.zip)，完整解压后运行 `install-offline.cmd` | Windows，预装 Python 3.11+。包内附三项 Python 依赖 |

**试完地址冲突，再看 G5 的灯文字。** 同一份草案，用两列地址表核对时缺少文字依据，换成五列明细就能发现错改和漏改。[复现四种结果](docs/batch.md#trial) · [反馈第一处卡住的步骤](https://github.com/keep-jie/proface-guard/issues/new?template=trial.md)。公开反馈只用虚构例子。

![离线检查报告示例，双字重叠的两个字段和 FX 的 X8 一起被拦截](docs/demo.png)

## 先试一次地址解析

解压完整 ZIP，在含有 `guard.py` 的目录运行。下面三条命令只需要 Python 标准库，无需安装依赖或提供项目。Windows 可用 `py -3` 替换 `python`，macOS 和 Linux 可用 `python3`。

~~~powershell
python -I guard.py address MIT_SLMP "[PLC1]X10" 1
python -I guard.py address MITFXETH "[PLC1]X10" 1
python -I guard.py tools
~~~

同样的 `X10`，SLMP 按十六进制解析，`decimal` 为 **16**。FX 按八进制解析，结果是 **8**。最后一条命令输出默认的 `tools/list` 结果。查看清单不会启动服务或修改配置。

## MCP Tools

已有 Codex CLI 时，在 Windows 首次安装运行 `.\install.cmd --codex`，旧版先看[升级指南](docs/setup.md#upgrading-to-v021)。重启客户端后可以直接试下面这句话。其他客户端见[本地 stdio 配置](docs/setup.md#codex)。

> 请用 $proface-guard 检查环境，在新目录 trial 生成中文示例。解释 D221 和 X8 为什么被拦截，告诉我哪几格需要改。只使用模拟数据。

> 用 $proface-guard 把 trial/address-map.xlsx 映射到 trial/inventory.xlsx，输出到 trial-import。列出匹配的两个 G 列单元格，再用原点表核对草案。只生成草案。

| 工具名 | 能做什么 | 会产生什么 |
| --- | --- | --- |
| `guard_doctor` | 查看版本、运行模式和原生支持 | 仅返回状态 |
| `guard_address` | 按驱动和位宽解析三菱或 Modbus 地址 | 仅返回进制、规范地址等结果 |
| `guard_demo` | 生成虚构点表，比较冲突和 G5 灯文字的四种核对结果 | 打开返回的 `start_here`，查看本地练习和报告 |
| `guard_preview` | 检查删行、旧值、进制、保留项和地址重叠 | 新 HTML 和 JSON 报告 |
| `guard_verify` | 对比计划表与对照表 | 新报告，表格相符时 `native_verified` 仍为 `false` |
| `guard_blueprint` | 预览 GP-4601T 蓝图中的部件和布局 | 新 JSON 预览文件 |
| `guard_bulk_plan` | 按地址偏移、文字替换和保留名单生成草案 | 新点表和报告 |
| `guard_import_map` | 把两列地址表、十列轴表或五列明细映射到导出清单 | 草案和匹配明细 |
| `guard_consistency_check` | 对照独立点表找错配 | 只返回覆盖数、异常和待核项 |
| `guard_report` | 分页查看冲突、待核、保留或修改的单元格 | 仅读本地报告 |
| `guard_export` | 从可信 PRX 副本提取可识别的字段，需要原生环境 | 新 Excel 清单 |
| `guard_parts` | 从可信 PRX 导出可改的部件属性 | 独立的 Parts 清单 |
| `guard_part_edit` | 在临时副本中预检步长、方向、位置和标准图形颜色 | 报告，无 PRX 输出 |
| `guard_apply` | 按已复核的工程预览修改副本，再重开核对 | 新 PRX 和报告，仅显式启用后可用 |
| `guard_compose` | 根据已复核的蓝图创建工程并重开核对 | 新 PRX 和核验记录，仅显式启用后可用 |
| `guard_part_apply` | 在新副本上写入已复核的属性并重开核对 | 新 PRX 和报告，仅显式启用后可用 |

[便携版 10 项](docs/tools-portable.json)只含前十项，不读取 PRX。[默认版 13 项](tools.json)增加工程导出、部件属性清单和预检，支持带原工程预览。[完整 16 项](docs/tools-with-write.json)需在服务端添加 `--allow-write`。各模式都能创建本地文件。路径相对于私有工作目录，输出须用新名称。预览摘要用于核对计划，写入前还需人工确认。

CI 会核对公开清单和真实 stdio 返回。可查阅[工具参数与调用示例](docs/mcp.md)、[扩展清单](manifest.json)和[便携包元数据](server.json)。使用前请核对[发布文件哈希](https://github.com/keep-jie/proface-guard/releases/download/v0.2.1/SHA256SUMS.txt)和客户端的数据发送设置。

## 生成自己的第一份检查报告

需要 Python 3.11 或更高版本，已测试 3.11–3.13。把源码解压到可写目录，默认首次安装会下载三个固定哈希的 Python 依赖。Windows 可双击 `install.cmd`，也可以在仓库根目录用 PowerShell 运行以下命令。

~~~powershell
.\install.cmd
.\guard.cmd doctor
.\guard.cmd demo review --zh
Start-Process .\review\blocked\report.html
~~~

`review` 必须是新目录。可先打开 `conflicts.xlsx`，将 G3 的 D221 改为 `[PLC1]D230`，将 G6 改为 `[PLC2]X10`，保存并关闭 Excel。随后用下列命令重查。

~~~powershell
.\guard.cmd preview .\review\conflicts.xlsx review-fixed
~~~

预期结果是 7 行中 6 项修改、1 项保留、0 项拦截。再复制一份修改后的表，删除第 7 行的保留项，使用新的输出目录重新预览。应显示“清单原有 7 行，现有 6 行”并拦截整批。演示中的 `sample-readback.xlsx` 是合成对照值。表格比较无法验证 PRX 文件。

macOS / Linux 可用 `python3 -I install.py` 安装表格和 MCP 功能，再运行 `.venv/bin/python -I guard.py demo review --zh`。离线安装与 Windows 的原生依赖见[安装说明](docs/setup.md)。

## 用自己的 GP-Pro EX 工程

原生功能为实验性适配，需 Windows、本地已授权的 **GP-Pro EX 4.09.450**、PowerShell 7、.NET Framework 4.8，且 14 个核心文件指纹一致。只用已保存、可信、未加密的本地 `.prx` 副本。**工具没有设备传送、PLC 连接或在线操作功能。**

1. 在工作目录放一份 `original.prx`，导出带工程指纹的点表。

~~~powershell
.\guard.cmd doctor --native-required
.\guard.cmd export original.prx map.xlsx --zh
~~~

2. 只填 `Changes` 表 G 列的新地址或文字，留空保留。地址写全设备名，例如 `[PLC1]M20`。不要删行。保存并关闭表格后运行预览。

~~~powershell
.\guard.cmd preview map.xlsx review-01 --project original.prx
Start-Process .\review-01\report.html
~~~

3. 核对旧值、新值、联锁、未覆盖项和文字宽度。仅在预览通过且范围正确时，使用对应摘要创建新副本。若 `needs_review=true`，先核实待核行，再为本次写入加 `--acknowledge-review`。

~~~powershell
$plan = Get-Content -Raw -Encoding UTF8 .\review-01\report.json | ConvertFrom-Json
.\guard.cmd apply original.prx map.xlsx checked-01 --approve $plan.approval
Start-Process .\checked-01\report.html
~~~

4. 查看 `checked-01/verified.prx` 和 `report.json`。写入时重新核对指纹和修改计划，把变更写入临时副本，再用独立进程重开。只有已解码字段、布局和原生检查通过才输出工程。请在编辑器里复看字体、联锁、间接寻址和脚本，并单独完成设备验证。原生另存可能改变项目文件头等未解码元数据。

没有自己的测试工程时，可用 `.\.venv\Scripts\python.exe -I tools\native_demo.py native-review` 完整运行固定虚构样例。它创建两页、10 个部件，修改 13 个字段，保留并核对另外 11 个。随后再改 4 个部件属性，复导确认 24 个地址和文字字段仍与第一步一致。只接受新输出目录，所有输入来自仓库样例。

## 覆盖范围

| 需求 | 当前支持 |
| --- | --- |
| 驱动进制 | 按工程中的通道 ID 识别 MIT_QETH、MIT_SLMP、MITFXETH、MOD_GRE、MOD_TCPM。三菱 Q / SLMP 的 X、Y 用十六进制，FX 用八进制，以上三种 M、D 用十进制。|
| 点表核验 | 比对画面、部件、字段、驱动、位宽和旧值。检查双字第二个字、字内位、保留项占用、混用 PLC 和重复槽位。|
| 改址与文字 | Base / Window 中已支持的直接数值显示、开关、两态灯、基准字、直接文字和状态标签。联锁字段只读。|
| 新建样页 | [GP-4601T 蓝图](examples/starter.json)支持写常数、16 位加减、位灯、字灯、反馈灯、独立边框色和数值显示。检查动作、常数、基准地址、颜色和尺寸。|
| 验收 | 离线 HTML / JSON 明细，包含旧值、拟改值、回读、异常和排除项。原生错误或警告均阻止交付。|

**边界**　支持 Guard 清单和[三种普通点表](docs/batch.md)。其他表格或截图须先明确映射。复杂组合、脚本、共用文本表、间接地址、未支持的驱动和多态控件不能按普通槽位自动处理。冲突检查仅覆盖成功列入清单的字段。只有工程回读结果中的 `native_verified=true` 表示已完成原生核验。实际投用还需另行验收。

## 参与维护

如果 Guard 帮你发现过一次错址，欢迎给仓库点 Star。想让下一版支持你的驱动，可以提供一条虚构地址、驱动代号、位宽和预期结果。[查看 Codex Skill](skills/proface-guard/SKILL.md) · [反馈 MCP 接入问题](https://github.com/keep-jie/proface-guard/issues/new?template=mcp.md)

- [环境与 MCP 配置](docs/setup.md) · [驱动、Excel 和验收细则](docs/reference.md) · [测试与贡献](CONTRIBUTING.md) · [更新记录](CHANGELOG.md) · [安全与隐私](SECURITY.md)
- 反馈请用[虚构复现用例](https://github.com/keep-jie/proface-guard/issues/new/choose)。请勿上传真实工程、点表、报告或软件组件。

本项目是独立社区工具。C# 适配层改编自 [jkdodin2003/proface-gpproex-mcp](https://github.com/jkdodin2003/proface-gpproex-mcp)，保留其 MIT 署名。详见 [NOTICE](NOTICE.md) 和 [LICENSE](LICENSE)。
