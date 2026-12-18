# Contributing / 参与维护

欢迎提交带虚构复现数据的驱动规则、测试、翻译和文档。请不要上传公司文件、设备标识、交叉参考表或厂商组件。报告和截图也可能含有客户数据。

## Local checks

Use a fresh Python environment. The following checks require no vendor installation.

~~~sh
python -m pip install --only-binary=:all: --require-hashes -r requirements.txt
python -m unittest discover -v
python -I guard.py demo output-review
python tools/check_release.py
~~~

The release check reads Git's index. Stage intended source files explicitly, inspect `git diff --cached` and run the check again. A new path may require a deliberate review of the allowlist. Keep the index free of generated output. The screenshot checksum pins a specific synthetic example.

On a licensed Windows machine with the supported adapter, run the optional integration suite in PowerShell.

~~~powershell
.\install.cmd
.\guard.cmd doctor --native-required
$env:GUARD_NATIVE_TESTS = "1"
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -v
Remove-Item Env:GUARD_NATIVE_TESTS
~~~

The native suite creates disposable offline projects. It confirms the driver IDs and address normalization in fresh projects, verifies switch, lamp, frame and numeric display fields after reopening, tests a Chinese label change and checks stale or incomplete inventories. Never upload a project or a vendor library to a CI runner.

## Changes worth testing

- Add driver evidence using synthetic boundary cases and the actual channel ID, not a display name. Include valid and invalid digits, addressing mode, widths and a negative test.
- Add a regression that fails without the change. For a new write path prove the old-value check, absence of unintended changes and refusal to overwrite outputs.
- Keep MCP argument schemas and CLI behavior aligned. No network or panel operations.
- Update both READMEs and the reference if behavior changes. A pull request should identify the tested interpreter, platform and exact GP-Pro EX build if relevant.

## Releases

Use `vMAJOR.MINOR.PATCH` tags. Before 1.0, document incompatible changes in the changelog and increment the minor version. Update `proface_guard/__init__.py`, both READMEs, links and `CHANGELOG.md`. Run `python tools/check_release.py --tag v0.1.1` with the intended version, then the portable and licensed local suites. Review staged media manually and test a clean installation. Publish a matching GitHub release only after CI has passed. Do not push local test output or an old working tree's history.

Contributions are submitted under the [MIT license](LICENSE). Preserve the upstream notices in [NOTICE.md](NOTICE.md).
