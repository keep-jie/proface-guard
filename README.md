# Proface Guard

[![CI](https://github.com/keep-jie/proface-guard/actions/workflows/ci.yml/badge.svg)](https://github.com/keep-jie/proface-guard/actions/workflows/ci.yml)
[![MIT](https://img.shields.io/badge/license-MIT-087D72)](LICENSE)
[English](README.en.md) · [下载 v0.1.1](https://github.com/keep-jie/proface-guard/releases/tag/v0.1.1) · [v0.1.0 流程演示 · 47 秒](https://github.com/keep-jie/proface-guard/releases/download/v0.1.0/proface-guard-demo-v0.1.0.mp4)

**用 Excel 批量改 Pro-face 触摸屏地址和文字，先看差异，再把新工程重开核对。** 可用命令行，也可以接入支持 MCP 的本地助手。

假设一个 32 位计数值从 D100 改到 D220，另一个 16 位参数改到 D221。两个起始地址不同，但计数值已经占用了 D221。Guard 会标红两行，保留原工程，等你修正后再生成副本。

![虚构点表演示，双字重叠和 FX 的 X8 输入被拦截](docs/demo.png)

## v0.1.1 改了什么

- **检查删行和旧值改动。** 新导出的表会核对记录数与 A–F 列。可以整行排序并在 G 列填新值。旧版表格仍能读取，无清单时会提示“完整性未知”。
- **按工程设备名解析地址。** 例如把 G 列的 `[plc1]D212` 匹配到唯一的 `PLC1`，再由工程驱动验证。真正换 PLC 仍会拦截。
- **区分表格比对与工程回读。** “表格相符”只说明对照表所列值一致。自动化调用还要核对 `verification_kind` 和 `native_verified`。[查看结果字段和兼容说明](docs/reference.md#review-results)

## 两分钟试用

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

3. 核对旧值、新值、联锁、未覆盖项和文字宽度。仅在预览通过且范围正确时，使用对应摘要创建新副本。

~~~powershell
$plan = Get-Content -Raw -Encoding UTF8 .\review-01\report.json | ConvertFrom-Json
.\guard.cmd apply original.prx map.xlsx checked-01 --approve $plan.approval
Start-Process .\checked-01\report.html
~~~

4. 查看 `checked-01/verified.prx` 和 `report.json`。写入时重新核对指纹和修改计划，把变更写入临时副本，再用独立进程重开。只有已解码字段、布局和原生检查通过才输出工程。请在编辑器里复看字体、联锁、间接寻址和脚本，并单独完成设备验证。原生另存可能改变项目文件头等未解码元数据。

没有自己的测试工程时，可用 `.\.venv\Scripts\python.exe -I tools\native_demo.py native-review` 完整运行固定虚构样例。它创建两页、10 个部件，修改 13 个字段，保留并核对另外 11 个。只接受新输出目录，所有输入来自仓库样例。

## 覆盖范围

| 需求 | 当前支持 |
| --- | --- |
| 驱动进制 | 按工程中的通道 ID 识别 MIT_QETH、MIT_SLMP、MITFXETH、MOD_GRE、MOD_TCPM。三菱 Q / SLMP 的 X、Y 用十六进制，FX 用八进制，以上三种 M、D 用十进制。|
| 点表核验 | 比对画面、部件、字段、驱动、位宽和旧值。检查双字第二个字、字内位、保留项占用、混用 PLC 和重复槽位。|
| 改址与文字 | Base / Window 中已支持的直接数值显示、开关、两态灯、基准字、直接文字和状态标签。联锁字段只读。|
| 新建样页 | [GP-4601T 蓝图](examples/starter.json)支持写常数、16 位加减、位灯、字灯、反馈灯、独立边框色和数值显示。检查动作、常数、基准地址、颜色和尺寸。|
| 验收 | 离线 HTML / JSON 明细，包含旧值、拟改值、回读、异常和排除项。原生错误或警告均阻止交付。|

**边界**　Excel 导入使用标准模板。任意客户表或截图须先明确映射。复杂组合、脚本、共用文本表、间接地址、未支持的驱动和多态控件不能按普通槽位自动处理。冲突检查仅覆盖成功列入清单的字段。只有工程回读结果中的 `native_verified=true` 表示已完成原生核验。实际投用还需另行验收。

## 接入助手与参与维护

- `.\install.cmd --codex` 可选安装统一 [Skill](skills/proface-guard/SKILL.md) 和本地 MCP。默认提供 7 个工具，可生成本地 Excel 和报告。另有 2 个需要显式启用的工程创建工具。
- [环境与 MCP 配置](docs/setup.md) · [驱动、Excel 和验收细则](docs/reference.md) · [测试与贡献](CONTRIBUTING.md) · [更新记录](CHANGELOG.md) · [安全与隐私](SECURITY.md)
- 反馈请用[虚构复现用例](https://github.com/keep-jie/proface-guard/issues/new/choose)。请勿上传真实工程、点表、报告或软件组件。

本项目是独立社区工具。C# 适配层改编自 [jkdodin2003/proface-gpproex-mcp](https://github.com/jkdodin2003/proface-gpproex-mcp)，保留其 MIT 署名。详见 [NOTICE](NOTICE.md) 和 [LICENSE](LICENSE)。
