# 表 9-12～9-15 位级投影工单草稿

已创建 [#45](https://github.com/Cwlrin/spec-atlas/issues/45)，下文保留拆票时的范围。实施和验收以 GitHub 工单为准。

- 标题为 `feat(site): 从 A2h 位数据生成表 9-12 至 9-15`
- 父工单为 [#43](https://github.com/Cwlrin/spec-atlas/issues/43)
- 标签为 `wayfinder:task` 和 `ready-for-agent`

## 目标

从现有 A2h 位定义生成 SFF-8472 Rev 12.4 表 9-12～9-15，不复制维护协议事实。

## 范围

- 实现确定性位级表投影，支持保留位、由多个 bit 节点组成的代码字段，以及适用的整字节行。
- 从 `data-src/sff-8472/rev-12.4/a2.json` 读取事实，呈现双语标签、字节/位范围和字段链接。
- 不编辑 `specs/`，不加入 PDF 或译文正文。

## 验收

- 测试逐表核验来源 bit 覆盖、保留位和多位代码组合；不存在遗漏或重复行。
- 渲染与链接可复现，并保留源数据中的组边界。
- 通过 `py -3 tools/build_data.py --check`、`py -3 tools/validate.py`、`py -3 tools/build_all.py --check --test`。
- 通过行覆盖测试后才将 9-12～9-15 标为 generated。

## 依赖

依赖 #43 研究结论。投影接口应供 9-16/9-17 后续任务复用。
