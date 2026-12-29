# 安装与接入 / Setup

[中文首页](../README.md) · [English](../README.en.md) · [Reference](reference.md)

使用前可[下载虚构示例](https://github.com/keep-jie/proface-guard/releases/download/v0.2.1/proface-guard-samples-v0.2.1.zip)，完整解压后打开 `index.html`，英文入口是 `index.en.html`。只读报告无需安装。要在助手里试用点表功能，可用[便携扩展](portable.md)。下面是完整安装步骤。

For a client that supports Python MCPB packages, the [portable edition](portable.md) needs no package installation. The following steps use the full checkout.

## 环境 / Environment

| 用途 / Scope | 要求 / Requirements |
| --- | --- |
| `guard.py address` and `guard.py tools` | Python 3.11+ standard library |
| 便携扩展 / Portable MCPB | Python 3.11+ on the client PATH, a compatible local client, a private directory with hard links |
| 完整安装 / Full Excel, HTML, MCP | Python 3.11+ (tested on 3.11–3.13), venv, pip, a local filesystem with hard links |
| PRX | Windows, a matching local GP-Pro EX 4.09.450 installation, PowerShell 7 on PATH, .NET Framework 4.8 including x86 libraries |
| Codex registration | Optional Codex CLI, writable user configuration and a dedicated workspace |

`install.cmd` 优先使用 `PROFACE_PYTHON` 指定的解释器，其次尝试 `py -3` 或 `python.exe`。未传参数时会暂停显示结果。安装脚本不修改系统 Python。升级前应保留私人工作目录，使用新目录解压新版。

The installer creates `.venv` in the checkout. On Windows it compiles `native/bin/GuardWorker.exe` locally if `pwsh` is available. Use `--no-native` to skip compilation. An unavailable native adapter does not disable Excel review. `doctor --native-required` returns a nonzero exit code if the adapter cannot run.

~~~powershell
# Pick an installed Python when the default launcher is unsuitable.
$env:PROFACE_PYTHON = (Get-Command python.exe).Source
.\install.cmd --no-native
.\guard.cmd doctor

# Optional offline installation from a prepared wheel directory.
python -m pip download --only-binary=:all: --require-hashes -r requirements.txt -d wheelhouse
.\install.cmd --wheelhouse wheelhouse
~~~

可在会话环境变量 `GPPROEX_DIR` 指定非默认的 **GP-Pro EX 安装目录**。若指纹不同，保留表格流程，核对版本后再尝试原生操作。不要直接把自己的哈希填入白名单。

Set `GPPROEX_DIR` to a trusted local install directory for a non-default installation. The [fingerprints](../native/4.09.450.json) are compatibility checks on selected files, not authentication of the installation. Treat all vendor files and project inputs as trusted local dependencies. Do not run the service on an untrusted share or expose it to a network.

<a id="upgrading-to-v020"></a>

## Upgrading to v0.2.1

保留旧版本和私有工作区的备份。将源码更新到原安装路径，保留原有 `workspace`、`.venv` 和 MCP 注册。旧版 Changes 表可重新预览。规则和点表导入要求有完整清单且 G 列空白。部件属性请用新版重新导出。v0.1.x 的预览摘要不能授权新版写入。

~~~powershell
.\install.cmd --codex --upgrade-skill
.\guard.cmd doctor
codex mcp get proface_guard
~~~

仅当现有 Skill 的两个文件与未修改的 v0.1.2 或 v0.2.0 一致，升级选项才会先在 Codex 主目录下备份两份文件，再更新 Skill。保留个人定制和不同路径的注册。若已有自定义配置，先人工核对路径或在新目录只运行 `.\install.cmd` 试用 CLI。重启客户端，用 `guard_doctor` 确认 `version=0.2.1`。默认模式应有 13 项工具，禁止生成 PRX。

Preserve your private workspace and previous version. Update the package in the same installation path, then run the commands above. The upgrade flag backs up the two unmodified Skill files from v0.1.2 or v0.2.0 outside the discovery directory before updating them. A custom Skill or different MCP command requires manual review. For a side-by-side CLI trial, install in a new folder without `--codex`. Restart your client and verify the server version. Re-preview legacy Changes workbooks, export properties afresh and discard old approval digests.

## Codex

~~~powershell
.\install.cmd --codex
codex mcp get proface_guard
~~~

安装器在仓库下创建 `workspace`，向其中放入虚构的 `starter.json`，把 `skills/proface-guard` 装入用户 Skill 目录，并添加全局 `proface_guard` MCP。若有同名但内容不同的配置，会保留原配置并停止注册。重启客户端后可试以下提示。

> 用 $proface-guard 在新目录 trial 生成示例，告诉我 D221 和 X8 为什么会被拦截。只做表格测试。

Registration is optional and additive. The installer respects `CODEX_HOME` and otherwise uses the user's `.codex` folder. Restart the client after registration. For a manual setup, replace the three paths in this client-neutral JSON with absolute paths. Use the virtual environment's `Scripts/python.exe` on Windows or `bin/python` on Linux and macOS.

~~~json
{
  "mcpServers": {
    "proface_guard": {
      "command": "<absolute-venv-python>",
      "args": ["-I", "-X", "utf8", "<absolute-guard.py>", "serve", "--root", "<dedicated-workspace>"]
    }
  }
}
~~~

`serve` implements stdio JSON-RPC initialization, ping, tool listing and invocation for [MCP 2025-06-18](https://modelcontextprotocol.io/specification/2025-06-18/server/tools). Input paths are relative to the configured workspace. The root must exist and must not be a volume root. Keep it writable only by trusted users. This is a path guard, not an OS sandbox. Reports and filenames can contain private data. Your MCP client determines which information it sends to a model.

For the [exact schemas and a working JSON-RPC example](mcp.md), see the MCP reference. The table covers the full installation. With `--portable` or the MCPB, omit `guard_export`, `guard_parts`, `guard_part_edit`, `guard_part_apply`, `guard_apply`, `guard_compose` and the `project` argument of `guard_preview`. See [batch examples](batch.md) for argument formats.

| Tool | Required inputs | Optional |
| --- | --- | --- |
| `guard_doctor` | — | — |
| `guard_address` | `driver, raw, width` | `offset` as a decimal count |
| `guard_demo` | `folder` | `zh` |
| `guard_export` | `project, workbook` | `zh` |
| `guard_preview` | `workbook, folder` | `project` for native preview, `reference, allow_d_zr, resolve_short` |
| `guard_import_map` | `workbook, mapping, folder` | `conflict_policy, zh, allow_d_zr, resolve_short` |
| `guard_bulk_plan` | `workbook, folder` | `rules, conflict_policy, zh, allow_d_zr, resolve_short` |
| `guard_consistency_check` | `workbook, reference` | `allow_d_zr, resolve_short` |
| `guard_report` | `report` | `view, offset, limit, where` |
| `guard_parts` | `project, workbook` | `zh` |
| `guard_part_edit` | `project, folder` and one of `workbook` or `edits` | — |
| `guard_verify` | `workbook, observed, folder` | `reference, allow_d_zr, resolve_short` |
| `guard_blueprint` | `blueprint, folder` | — |
| `guard_apply` | `project, workbook, folder, approval` | `reference, allow_d_zr, resolve_short, acknowledge_review`. Requires `--allow-write` |
| `guard_part_apply` | `project, folder, approval` and one of `workbook` or `edits` | `acknowledge_review`. Requires `--allow-write` |
| `guard_compose` | `blueprint, folder, approval` | requires `--allow-write` |

默认配置可以创建新表格、报告和预览文件，不能生成 PRX。要让另一独立 MCP 服务支持原生写入，工程师可在完成复核流程设计后，在该服务参数最后添加 `--allow-write`。摘要仅绑定计划，不能替代用户对具体修改的授权。

Only enable PRX creation on a trusted workstation. Append `--allow-write` to the server command if you intend to expose those tools. The same client can request a digest and return it. The digest detects a changed plan and is **not** a separate human approval mechanism. Leave creation disabled and use the CLI's explicit apply step when independent review matters.

For a separate CLI-only trial with a JSON blueprint, run the following in PowerShell.

~~~powershell
.\guard.cmd compose examples\starter.json design
$plan = Get-Content -Raw -Encoding UTF8 .\design\composition-preview.json | ConvertFrom-Json
# Review the expected channels, actions, labels and geometry before continuing.
.\guard.cmd compose examples\starter.json project-out --approve $plan.approval
~~~

## 故障处理 / Troubleshooting

- `PowerShell not found` or missing worker — launch PowerShell 7, run `pwsh -NoProfile -File native/build.ps1`, then `doctor --native-required`. The worker requires the .NET Framework x86 reference files under the Windows Framework directory.
- `Stale source` / `旧值与工程不符` — export the currently saved file again. Reconcile edits by full slot identity. Keep the original plan for audit.
- `Blocked` — inspect `report.html` and `report.json`. Resolve conflicting destinations or revert the affected rows. A new preview needs a fresh output directory.
- `Destination exists` — choose a new filename or directory. Hard links are required for atomic publication. Use a private NTFS or other suitable local filesystem.
- 卸载时，如果已注册 Codex，运行 `codex mcp remove proface_guard`。移除用户目录中的对应 Skill 前先核对名称，另存个人修改。卸载项目文件前备份 `workspace` 下的工程和报告。
- For upgrades, see [the upgrade steps](#upgrading-to-v021).
