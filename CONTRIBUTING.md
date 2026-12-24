# Contributing / 参与维护

欢迎提交带虚构复现数据的驱动规则、测试、翻译和文档。请不要上传公司文件、设备标识、交叉参考表或厂商组件。报告和截图也可能含有客户数据。

[社区行为准则 / Community guidelines](CODE_OF_CONDUCT.md) · [MCP 提问模板 / MCP setup questions](https://github.com/keep-jie/proface-guard/issues/new?template=mcp.md)

## Local checks

Use a fresh Python environment. The following checks require no vendor installation.

~~~sh
python -I -S tools/sync_catalog.py
python -m pip download --only-binary=:all: --require-hashes -r requirements.txt -d wheelhouse
python -m pip install --no-index --find-links wheelhouse --require-hashes -r requirements.txt
python -I -S tools/build_mcpb.py wheelhouse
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

## MCP catalogs and release packages

Edit the tool definitions in `proface_guard/catalog.py`. Run `python -I -S tools/sync_catalog.py --write` to refresh the three JSON catalogs and the portable manifest. Run the check without `--write` to detect drift. The MCPB includes only the specified portable modules, documentation, a blueprint and the exact contents of the three pinned wheels. It excludes the adapter, vendor files and any user workspace.

After reviewing changes to the portable inputs, regenerate the SHA-256 in `server.json` with the command below. For a new release update the version, download links, changelog, docs, Skill and catalog first. Keep released tags and assets immutable. No external registration or credentials are needed for these checks.

~~~powershell
python -I -S tools/build_mcpb.py wheelhouse --update-metadata --out dist
$env:GUARD_WHEELHOUSE = (Resolve-Path wheelhouse).Path
python -m unittest tests.test_catalog -v
python -I tools/sample_pack.py dist
~~~

Use the repository's virtual environment for the sample pack and full tests. The sample ZIP is generated in a temporary directory exclusively from the synthetic tutorial. Review every packaged file and include all release downloads in `SHA256SUMS.txt`. The MCPB uses a fixed file order, timestamps and permissions for byte-for-byte comparison.

## Changes worth testing

- Add driver evidence using synthetic boundary cases and the actual channel ID, not a display name. Include valid and invalid digits, addressing mode, widths and a negative test.
- Add a regression that fails without the change. For a new write path prove the old-value check, absence of unintended changes and refusal to overwrite outputs.
- Keep MCP argument schemas and CLI behavior aligned. No network or panel operations.
- Update both READMEs and the reference if behavior changes. A pull request should identify the tested interpreter, platform and exact GP-Pro EX build if relevant.

## Releases

Use `vMAJOR.MINOR.PATCH` tags. Before 1.0, document incompatible changes in the changelog and increment the minor version. Update `proface_guard/__init__.py`, both READMEs, links and `CHANGELOG.md`. Run `python tools/check_release.py --tag v0.2.0` with the intended version, then the portable and licensed local suites. Review staged media manually and test a clean installation. Publish a matching GitHub release only after CI has passed. Do not push local test output or an old working tree's history.

Contributions are submitted under the [MIT license](LICENSE). Preserve the upstream notices in [NOTICE.md](NOTICE.md).
