# 表 9-16、9-17 混合投影工单草稿

已创建 [#46](https://github.com/Cwlrin/spec-atlas/issues/46)，下文保留拆票时的范围。实施和验收以 GitHub 工单为准。

- 标题为 `feat(site): 从 A2h 字段和位数据生成表 9-16、9-17`
- 父工单为 [#43](https://github.com/Cwlrin/spec-atlas/issues/43)
- 标签为 `wayfinder:task` 和 `ready-for-agent`

## 目标

从既有 A2h 字段与位事实生成 SFF-8472 Rev 12.4 表 9-16、9-17。

## 范围

- 支持混合投影：16 位实时读数、字节 110 状态/控制位、字节 111 保留、字节 112–117 告警/警告位，以及 114/115 的 9-18/9-19 代码引用。
- 事实来源为 `data-src/sff-8472/rev-12.4/a2.json` 与已有 9-18/9-19 表数据，不复制译文表述。
- 确保高告警/警告位对应高阈值，低位对应低阈值；保留位明确呈现。
- 不编辑 `specs/`，不加入 PDF 或译文正文。

## 验收

- 测试逐地址/bit 核验所有生成行，包括保留位置、16 位跨度和 9-18/9-19 引用。
- 回归测试在高低位与阈值方向不一致时失败。
- 通过 `py -3 tools/build_data.py --check`、`py -3 tools/validate.py`、`py -3 tools/build_all.py --check --test`。
- 渲染与覆盖测试通过后才将 9-16/9-17 标为 generated。

## 依赖

依赖 #43 研究结论和 9-12～9-15 位级投影任务交付的可复用接口。
