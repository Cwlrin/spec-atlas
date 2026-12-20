# spec-atlas

> Bilingual, browsable SFF specs — register maps, tables, revision diffs.

把 SFF 系列规范做成可读、可对照、可版本比较的文档站。

## 当前范围
- 协议：SFF-8472（SFP+ 管理接口）
- 版本：Rev 12.4
- 寄存器块：A0h 字节 0-127 与 A2h 字节 0-127（各 128 个字节，全部收录）

## 目录
| 目录 | 作用 |
|---|---|
| `specs/` | 原始资料（PDF / 译文），只读；PDF 与译文不入库 |
| `data-src/` | 手写数据源（唯一手改的地方） |
| `data/` | 由 `tools/build_data.py` 从 `data-src/` 生成的结构化 JSON，不手改 |
| `schema/` | JSON Schema |
| `tools/` | 生成、构建、校验、校验和脚本 |
| `tests/` | 测试与固定数据 |
| `site/` | 站点源码（模板、样式、文案表） |
| `prototype/` | 设计原型归档（只读） |
| `archive/legacy/` | 旧产物 |
| `docs/adr/` | 架构决策记录 |

## 命令

需要 Python ≥ 3.10（只用标准库），无需 PDF 或译文。运行全部测试还需 Node.js，
请先确认 `node --version` 可用，无需安装 npm 包。以下在 Windows 仓库根目录执行，
其他平台将 `py -3` 换成 `python3`。

```sh
py -3 tools/build_all.py                  # 生成数据 → 校验 → 构建 dist/ → 检查站内链接
py -3 tools/build_all.py --check          # 检查数据漂移，在临时目录构建并查链
py -3 tools/build_all.py --check --test   # 推荐提交前执行；再运行全部测试，不覆盖 data/、dist/
```

默认模式会更新 `data/` 并重建 `dist/`，也可追加 `--test`。测试始终在临时副本中运行。
任一步失败立即停止；根据输出的命令、退出码和错误位置排查。若数据不一致，
先核对 `data-src/`，确认后用默认模式重新生成，检查 `git diff -- data`，不要手改 `data/`。
`dist/` 不进版本库。单独排查某一步时可以用：

```sh
py -3 tools/build_data.py             # data-src/ -> data/（规范化、排序、确定性输出）
py -3 tools/build_data.py --check     # 只比较不写；data/ 与 data-src/ 不一致就失败
py -3 tools/validate.py               # schema + 覆盖率 + 校验和规则 + 表引用
py -3 tools/build.py                  # data + site -> dist（先校验，不合法即停止）
py -3 tools/check_links.py dist       # 检查指定站点目录（默认 dist/）
py -3 tools/check_checksums.py --dump <file.json>   # 按数据里的规则校验转储校验和
py -3 tools/decode.py --dump <file.json>            # 把 A2h 实时量换算成 °C / V / mA / dBm
py -3 -m unittest discover -s tests   # 直接跑测试会重建本地 dist/，建议用上面的 --check --test
```


## 数据怎么来的

`data-src/` 是唯一手写的地方：地址、字节长度、位号、取值这些**事实**按规范正文整理，
说明文字是本项目自写的，不复制译文。`tools/build_data.py` 只做确定性规范化
（键顺序、缩进、LF），把结果写到 `data/`，因此 `data/` 永远可重建，
`--check` 保证两者不会悄悄漂移。

覆盖规则是硬约束：`data/` 里每个地址必须恰好被一条定义覆盖，
保留区也要显式写成 `reserved: true` 的条目——「没有定义」不能当「保留」用，
否则读者分不清是漏了还是确实没含义。

## 当前进度

- v1 核心能力已实现：A0h/A2h 0-127 寄存器映射、表格系统、实时量解码、搜索、双语、四套皮肤、移动端布局、寄存器托盘与全站免责声明。
- 图 4-1 已迁至 A2h 索引页，概览页保留双语小结与入口；实现和验收记录见 GitHub [#26](https://github.com/Cwlrin/spec-atlas/issues/26) 与 [#31](https://github.com/Cwlrin/spec-atlas/issues/31)。
- 当前实现规模与验收证据以代码、测试和 GitHub 工单为准；本节只记录里程碑状态，避免重复维护逐票清单。
- **后续方向**：补全范围内的待收录表格、增强字段关联，并在准备好第二个规范版本后开展版本差异工作；搜索别名（包括 `BR max`）已实现，见 GitHub [PR #42](https://github.com/Cwlrin/spec-atlas/pull/42)。后续优先级以开放工单为准。



## 新会话怎么开工

1. 读 `AGENTS.md`（硬规则与提交规范）、`GLOSSARY.md`（术语）、`docs/agents/*.md`（tracker 与标签）
2. 先查看 GitHub 当前开放工单，并阅读对应规格与验收条件
3. 选定一张工单后再实现；开始前确认主分支、工作树和依赖状态
4. 一票做完先验证、审查并更新工单，再开始下一票；中间可用 `/clear` 换干净窗口

## 环境要点

- **gh 需要代理**：`export HTTPS_PROXY=http://127.0.0.1:7890 HTTP_PROXY=http://127.0.0.1:7890 ALL_PROXY=http://127.0.0.1:7890`
- **git push 走 SSH**，不需要代理
- **PDF 与译文 md 不入库**，只在本地用于抽取；入库的是 `data/` 下的结构化 JSON
- 提交信息遵循约定式提交（钩子已启用，中文标题可用）

## 已实现（#3：A0h 全 128 字节）

- `data-src/sff-8472/rev-12.4/a0.json`：A0h 字节 0-127 的 32 条定义（含多字节字段与保留区），
  三个分组（基本 / 扩展 / 厂商特定 ID 字段），两条校验和规则（CC_BASE、CC_EXT）
- 位域：字节 64、65（选项）、92（诊断监测类型）、93（增强选项）逐位展开，保留位也写出来
- `schema/register-block.schema.json`：新增 `sections`、`checksums`、`bits`、`tableRefs`
- `tools/validate.py`：除 schema 外还查覆盖率（缺口/重叠/越界）、校验和规则自洽、
  位域只出现在单字节字段上、字段引用的表必须在表登记里——每条错误都带地址
- `tools/check_checksums.py`：按数据里声明的规则核对一份转储，失败时说清
  「哪个字节、应为多少、实际多少」
- `tools/build.py`：128 个地址各一页；字段页给出所属分组、字段地址范围、字段内序号、
  位定义、校验和说明；索引页按字段列一行（多字节字段给地址范围、只链首地址）
- 表格清单页 `dist/sff-8472/12.4/tables.html`：45 张表全部列出，未收录的标「待补」且**不给链接**
- `data-src/sff-8472/rev-12.4/table-registry.json`：表登记（表号、章节、标题、收录状态）
- 测试：`tests/test_a0_block.py`（覆盖率、校验和、表登记、死链）与既有产物测试

## 已实现（#6：A2h 0-127 与位域）


- `data-src/sff-8472/rev-12.4/a2.json`：A2h 字节 0-127 的 85 条定义，四个分组
  （告警与警告阈值 0-55 / 校准常数或附加增强特性 56-95 / 实时诊断量与状态/控制 96-111 /
  标志位与扩展控制 112-127），一条校验和规则（CC_DMI，0-94 之和的低 8 位写入 95）
- 阈值字段按量成对给出（高字节在低地址），说明里写明越过哪条阈值会置位哪个字节的哪一位
- 字节 56-91 的两个用途都写在同一条说明里：启用外部校准时是校准常数（表 9-6），
  未启用时是附加增强特性（表 9-11）；92-94 与 111 在两种用途下都保留，显式写成保留条目
- 位域：22 个字节逐位展开（176 个位节点），保留位也写出来；两位/四位代码
  （56、60、62 的 2 位代码，63-64、72-73 的位权组合，114/115 的高 4 位与低 4 位）一位一个节点，
  说明里交代该位在代码里的位置与位权
- 表登记里 4-2 由「待补」改为「由寄存器数据生成」，与 4-1 一致：清单页现在把它标成「已生成」

## 已实现（#10 皮肤与移动端）

- site/style.css 的首屏就是一组 token：颜色、圆角、字体、投影各自一个变量，
  结构规则一律用 var(--x) 引用，没有一处写死皮肤色
- 默认皮肤 E「极简萌」（中性底 + 一点蓝，圆角 14px）；另三套备选
  B 软糖卡片 / J 水彩静蓝 / M 初音未来用 [data-skin="b|j|m"] 覆盖同一批 token，
  不动任何结构
- 页头有一个皮肤下拉菜单（`<details>`，与语言切换并排）：展开是四套皮肤，
  收起时触发条上的圆点取 `--accent`、随当前皮肤变色——是提示不是标签，
  认名字得点开看；选择记 `localStorage["spec-atlas.skin"]`，刷新后保持，
  默认 E；`site/skin.js` 在 head 同步执行，只给 `<html>` 加/摘一个 `data-skin`
  属性，结构不受影响（理由与推翻「不加载脚本」那条取舍的经过见 DECISIONS.md）
- 对比度按 WCAG AA 校验（正文与链接都 ≥ 4.5:1），四套皮肤都过线
- 窄屏（≤ 40rem）：索引表藏掉「说明」列、表格清单藏掉「章节」列，
  表页的取值与说明各自折行；全页不再出现横向滚动
- 实测 1280 / 768 / 640 / 360 四个宽度 × 9 个页面（字段页、索引页、表页、
  表格清单、站首页）：36 组里 scrollWidth 都等于 clientWidth，表格容器自身
  也没有溢出

## 已实现（#4 概览页与免责声明）

站点根 `dist/index.html` 是入口页，三张卡分别讲清
一条两线总线、A0h/A2h 两个地址、内部/外部两种校准，块清单从 `data/` 生成；块页面的
面包屑能点回首页。全站 footer 带中英双语免责声明（非官方 / 版权归 SNIA / 译文仅供参考），
`tests/` 里遍历 `dist/**/*.html` 断言，新增页面自动纳入。首次访问提示条随 HTML 下发、
默认 `hidden`，由 `site/notice.js` 揭开；关掉后记 `localStorage["spec-atlas.notice"]`，
回访不再出现；禁写 localStorage 时当次仍能关，连读都抛（禁 cookie/沙箱）时首次访问照样看得到。

## 后续缺口与规划

以下是已识别但尚未排期的后续方向，不代表它们都属于 v1 范围；实施前应先建立 GitHub 工单并明确验收条件：

- 字段关联：阈值与告警/警告标志位之间尚无双向可点击跳转。
- 结构化 JSON 出口：尚未随站点发布；实施前需先评估版权边界。
- 版本页与版本差异：尚未引入第二个修订版，差异应由工具计算而非手写。
- 表格状态：`table-registry.json` 中的待补项既包括待核对的结构化内容，也包括已标明为示例或 v1 范围外的表；应按各项 `pendingReason` 分流，不视为统一待办。
- 真实转储覆盖面仍有限：目前有两份真实模块的 A2h 转储（Finisar FTLF8524P2BNV、FS SFP28-25GSR-85）；其校准常数恰好都是 1.0 / 0，外部校准算式由合成转储覆盖。


