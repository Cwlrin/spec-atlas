# 表 9-11 分组布局工单草稿

已创建 [#44](https://github.com/Cwlrin/spec-atlas/issues/44)，下文保留拆票时的范围。实施和验收以 GitHub 工单为准。

- 标题为 `feat(data): 表达 SFF-8472 表 9-11 分组布局`
- 父工单为 [#43](https://github.com/Cwlrin/spec-atlas/issues/43)
- 标签为 `wayfinder:task` 和 `ready-for-agent`

## 目标

以结构化元数据表达表 9-11 的分组标题与组合字节范围，不重复维护 A2h 每字节事实。

## 范围

- 扩展表数据模型与 schema，支持双语分组行、分组类别和跨字节范围。
- 依据 SFF-8472 Rev 12.4 的事实记录能力、状态、控制分组及其范围。
- 保持 `data-src/sff-8472/rev-12.4/a2.json` 为字节级事实来源。
- 不编辑 `specs/`，不加入 PDF 或译文正文。

## 验收

- `tools/build_data.py` 对新增元数据确定性规范化；严格 schema 拒绝未知键、非法地址范围和缺失双语字段。
- 测试证明分组范围无意外缺口/重叠，页面呈现保留组边界。
- 通过 `py -3 tools/build_data.py --check`、`py -3 tools/validate.py`、`py -3 tools/build_all.py --check --test`。
- 只有生成与覆盖测试通过后才将登记状态标为 generated。

## 依赖

依赖 #43 研究结论；不依赖位级投影任务。
