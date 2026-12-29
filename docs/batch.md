# 批量改址、改名和部件属性 · Batch editing

[中文首页](../README.md) · [English overview](../README.en.md) · [MCP tools](mcp.md) · [Driver profiles](reference.md)

**决定改哪些字段时，先看导出的画面号、部件 ID、字段和旧值。** 位置相邻的文字与控件可能无关。地址和文字使用 `Changes`，部件属性使用 `Parts`。两个清单都保留整行，只填 G 列，留空表示保留。每步使用新目录。

## 1　用虚构点表练一次

安装完成后，在源码根目录的 PowerShell 运行。此段无需 GP-Pro EX。

~~~powershell
.\guard.cmd demo trial --zh
.\guard.cmd import-map trial\inventory.xlsx trial\address-map.xlsx imported --zh
.\guard.cmd report imported\report.json --view changes --limit 1
.\guard.cmd consistency-check imported\draft.xlsx trial\address-map.xlsx
~~~

检查 `imported/draft.xlsx`。第 2 行的 D100 改到 D220，第 3 行的 D110 改到 D230，另 5 项保留。`report` 的 `next_offset=1` 表示可加 `--offset 1` 查看下一项。用同一份点表回查能验证匹配是否如预期，独立的工程核对需要另一份可靠依据。

要同时改地址和文字，将以下内容保存为 UTF-8 的 `rules.json`。此例的两处 D 地址分别加 120，亮灯文字从 OK 改为 Ready。

~~~json
{
  "node": "PLC1",
  "offsets": {"D": 120},
  "replacements": {"OK": "Ready"}
}
~~~

~~~powershell
.\guard.cmd bulk-plan trial\inventory.xlsx by-rule --rules rules.json --zh
.\guard.cmd preview by-rule\draft.xlsx proof --reference trial\address-map.xlsx
~~~

预期 3 处修改。参考点表只覆盖 2 个地址，G5 的文字会提示 `missing_reference`。另 4 项保留无需补依据。此时拦截为 0，仍有 1 项待核。`guard_demo` 也会返回 `inventory`、`mapping` 和 `example_rules`。

<a id="trial"></a>

### 用 G5 复现四种结果 · Reproduce four outcomes for G5

打开 `trial/index.html` 或 `trial/index.en.html`。只看样例时，直接打开解压目录中的相应文件。两列点表只能核对地址，五列明细还指定 G5 应当由 OK 改为 Ready。表格相符只表示本次核对的字段一致。

After `guard_demo`, open the returned `start_here` guide. Compare the same draft against both references. The address list has no caption requirement. The field list explicitly requires Ready. The supplied HTML files are static. To check an edited copy, rerun `guard_preview` with the reference and a fresh output folder.

| 草案 / Draft | 独立点表 / Reference | G5 | 报告 / Report | 拦截 / Blocked | 待核 / Review |
| --- | --- | --- | --- | ---: | ---: |
| `label-wrong.xlsx` | `address-map.xlsx` | 故障 | `uncovered/report.html` 缺依据 | 0 | 1 |
| `label-wrong.xlsx` | `field-map.xlsx` | 故障 | `wrong/report.html` 错改 | 1 | 0 |
| `label-blank.xlsx` | `field-map.xlsx` | 留空，保留 OK | `omitted/report.html` 漏改 | 1 | 0 |
| `label-ready.xlsx` | `field-map.xlsx` | Ready | `matched/report.html` 相符 | 0 | 0 |

~~~sh
python -I guard.py preview trial/label-wrong.xlsx address-check --reference trial/address-map.xlsx
python -I guard.py report address-check/report.json --view issues
python -I guard.py consistency-check trial/label-wrong.xlsx trial/field-map.xlsx
python -I guard.py consistency-check trial/label-blank.xlsx trial/field-map.xlsx
python -I guard.py consistency-check trial/label-ready.xlsx trial/field-map.xlsx
~~~

第 3、4 条命令分别触发错改、漏改拦截，按设计返回退出码 1。Commands 3 and 4 intentionally return exit code 1. The other three return 0. All examples use synthetic workbooks.

练习包已提供 `field-map.xlsx`。也可按下表创建单工作表的 `reference.xlsx`。新旧地址保存为文本。请勿从拟改结果反推核对依据。

| 画面 | 部件 | 字段 | 旧值 | 新值 |
| --- | --- | --- | --- | --- |
| B1 | DD_0000 | word_address | D100 | D220 |
| B1 | SL_0001 | word_address | D110 | D230 |
| B1 | SL_0002 | label_1 | OK | Ready |

运行 `.\guard.cmd consistency-check by-rule\draft.xlsx reference.xlsx`。预期符合目标 3 项，缺依据、错改、漏改均为 0。在草案副本中将 G5 改成“故障”会拦截 1 项错改，将 G5 清空会拦截 1 项漏改。只用两列地址表时，即使文字恰好为 Ready，也应单独确认。

## 2　选一条适合现场点表的路径

先用 `guard_export` 或 `.\guard.cmd export original.prx inventory.xlsx --zh` 从可信的原工程副本生成完整导出表。用规则或普通点表起草时，选择带有匹配清单、G 列为空的导出表。整理客户点表时，另存一个单工作表的 `.xlsx`，只保留下列一种表头及对应数据。首行标题、顺序和大小写要一致。取消隐藏和合并，将公式粘贴为值，地址设为文本。可用中文或英文表头。

| 使用场景 | 中文表头，按列排列 | 匹配依据 |
| --- | --- | --- |
| 同一信号的所有可改引用 | 原地址、新地址 | 按旧地址匹配。首列也接受“旧地址”。同号跨 PLC 请写完整设备名，位宽不明确时改用五列 |
| 精确到一个槽位 | 画面、部件、字段、旧值、新值 | 如 `B1`、`SL_0002`、`label_1`、`OK`、`Ready`。适合只改某一页或同名不同义的部件 |
| 轴点表 | 工位、轴号、轴名、新轴名、当前位置、新位置、命令、新命令、反馈、新反馈 | 首列也接受“模块”。按原静态文字及各用途的旧地址匹配。工位和轴号用于标识行和查重 |

轴表的四对旧值与新值分别对应 `text`、`word_address`、`bit_address`、`lamp_bit_address`。按匹配到旧地址的画面查找同名静态文字。不同工位在不同页使用相同轴名时，可按各自的旧地址分开匹配。其他页面的同名文字保持原样并计入 `unassigned_labels`。只有名称没有地址时，名称须在全工程唯一。同一画面若有多个同名轴，请用五列明细。缺少工位、轴号或轴名的行列入 `map_omissions`。若仍填有新值，停止生成草案。未标明用途的运算基准、字灯和状态文字不会随轴表自动移动。

地址对可写 `D100`，也可写 `[PLC1]D100`，需能确定设备与位宽。新值留空表示明确保留。重叠、重复匹配、未找到旧值和联锁写入都需要复核。检查 `mapping.matched_fields`、`unmatched_fields`、`skipped_rows` 和 HTML 中逐项来源。`map_omissions` 里的未处理行不构成可写授权。

## 3　控制范围与冲突处理

| 参数 | 含义 |
| --- | --- |
| `screens`、`parts`、`fields` | 可选数组，取交集。例如 `["B1"]`、`["B1/SL_0002"]`、`["label_1"]` |
| `keep` | 数组，明确保留整个 `B1/SL_0002` 或单个 `B1/SL_0002/label_1`。保留的地址仍参与占用检查 |
| `node`、`offsets` | `node` 只约束地址。位移为十进制设备号数量，结果按驱动进制生成。多设备命中时必须指定一个设备 |
| `replacements`、`substrings` | 分别按完整文字和普通子串替换。按原文匹配一次，多条同时命中或规则未命中会提示 |
| `resolve_short` | 默认关闭。显式启用时可按 F 列设备名展开 G 列简写，禁止跨设备 |
| `allow_d_zr` | 默认关闭。仅限 MIT_QETH、MIT_SLMP 同设备 D 与 ZR 之间 16 或 32 位整字。禁止字内位、其他区域和跨驱动迁移 |

直接填写过 G 列时，若确定要两端都保留，可运行下面的命令。`keep` 仅对占用冲突有效，非法地址和不完整清单仍会阻止处理。

~~~powershell
.\guard.cmd bulk-plan filled.xlsx held --conflict-policy keep --zh
.\guard.cmd report held\report.json --view held
.\guard.cmd preview held\draft.xlsx final-review --project original.prx
~~~

默认 `block` 拦截整批。选择 `keep` 后，清空占用冲突中所有相关的新值，并重新检查保留旧址引发的连锁冲突。`held_count` 是撤回的修改数，`held_owners` 还包括原本保留的占用方。保存草案报告，后续预览看到的是清空后的 G 列。

需要独立点表约束时，在 `preview` 和 `apply` 两步都加 `--reference reference.xlsx`，并使用相同的 `--resolve-short` 和 `--allow-d-zr` 选项（如适用）。独立表的值若与保留策略冲突，报告会指出差异。请先核对保留决定与参考依据。

`issues` 含拦截及待核项。`review` 只含待核项。检查同一旧地址被拆分、命令与反馈顺序变化、加减基准分离、长标签等提示。相对顺序和文字宽度是估算，不能识别所有错配或真实字体效果。只有人工确认后才用 `--acknowledge-review` 或 `acknowledge_review=true`。这不会放行拦截项。使用 `--approve` 的方法见[工程操作](../README.md#用自己的-gp-pro-ex-工程)。

逐页检查时，同时看整批状态 `report_status`、批次错误数 `batch_errors` 和行数 `total`。筛选只影响行。每页分别返回 `errors` 和 `results`，两者共用 `offset` 和 `limit`。即使行列表为空，也要按 `next_offset` 翻到末页。例如 12 条批次错误用 `--limit 10` 先取 10 条，再加 `--offset 10` 取余下 2 条。完整消息见本地 JSON。

## 4　批量修改已有部件

先检查 `doctor --native-required`。目标为已支持的 Base 直接部件。只有 `Parts` 中存在的属性可以改，单元格颜色和 I 列不会驱动部件修改。

~~~powershell
.\guard.cmd parts original.prx parts.xlsx --zh
# 在 Parts 工作表 G 列填写新值并保存
.\guard.cmd part-edit original.prx parts-review --workbook parts.xlsx
Start-Process .\parts-review\report.html
# 核对修改、待核与排除项后，使用本次预览摘要
$plan = Get-Content -Raw -Encoding UTF8 .\parts-review\report.json | ConvertFrom-Json
.\guard.cmd part-edit original.prx parts-copy --workbook parts.xlsx --approve $plan.approval
~~~

若要先在聊天里挑选按钮，用空白 G 列的 `Parts` 清单做一次 `guard_part_edit` 预览。用 `guard_report` 查询报告，传入 `"view":"all","where":{"screen":"B101","field":"word_constant","contains":"步长"}`。返回部件 ID、原值、G 行号和备注。`contains` 可按键名、旧值、新值、回读值或备注做普通文字查找。省略 `contains` 可同时查看预设值和步长。命令行的对应操作如下。

~~~powershell
.\guard.cmd report parts-review\report.json --view all --screen B101 --field word_constant --contains "步长"
~~~

也可以把一组明确的旧值和新值写入 `edits.json`。例如把两个原步长都是 5 的按钮改成 10。请先核实实际 ID、原值、标签、加减方向与运算基准。用 `--edits edits.json` 替换上面两处 `--workbook parts.xlsx`。若部件不在清单内或原值不符，停止操作。MCP 可把数组直接传给 `guard_part_edit` 的 `edits`，确认后再用相同输入和摘要调用 `guard_part_apply`。

~~~json
[
  {"parts":["B101/SL_0002","B101/SL_0003"],"field":"word_constant","old":5,"new":10}
]
~~~

| 字段 | 适用范围 |
| --- | --- |
| `x`、`y` | 已解码的 Base 部件，非负整数像素。禁止超出画面或增加与相邻对象的重叠面积 |
| `width`、`height` | 支持的开关或灯，最少 8 像素。以实际原生试改的尺寸为准 |
| `fill_0`、`fill_1`、`frame_0`、`frame_1` | 标准 SW_PL001、LM_PL202 图形已导出的状态。填 `#RRGGBB`。自定义图形保持原状 |
| `word_constant` | 简单 16 位写入常数或加减步长，整数 0–32767。改数值不会自动重写标签，标签中的旧数字会触发复核 |
| `word_action` | 仅在已支持的加减动作间切换 `add` 与 `subtract`，始终提示复核。保留原有运算基准 |

先改址再改部件时，先生成地址副本。用其 `verified.prx` 重新导出 `Parts` 并预检，再从这份副本生成第二份工程。对最终工程重新 `export`，用原计划表与复导表执行 `verify`，核实第一轮修改。每一轮分别保留原生回读证据。不要复用上一轮的属性表或摘要。练习用的 `tools/native_demo.py` 会对虚构工程运行这两个步骤。

## English quick reference

Run section 1 in a fresh directory. `import-map` changes D100 and D110 to D220 and D230. The JSON rules additionally rename OK to Ready. Comparing with the source map tests the import. Use an independent point list to validate design intent. The two-row example only covers two addresses.

Start new rules or imports from a complete untouched Guard export with an empty G column. External maps are single visible `.xlsx` sheets with literal values. Keep the exact order and spelling of one header row below. Use one cell per header.

| Format | English column names |
| --- | --- |
| Address pairs | `old`, `new` |
| Exact slots | `screen`, `part`, `field`, `old`, `new` |
| Axes | `station`, `axis`, `name`, `new_name`, `position`, `new_position`, `command`, `new_command`, `feedback`, `new_feedback` |

Pairs cover all matching editable references with the same device and width. Axis tables identify rows by station and axis and match existing text, word address, bit command and lamp feedback by role and old value. Station numbers never imply screen numbers. Repeated labels bind only to pages containing a matched role, with one matching label per page. Inspect unassigned labels. When no address is supplied the name must be unique. Use exact slots for duplicates on one screen, an arithmetic base or an exception. Check omissions and coverage before accepting a draft.

`screens`, `parts` and `fields` intersect. `keep` excludes exact part or field IDs. `node` limits address offsets only. Use decimal offsets and literal text. With `conflict_policy=keep` all moves involved in an overlap are withdrawn. Restored addresses are checked again. Inspect the draft report's `held` view. The default is `block`. Other validation errors still block. `resolve_short` and `allow_d_zr` are explicit options for bare G addresses and same-device 16/32-bit D/ZR moves on MIT_SLMP and MIT_QETH. Review the final `draft.xlsx` against the saved project. Use the same reference file and policy flags at preview and apply. Inspect any review warnings independently before acknowledging them.

For component edits use the commands in section 4 on a trusted saved copy. To inspect candidate IDs before choosing edits, preview an untouched Parts workbook. Call `guard_report` with `view=all` and optional `where` filters for exact screen, part or field and a literal `contains` search. Export a separate Parts workbook. Enter changes in G or supply exact `edits` as shown. Supported Base parts can move. Supported switch/lamps can resize and stock SW_PL001 or LM_PL202 artwork can change listed state colors. Simple 16-bit presets and steps accept integers from 0 to 32767. Switching `add` and `subtract` requires review. Check captions separately. The native probe detects unsupported normalization. Reopen and compare a new output copy. After an address pass, take the property inventory from that verified copy. Re-export addresses from the final copy to check the first pass. No hardware is accessed.
