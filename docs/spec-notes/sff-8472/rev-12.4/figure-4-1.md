# 图 4-1：双线接口字段（SFF-8472 Rev 12.4）

一句话结论：规范里的 Figure 4-1 只有一张，同时画了 A0h / A2h 两个地址的字段分区与 A2h 127 页选择扇出的四类页；规范没有第二张图。

## 出处

- 图注原文：`Figure 4-1  2-wire Interface Fields`（12.4 作 `2-wire`，旧版作 `Two-wire`），位于第 4 节 Memory Organization 的 4.1 节，PDF 第 8 页。
- 4.2 Pages（p.8）只有一段话，没有图；页机制的规范条文在 10.3 Optional Page Select Byte [Address A2h, Byte 127] 与 Table 10-3（p.42）。
- 同章另有 Table 4-1 Data Fields - Address A0h（p.9）、Table 4-2 Data Fields - Address A2h（p.10）、Table 4-3 Data Fields - Address A2h Page Tables（p.10）。没有 Figure 4-2。

## 图里画了什么（目视读图：图内文字是位图，无文本层）

- 左列 A0h：Serial ID Defined by SFP MSA（96 字节）、Vendor Specific（32 字节）、Reserved, SFF-8079（128 字节）。
- 右列 A2h：Alarm and Warning Threshold（56 字节，0-55）、Cal Constants or Additional Enhanced Features（40 字节，56-95）、Real Time Diagnostic Interface（24 字节，96-119）、Vendor Specific（7 字节，120-126）、Page Select Byte (Optional)（127）。
- 从 127 扇出四支：Page 00h/01h（User Writable EEPROM 120 字节 128-247 + Vendor Specific 8 字节 248-255）、Page 02h（Control Functions）、Pages 03h-7Fh（Reserved）、Pages 80h-FFh（Vendor Specific）。

## 与本仓库的关系

- `tools/build.py` 的 `FIGURE_PAGE00` 切分点 248，与规范图的 128-247 / 248-255 一致。
- 本站按表 4-1 / 4-2 / 4-3 画边界（56-91 校准常数与 92-95 保留分开），规范图把 56-95 合并表述；`tests/test_figure.py` 已按表口径钉住，明确不照抄 PDF 截图的刻度 55/95/119/126。
- 因此本站这张图是「按表重绘的规范 Figure 4-1」：构图（两个地址列 + 页扇出）取自规范，分区边界取自表。

## 两处口径差异

- 字节 127 的称呼：Table 4-2 写作 `Table Select`（描述指向 Optional Page Select），10.3 与 Table 10-3 写作 `Optional Page Select`。本仓库统一用「页选择」，以 10.3 为准。
- SFF-8472 Rev 12.4.5（2025-07-07）的修订记录声明改过 Fig.4-1 的分配；本笔记只对 12.4 成立。

## 未核与待办

- snia.org 原件未取到（直连与代理均失败），以上基于仓库内本地 PDF；其 sha256 与 `specs/sff-8472/rev-12.4/source/manifest.json` 登记一致，版次依据 PDF 自述。
- `specs/sff-8472/rev-12.4/notes.md:5` 的「待核：图 4-1（双线字段框图）需重绘」表述本身没错，但应补一句「官方原图已含页扇出，非本站合并绘制」。`specs/` 按硬规则只读，此处只登记，留给维护者。
