"""构建入口（单一接缝）：data/ + site/ -> dist/。

顺序：先按 schema 与位置校验数据，任何一处不合法就整个构建失败；
然后渲染字段页、块索引页与表格清单页，最后拷贝静态资源。产物只由输入决定
（无时间戳、无随机顺序），因此连续两次构建的产物逐字节一致。

双语：每条用户可见文案都渲染成中英两版并存的一个节点（<span class="i18n">），
由根元素 <html data-lang="zh|en"> 决定显示哪一版。切换只改这个属性，
不重建页面、不换 URL，所以切换后停在当前页。界面文案在 site/i18n.json；
字段名与说明直接复用 data/ 里成对存放的 {zh, en}。

地址与条目是两层：一条 byte 覆盖 [address, address+length)，索引按条目列
（多字节字段给地址范围、只链到首地址），字段页则每个地址一页，页面上说清
「这是哪个字段的第几个字节」以及所属分组。
"""

from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import units  # noqa: E402  同目录脚本，按路径导入
import validate as schema_check  # noqa: E402  同目录脚本，按路径导入

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA = ROOT / "data"
DEFAULT_DIST = ROOT / "dist"
DEFAULT_SITE = ROOT / "site"
DEFAULT_SCHEMA = ROOT / "schema"
COPY_FILE = "i18n.json"

LANGS = ("zh", "en")
DEFAULT_LANG = "zh"
# 默认皮肤是「没有 data-skin 属性」的 E：它由 style.css 的 :root 定义，
# 所以这里的默认值只用于切换器的初始 aria-pressed，不进任何 HTML 属性。
DEFAULT_SKIN = "e"
# 皮肤标识与 style.css 的 [data-skin] 块、页面按钮的 data-skin-set 同序同值。
SKINS = ("e", "b", "j", "m")

# 原样拷进产物的静态资源：页面只按相对路径引用它们。
ASSETS = ("style.css", "lang.js", "notice.js", "skin.js", "tray.js", "figure-link.js")

for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="replace")

TEMPLATE_SLOT = re.compile(r"\{\{(\w+)(?::(raw|attr))?\}\}")
# 只有 {{bi:...}} / {{bi_plain:...}} 是文案槽；其余 {{...}} 归 render() 管，
# 两者不能抢同一个占位符。
COPY_SLOT = re.compile(r"\{\{(bi|bi_plain):(\w+(?:\.\w+)*)\}\}")
FIELD_SLOT = re.compile(r"\{(\w+)\}")
MARKUP = re.compile(r"</?(?:strong|em|b|i|code|br)\s*/?>")

_ALLOWED_MARKUP = ("<strong>", "</strong>", "<em>", "</em>", "<code>", "</code>")


def fail(message):
    """构建失败的唯一出口：说清哪里错了，别丢一段 traceback 给使用者。"""
    raise SystemExit("构建失败：" + message)


def escape_copy(text):
    """界面文案允许少量固定标签（强调、代码），其余尖括号与 & 全部转义。"""
    kept = []

    def stash(match):
        kept.append(match.group(0))
        return "\x00%d\x00" % (len(kept) - 1,)

    text = MARKUP.sub(stash, text)
    text = html.escape(text, quote=False)
    for index, tag in enumerate(kept):
        if tag not in _ALLOWED_MARKUP:
            fail("文案里出现了不支持的标签 %r（只允许 strong/em/code）" % (tag,))
        text = text.replace("\x00%d\x00" % (index,), tag)
    return text


def escape_data(text):
    """数据里的字符串一律当纯文本：数据不该夹带 HTML，尖括号全部转义。"""
    return html.escape(text, quote=False)


def switch_values(copy, switch_templates):
    """页头两种切换器的初始渲染。模板从哪来由调用方给，算法只留这一份。"""
    lang_template, skin_template = switch_templates
    return {
        "lang_switch": switcher(copy, lang_template, DEFAULT_LANG, LANGS),
        "skin_switch": switcher(copy, skin_template, DEFAULT_SKIN, SKINS),
    }


def switcher(copy, template, current, options):
    """渲染一个切换器：当前项 aria-pressed=true，其余 false。

    语言两态、皮肤四态，形状一样、只有选项集不同，所以算法只留这一份。
    两边各写一遍的话，改一处漏一处，页头会一半按新规则、一半按旧规则渲染。
    页面加载后脚本会按 localStorage 重新标一次，因此这里只要构建期的默认值。
    """
    return render(
        copy.expand(template),
        {
            "pressed_" + option: "true" if current == option else "false"
            for option in options
        },
    )


def plain(text):
    """把文案里的标签剥掉，留下可放进属性或 <title> 的纯文本。"""
    return html.unescape(MARKUP.sub("", escape_copy(text)))


def substitute(pattern, template, values, mode):
    """单遍替换占位符。

    mode="copy"：取值是界面文案，先过 escape_copy；缺失直接构建失败
                 （文案表与代码必须同步）。
    mode="page"：取值是页面片段或算好的字符串，缺失容忍（返回原样）。
    """
    missing = []

    def replace(match):
        key = match.group(1)
        if key not in values:
            missing.append(key)
            return match.group(0)
        value = str(values[key])
        if mode == "copy":
            return escape_copy(value)
        return value

    filled = pattern.sub(replace, template)
    if missing and mode == "copy":
        fail("文案缺少占位符取值: %s" % ", ".join(sorted(set(missing))))
    return filled


def bilingual(zh_html, en_html):
    """中英两版并存的一个节点：属性里存两版原文，内层按语言显示其中一版。

    入参必须是**已经转义过**的 HTML：转义策略由调用方决定，模型层不代劳。
    """
    return (
        '<span class="i18n" data-zh="%s" data-en="%s">'
        '<span class="i18n-zh" lang="zh-CN">%s</span>'
        '<span class="i18n-en" lang="en">%s</span>'
        "</span>"
        % tuple(
            [
                html.escape(html.unescape(zh_html), quote=True),
                html.escape(html.unescape(en_html), quote=True),
                zh_html,
                en_html,
            ]
        )
    )


def load_copy(site_dir):
    """读界面文案表：每个键都必须同时有中英两版，缺一版就构建失败。"""
    path = Path(site_dir) / COPY_FILE
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        fail("读不到文案表 %s：%s" % (path, exc))
    except json.JSONDecodeError as exc:
        fail("文案表 %s 不是合法 JSON：%s" % (path, exc))
    problems = []
    for key, value in entries.items():
        if not isinstance(value, dict):
            problems.append("%s: 必须是 {zh, en} 对象" % (key,))
            continue
        for lang in LANGS:
            text = value.get(lang)
            if not isinstance(text, str) or not text.strip():
                problems.append("%s: 缺少 %s 版文案" % (key, lang))
    if problems:
        fail("文案表不完整（%d 处）：%s" % (len(problems), "; ".join(problems)))
    return entries


class Copy:
    """模板取文案的唯一入口：一个键 -> 已转义的中英两版。

    来源有两处：site/i18n.json 的界面文案，和数据里本就成对的 {zh, en}
    （字段名、说明）。后者原样转义，不参与占位符填充。
    """

    def __init__(self, entries, values):
        self.entries = entries
        self.values = values

    def pair(self, key):
        entry = self.entries.get(key)
        if entry is not None:
            return tuple(
                substitute(FIELD_SLOT, entry[lang], self.values, "copy")
                for lang in LANGS
            )
        field = self.values.get(key)
        if isinstance(field, dict) and "zh" in field and "en" in field:
            return tuple(escape_data(field[lang]) for lang in LANGS)
        fail("文案表缺少键 %r" % (key,))

    def expand(self, template):
        """把 {{bi:key}} 展开成双语节点，{{bi_plain:key}} 展开成纯文本节点。"""

        def replace(match):
            kind, key = match.group(1), match.group(2)
            zh, en = self.pair(key)
            if kind == "bi_plain":
                return bilingual(plain(zh), plain(en))
            return bilingual(zh, en)

        return COPY_SLOT.sub(replace, template)

    def with_values(self, **extra):
        """同一份文案表、换一套占位符取值（例如把校验和区间填进去）。"""
        return Copy(self.entries, dict(self.values, **extra))


def render(template, values):
    """替换 {{key}} / {{key:raw}} / {{key:attr}}；页面片段用 :raw 原样插入。"""

    def replace(match):
        key, mode = match.group(1), match.group(2)
        if key not in values:
            fail("模板缺少占位符取值: %s" % (key,))
        value = str(values[key])
        if mode == "raw":
            return value
        if mode == "attr":
            return html.escape(value, quote=True)
        return html.escape(value)

    return TEMPLATE_SLOT.sub(replace, template)


def revision_label(store_name):
    """存储目录 rev-12.4 -> 展示与 URL 用的 12.4。"""
    return store_name[4:] if store_name.startswith("rev-") else store_name


def hex_address(address):
    return "0x%02X" % address


def block_label(block):
    """a0 -> A0h"""
    return block[0].upper() + block[1:] + "h"


def load_blocks(data_dir):
    """读出每个寄存器块，以及与之同目录的表登记。

    返回 (blocks, registries)：blocks 是 [(spec, revision, block, document)]，
    registries 是 {(spec, revision): 表登记文档}。
    """
    blocks = []
    registries = {}
    for path in sorted(Path(data_dir).rglob("*.json")):
        relative = path.relative_to(Path(data_dir))
        if len(relative.parts) != 3:
            continue
        document = json.loads(path.read_text(encoding="utf-8"))
        spec, revision_dir = relative.parts[0], relative.parts[1]
        if schema_check.is_registry(path):
            registries[(spec, revision_label(revision_dir))] = document
            continue
        blocks.append((spec, revision_label(revision_dir), path.stem, document))
    return blocks, registries


def load_tables(data_dir):
    """读出 tables/ 下的表文件：{(spec, revision): {表号: 表文档}}。

    表与寄存器块是两种文档，但都从同一棵数据目录读；表多一层 tables/，
    因此不能复用 load_blocks 的「三层路径」判据（#5）。
    """
    tables = {}
    for path in sorted(Path(data_dir).rglob("*.json")):
        if not schema_check.is_table_file(path):
            continue
        parts = path.relative_to(Path(data_dir)).parts
        spec, revision = parts[0], revision_label(parts[1])
        document = json.loads(path.read_text(encoding="utf-8"))
        tables.setdefault((spec, revision), {})[schema_check.table_number_of(path)] = document
    return tables


def byte_pair(field):
    """数据里的 {zh, en} 字段 -> 已转义的 (zh, en)。"""
    return escape_data(field["zh"]), escape_data(field["en"])


def hex_span(start, length):
    """一个字段覆盖的地址：单字节给一个地址，多字节给范围。"""
    if length == 1:
        return hex_address(start)
    return "%s-%s" % (hex_address(start), hex_address(start + length - 1))


def grouped_table_document(block_document, entry, href_prefix):
    """按登记中的范围合并相邻字段。校验器已核对每个地址的 tableRefs。"""
    positions = {
        address: field
        for field in block_document["bytes"] if entry["number"] in field.get("tableRefs", [])
        for address in range(field["address"], field["address"] + field.get("length", 1))
    }
    sections = []
    for group in entry["groups"]:
        rows = []
        for span in group["ranges"]:
            start, end = span["start"], span["end"]
            address = str(start) if start == end else "%d-%d" % (start, end)
            length = str(end - start + 1)
            rows.append({
                "cells": [{"zh": address, "en": address}, {"zh": length, "en": length}, span["name"]],
                "href": href_prefix + "%d.html" % positions[start]["address"],
            })
        sections.append({"heading": group["heading"], "rows": rows})
    label = block_label(block_document["block"])
    return {
        "columns": [
            {"zh": "%s 地址" % label, "en": "%s address" % label},
            {"zh": "字节数", "en": "Bytes"},
            {"zh": "名称", "en": "Name"},
        ],
        "sections": sections,
        "note": entry.get("note"),
    }


def bit_rows(field, href_prefix, *, merge_reserved=True):
    """高位节点给出组合码下界和整组说明。仅合并含义相同且相邻的保留位。"""
    address = field["address"]
    href = href_prefix + "%d.html" % address
    if "bits" not in field:
        span = "%d-0" % (field.get("length", 1) * 8 - 1)
        yield span, field.get("enhancedName", field["name"]), field["description"], href
        return
    bits = sorted(field["bits"], key=lambda bit: -bit["bit"])
    if [bit["bit"] for bit in bits] != list(range(7, -1, -1)):
        fail("地址 %d 的位级表要求每一位恰好出现一次" % address)
    index = 0
    while index < len(bits):
        first = bits[index]
        high = first["bit"]
        group = first.get("group", {})
        low = group.get("low", high)
        if merge_reserved and first.get("reserved"):
            for other in bits[index + 1:]:
                if (not other.get("reserved") or other["name"] != first["name"]
                        or other["description"] != first["description"]):
                    break
                low = other["bit"]
        span = str(high) if high == low else "%d-%d" % (high, low)
        yield span, group.get("name", first["name"]), first["description"], href + "#bit%d" % high
        index += high - low + 1


def mixed_sections(fields, href_prefix, table_number, files):
    """读数占整行，状态与标志逐位展示，速率代码链接同字段引用的代码表。"""
    sections = []
    previous = None
    for field in fields:
        reading = field.get("length", 1) > 1
        if reading != previous:
            if reading:
                heading = {"zh": "实时读数", "en": "Real-time readings"}
            elif previous is True:
                heading = {"zh": "状态与控制", "en": "Status and control"}
            else:
                heading = {"zh": "告警、控制与警告", "en": "Alarms, controls and warnings"}
            sections.append({"heading": heading, "rows": []})
            previous = reading
        refs = [ref for ref in field["tableRefs"] if ref != table_number]
        if len(refs) > 1 or (refs and refs[0] not in files):
            fail("表 %s 地址 %d 的代码表引用不明确或缺失" % (table_number, field["address"]))
        for row in projected_rows(field, href_prefix, merge_reserved=False):
            if refs:
                code = refs[0]
                row["cells"][-1] = field["description"]
                row["codeTable"] = code
            sections[-1]["rows"].append(row)
    return sections


def projected_rows(field, href_prefix, *, merge_reserved):
    start = field["address"]
    length = field.get("length", 1)
    address = str(start) if length == 1 else "%d-%d" % (start, start + length - 1)
    for span, name, description, href in bit_rows(field, href_prefix, merge_reserved=merge_reserved):
        yield {
            "cells": [{"zh": address, "en": address}, {"zh": span, "en": span}, name, description],
            "href": href,
        }


def generated_table_document(block_document, block, href_prefix="", table_number=None,
                             generated_filter=None, files=None):
    """表 4-1 / 4-2 按块生成，表 9-5 只取引用该表的字段。

    bitRows 把字段进一步拆成位或组合码，分组沿用块的分组。单独维护一份内容
    只会与字段页打架：改一处地址要记得改两处，忘一次就出现互相矛盾的页面。
    因此只在构建期生成，数据源里没有对应的 table-*.json（校验器也会拦住
    给 generated 的表补文件这种重复维护）。

    href_prefix 由调用方按页面位置给：表页在 table/ 下，字段页在 <块>/ 下，
    两者对同一个地址的相对路径不同，这里不替调用方猜。
    """
    if generated_filter not in (None, "tableRefs", "bitRows", "mixedRows"):
        fail("表 %s 使用未知生成筛选器 %r" % (table_number, generated_filter))
    label = block_label(block)
    columns = [
        {"zh": "%s 地址" % label, "en": "%s address" % label},
        {"zh": "字节数", "en": "Bytes"},
        {"zh": "名称", "en": "Name"},
        {"zh": "说明", "en": "Description"},
    ]
    fields = sorted(block_document["bytes"], key=lambda item: item["address"])
    if generated_filter in ("bitRows", "mixedRows"):
        columns[1] = {"zh": "位", "en": "Bits"}
    if generated_filter:
        fields = [item for item in fields if table_number in item.get("tableRefs", [])]
    if generated_filter == "mixedRows":
        sections = mixed_sections(fields, href_prefix, table_number, files or {})
    else:
        sections = field_sections(block_document, fields, href_prefix, generated_filter)
    if generated_filter and not sections:
        fail("表 %s 没有匹配的结构化字段" % (table_number,))
    return {
        "columns": columns,
        "sections": sections,
        "where": (
            {
                "zh": "%s 中引用表 %s 的字段" % (label, table_number),
                "en": "%s fields referencing Table %s" % (label, table_number),
            }
            if generated_filter
            else {
                "zh": "地址 %s，字节 0-%d（共 %d 个字节）"
                % (label, block_document["size"] - 1, block_document["size"]),
                "en": "Address %s, bytes 0-%d (%d bytes)"
                % (label, block_document["size"] - 1, block_document["size"]),
            }
        ),
    }


def field_sections(block_document, fields, href_prefix, generated_filter):
    sections = []
    for section in block_document.get("sections", []):
        rows = []
        for byte in fields:
            if not section["start"] <= byte["address"] <= section["end"]:
                continue
            if generated_filter == "bitRows":
                rows.extend(projected_rows(byte, href_prefix, merge_reserved=True))
                continue
            length = byte.get("length", 1)
            if generated_filter:
                address = str(byte["address"])
                if length > 1:
                    address += "-%d" % (byte["address"] + length - 1)
            else:
                address = hex_span(byte["address"], length)
            rows.append(
                {
                    "cells": [
                        {"zh": address, "en": address},
                        {"zh": str(length), "en": str(length)},
                        byte["name"],
                        byte["description"],
                    ],
                    # 第一格链到该字节的字段页；相对路径由调用方按页面位置给前缀。
                    "href": href_prefix + "%d.html" % (byte["address"],),
                }
            )
        if rows:
            sections.append({"heading": section["name"], "rows": rows})
    return sections


def cell_html(cell):
    """表格的一格：数据里的 {zh, en}，转义后成对渲染。"""
    return bilingual(*byte_pair(cell))


def row_html(row, width):
    """表的一行：group 行横跨整行，其余一行一列；带 href 的首格是链接。"""
    if row.get("kind") == "group":
        return '<tr class="group"><td colspan="%d">%s</td></tr>' % (
            width,
            cell_html(row["cells"][0]),
        )
    cells = []
    for index, cell in enumerate(row["cells"]):
        filled = cell_html(cell)
        if index == 0 and row.get("href"):
            filled = '<a href="%s">%s</a>' % (html.escape(row["href"], quote=True), filled)
        if index == width - 1 and row.get("codeTable"):
            code = html.escape(row["codeTable"], quote=True)
            # 表页与字段页都在修订版目录的下一级。
            filled += ' <a href="../table/%s.html">%s</a>' % (
                code, bilingual("表 " + code, "Table " + code),
            )
        cells.append("<td>%s</td>" % (filled,))
    return "<tr>%s</tr>" % ("".join(cells),)


def table_html(document):
    """把一张表铺成 HTML：一个分组建一张表，分组标题用 h2。

    表页与字段页里的就地展开都走这一个函数：同一份数据不该有两种读法，
    也免得表页修好一处、字段页还留着旧样子。
    """
    width = len(document["columns"])
    head = "<tr>%s</tr>" % "".join(
        "<th>%s</th>" % (cell_html(cell),) for cell in document["columns"]
    )
    parts = []
    for section in document.get("sections", []):
        heading = section.get("heading")
        title = "<h2>%s</h2>" % (cell_html(heading),) if heading else ""
        rows = "\n        ".join(row_html(row, width) for row in section["rows"])
        parts.append(
            '<section class="table-section">%s\n      '
            '<table class="byte-table table-detail"><thead>%s</thead><tbody>\n        '
            "%s\n      </tbody></table></section>" % (title, head, rows)
        )
    return "\n    ".join(parts)


def table_note_html(note, copy):
    """表自己的说明（数据里有才渲染）：一处说清整张表的来历或约束。"""
    if not note:
        return ""
    return '<p class="table-note">%s</p>' % (cell_html(note),)


def table_footnotes_html(document, copy):
    """表注：正文里的上标要靠它落地，字段页里就地展开时也必须带上。"""
    notes = document.get("footnotes") or []
    if not notes:
        return ""
    items = "\n        ".join("<li>%s</li>" % (cell_html(note),) for note in notes)
    return (
        '<section class="table-footnotes"><h2>%s</h2><ol>\n        %s\n      </ol></section>'
        % (bilingual(*copy.pair("table.footnotes")), items)
    )


class TableSet:
    """一个修订版的表：登记、表文件，以及由寄存器数据现算的那几张。

    字段页的就地展开、表索引的链接、表页本身都从这里取文档：哪张表可读、
    哪张表只有一句原因，只在这一处判断。三处各自猜一遍，就会出现
    「索引给了链接、字段页却打不开」这种只有读者才发现的死链。
    """

    def __init__(self, spec, revision, registry, blocks, files):
        self.spec = spec
        self.revision = revision
        self.registry = registry or {}
        self.blocks = blocks
        self.files = files or {}

    def entry(self, number):
        """登记里的一条；没有这张表就返回 None（调用方负责说清缺什么）。"""
        for table in self.registry.get("tables", []):
            if table.get("number") == number:
                return table
        return None

    def document(self, number, href_prefix=""):
        """一张表的内容。待补的表返回 None——它没有可比的内容，也不该有空壳页面。

        collected 读表文件；generated 由寄存器数据现算。文件缺失时直接构建失败：
        登记说「可读」而文件不在，是数据错，不是待补。
        """
        entry = self.entry(number)
        if entry is None:
            return None
        status = table_status(entry)
        if status == "collected":
            document = self.files.get(number)
            if document is None:
                fail("表 %s 标为 collected，但没有对应的表文件" % (number,))
            return document
        if status == "generated":
            source = entry.get("generatedFrom")
            block_document = self.blocks.get(source)
            if block_document is None:
                fail("表 %s 声明由 %r 生成，但这个修订版没有该数据块" % (number, source))
            if entry.get("groups"):
                return grouped_table_document(block_document, entry, href_prefix)
            return generated_table_document(
                block_document,
                source,
                href_prefix,
                number,
                entry.get("generatedFilter"),
                self.files,
            )
        return None

    def inline_prefix(self, number, current_block):
        """就地展开时，生成表的行要链回它自己的字段页。

        同块时目标就在相邻文件；跨块才要绕一层。猜错的话，展开出来的
        表看起来正常，每一行却都指向别的块。
        """
        entry = self.entry(number)
        source = entry.get("generatedFrom") if entry else None
        if not source or source == current_block:
            return ""
        return "../%s/" % (source,)

    def page_prefix(self, number):
        """表页在 table/ 下：生成表的行从这里绕回块目录。"""
        entry = self.entry(number)
        source = entry.get("generatedFrom") if entry else None
        return "../%s/" % (source,) if source else ""


class SitePage:
    """站点某一页的公共部分：文案表、相对路径、语言切换器。

    字段页、索引页、表格清单页只有各自的内容块不同，外壳与路径算法共用一份。
    """

    def __init__(self, entries, spec, revision, depth):
        self.entries = entries
        self.spec = spec
        self.revision = revision
        self.values = {
            "default_lang": DEFAULT_LANG,
            "spec": spec.upper(),
            "revision": revision,
            "style_href": "../" * depth + "style.css",
            "lang_href": "../" * depth + "lang.js",
            "skin_href": "../" * depth + "skin.js",
            "search_href": "../" * depth + "search.js",
            "notice_href": "../" * depth + "notice.js",
            "figure_link_href": "../" * depth + "figure-link.js",
            # 「见图 4-1」的脚本只随折叠块一起出现：没有图的页面不下载它（#30）。
            "figure_link_script": "",
            # 深度就是当前目录到 dist/ 的层数，往上走这么多层正好落在站点根。
            "home_href": "../" * depth + "index.html",
            # 字段页与索引页同目录，索引导航就是相邻文件，不必绕回站点根。
            "index_href": "index.html",

        }

    def finish(self, template, switch_templates, values):
        """填模板：先补语言与皮肤切换器，再渲染。子类把自己的内容块放进 values。"""
        self.copy = Copy(self.entries, dict(self.values, **values))
        return render(
            self.copy.expand(template),
            dict(
                self.values,
                **values,
                **switch_values(self.copy, switch_templates),
            ),
        )

    def byte_copy(self, byte):
        values = dict(self.values)
        values.update(
            {
                "address": byte["address"],
                "address_hex": hex_address(byte["address"]),
                "length": byte.get("length", 1),
                "name_zh": byte["name"]["zh"],
                "name_en": byte["name"]["en"],
                "name": byte["name"],
                "description": byte["description"],
            }
        )
        return Copy(self.entries, values)

    def titles(self, copy, key):
        return titles(copy, key)



class Page(SitePage):
    """一个寄存器块的一页：字段内容、地址定位、各类片段。"""

    def __init__(
        self, entries, spec, revision, block, document, depth, registry, tables=None,
        search_aliases=None,
    ):
        super().__init__(entries, spec, revision, depth)
        self.block = block
        self.document = document
        self.registry = registry
        self.tables = tables
        self.search_aliases = search_aliases
        self.values.update(
            {
                "block": block_label(block),
                "size": document["size"],
                # 字段页与索引页同目录，索引导航就是相邻文件，不必绕回站点根。
                "index_href": "index.html",
            }
        )
        self.copy = Copy(entries, self.values)

    # ---- 地址 -> 条目 ---------------------------------------------------

    def entry_of(self, address):
        for byte in self.document["bytes"]:
            if byte["address"] <= address < byte["address"] + byte.get("length", 1):
                return byte
        fail("地址 %d 没有任何定义" % (address,))

    def section_of(self, address):
        for section in self.document.get("sections", []):
            if section["start"] <= address <= section["end"]:
                return section
        return None

    def rule(self, rule_id):
        for rule in self.document.get("checksums", []):
            if rule["id"] == rule_id:
                return rule
        return None

    # ---- 各种片段 -------------------------------------------------------

    def byte_copy(self, byte, address):
        """页面文案的占位符：address 是**当前访问的地址**，不是条目起点。

        多字节字段每个地址一页，标题里的地址必须是这一页的地址，否则
        0x14-0x23 的十六页会全都自称 0x14。
        """
        return Copy(
            self.entries,
            dict(
                self.values,
                address=address,
                address_hex=hex_address(address),
                field_address_hex=hex_address(byte["address"]),
                length=byte.get("length", 1),
                name_zh=byte["name"]["zh"],
                name_en=byte["name"]["en"],
                name=byte["name"],
                description=byte["description"],
            ),
        )

    def section_html(self, address):
        section = self.section_of(address)
        if section is None:
            return ""
        return "%s（%s–%s）" % (
            bilingual(*byte_pair(section["name"])),
            hex_address(section["start"]),
            hex_address(section["end"]),
        )

    def field_html(self, byte):
        """字段名 + 地址范围，让「这个地址属于哪个字段」一眼可见。"""
        name = bilingual(*byte_pair(byte["name"]))
        length = byte.get("length", 1)
        start = hex_address(byte["address"])
        if length == 1:
            return "%s（%s）" % (name, start)
        return "%s（%s-%s）" % (name, start, hex_address(byte["address"] + length - 1))

    def offset_html(self, byte, offset):
        """多字节字段要说清自己是第几个字节，否则读者无法定位。"""
        length = byte.get("length", 1)
        if length == 1:
            return ""
        copy = self.copy.with_values(offset=offset + 1, length=length)
        return '<p class="byte-offset">%s</p>' % (
            bilingual(*copy.pair("byte.offset_value")),
        )

    # 页面上的示例读数：温度那一对（6400 -> 25.000 °C）直接来自表 9-2，
    # 其余四个取各自量程中点附近的整数；换算值现算，不手抄。
    ENCODING_EXAMPLE_RAW = {
        "temperature": 6400,
        "voltage": 34272,
        "bias-current": 4344,
        "tx-power": 10000,
        "rx-power": 10000,
    }

    def encoding_html(self, byte, address):
        """「这个数怎么读」：位数与符号、LSB、换算公式、示例与 dBm 表示。

        换算区块只挂在字段首地址上——多字节字段的每个地址各挂一遍同样的公式
        没有信息量，反而把「这里是一个数」拆散。占位符只填纯文本：这里填的是
        文案里的字，不能是已经成形的双语节点。
        """
        encoding = byte.get("encoding")
        if not encoding or address != byte["address"]:
            return ""
        quantity = encoding["quantity"]
        divisor = encoding["divisor"]

        def plain_pair(key, **values):
            return tuple(plain(text) for text in self.copy.with_values(**values).pair(key))

        def split_pair(key, zh_values, en_values):
            """同一句文案，中英两版各填自己的占位符——量程本来就是两种写法。"""
            return (
                plain_pair(key, **zh_values)[0],
                plain_pair(key, **en_values)[1],
            )

        def dt(key, **values):
            return "<dt>%s</dt>" % (bilingual(*plain_pair(key, **values)),)

        def dd(pair):
            return "<dd>%s</dd>" % (bilingual(*pair),)

        range_zh, range_en = split_pair(
            "encoding.range.%s" % (quantity,), {}, {}
        )
        lsb_zh, lsb_en = split_pair("encoding.lsb.%s" % (quantity,), {}, {})
        unit = plain_pair("encoding.unit.%s" % (encoding["unit"],))

        format_key = "encoding.format_%s" % (encoding["raw"],)
        rows = [
            dt("encoding.raw"),
            dd(split_pair(format_key, {"lsb": lsb_zh}, {"lsb": lsb_en})),
            dt("encoding.value"),
        ]
        if quantity == "rx-power":
            rows.append(
                dd(
                    split_pair(
                        "encoding.scale_polynomial",
                        {"range": range_zh},
                        {"range": range_en},
                    )
                )
            )
        else:
            rows.append(
                dd(
                    split_pair(
                        "encoding.scale_internal",
                        {"divisor": divisor, "range": range_zh},
                        {"divisor": divisor, "range": range_en},
                    )
                )
            )
            rows.append(dd(plain_pair("encoding.scale_external", divisor=divisor)))

        rows.append(dd(plain_pair("encoding.calibration_mode")))

        if encoding.get("dbm"):
            rows.append(dt("encoding.dbm_label"))
            rows.append(dd(plain_pair("encoding.dbm")))

        raw_example = self.ENCODING_EXAMPLE_RAW.get(quantity)
        if raw_example is not None:
            value = units.scaled(raw_example, encoding["raw"], divisor)
            if encoding.get("dbm"):
                in_dbm = units.dbm(value)
                rows.append(
                    dd(
                        split_pair(
                            "encoding.example_value_dbm",
                            {
                                "raw": raw_example,
                                "value": units.format_value(value),
                                "unit": unit[0],
                                "dbm": "—" if in_dbm is None else "%.2f" % (in_dbm,),
                            },
                            {
                                "raw": raw_example,
                                "value": units.format_value(value),
                                "unit": unit[1],
                                "dbm": "—" if in_dbm is None else "%.2f" % (in_dbm,),
                            },
                        )
                    )
                )
            else:
                rows.append(
                    dd(
                        split_pair(
                            "encoding.example_value",
                            {
                                "raw": raw_example,
                                "value": units.format_value(value),
                                "unit": unit[0],
                            },
                            {
                                "raw": raw_example,
                                "value": units.format_value(value),
                                "unit": unit[1],
                            },
                        )
                    )
                )

        return '<section class="encoding"><h2>%s</h2><dl>%s</dl></section>' % (
            bilingual(*plain_pair("encoding.title")),
            "".join(rows),
        )


    def reserved_html(self, byte):
        if not byte.get("reserved"):
            return ""
        return '<p class="byte-reserved">%s</p>' % (
            bilingual(*self.copy.pair("byte.reserved")),
        )

    def bits_html(self, byte):
        """位定义表：一位一行；保留位也写出来，免得读者以为漏了。"""
        bits = byte.get("bits")
        if not bits:
            return ""
        head = "".join(
            "<th>%s</th>" % (bilingual(*self.copy.pair(key)),)
            for key in ("bit.col.bit", "bit.col.name", "bit.col.description")
        )
        rows = []
        for bit in sorted(bits, key=lambda item: -item["bit"]):
            rows.append(
                '<tr class="%s"><td id="bit%d"><code>%d</code></td>'
                "<td>%s</td><td>%s</td></tr>"
                % (
                    "reserved" if bit.get("reserved") else "defined",
                    bit["bit"],
                    bit["bit"],
                    bilingual(*byte_pair(bit["name"])),
                    bilingual(*byte_pair(bit["description"])),
                )
            )
        return (
            '<section class="bits"><h2>%s</h2><table class="bit-table">'
            "<thead><tr>%s</tr></thead><tbody>%s</tbody></table></section>"
            % (bilingual(*self.copy.pair("byte.bits")), head, "".join(rows))
        )

    def checksum_html(self, byte, address):
        """校验和：本字节是什么校验和，以及本字节被哪条规则覆盖。"""
        parts = []
        rule_id = byte.get("checksumFor")
        if rule_id:
            rule = self.rule(rule_id)
            if rule is None:
                fail("地址 %d 声明 checksumFor %r，但没有这条规则" % (address, rule_id))
            copy = self.copy.with_values(
                start=hex_address(rule["start"]), end=hex_address(rule["end"])
            )
            parts.append(
                "<p><strong>%s</strong> · %s</p>"
                % (
                    bilingual(*byte_pair(rule["name"])),
                    bilingual(*copy.pair("byte.checksum_rule")),
                )
            )

        covering = [
            rule
            for rule in self.document.get("checksums", [])
            if rule["start"] <= address <= rule["end"]
        ]
        if covering:
            parts.append(
                '<p class="byte-covered">%s：%s</p>'
                % (
                    bilingual(*self.copy.pair("byte.checksum_target_of")),
                    "、".join(bilingual(*byte_pair(item["name"])) for item in covering),
                )
            )
        if not parts:
            return ""
        return '<section class="checksum">%s</section>' % ("".join(parts),)

    def tables_html(self, byte):
        """正文里的「见表 X-Y」：可读的就地展开，未收录的给出原因。

        展开用 <details>：不依赖脚本、不导航，浏览器原生就能开合；
        这就满足了「点开就地显示，不离开当前页」，也不必为了它多写一份
        前端状态。待补的表没有内容可展开，只把话说清楚——不能给一个
        点下去什么都没发生的开关，更不能给一条死链。
        """
        numbers = byte.get("tableRefs") or []
        if not numbers or self.tables is None:
            return ""
        blocks = []
        for number in numbers:
            entry = self.tables.entry(number)
            copy = self.copy.with_values(number=number)
            label = bilingual(*copy.pair("byte.table_ref"))
            if entry is None:
                blocks.append(
                    '<p class="table-pending">%s</p>' % (label,)
                )
                continue
            status = table_status(entry)
            if status == "pending":
                blocks.append(self.pending_html(entry, label, copy))
                continue
            document = self.tables.document(
                number, self.tables.inline_prefix(number, self.block)
            )
            blocks.append(
                '<details class="table-inline" data-table-number="%s">'
                '<summary>%s</summary>%s</details>'
                % (
                    html.escape(number, quote=True),
                    label,
                    table_html(document),
                )
            )
        return '<section class="byte-tables"><h2>%s</h2>%s</section>' % (
            bilingual(*self.copy.pair("byte.tables")),
            "".join(blocks),
        )

    def pending_html(self, entry, label, copy):
        """未收录的表：一段说明 + 那句原因，读者不用去别处找。"""
        reason = entry.get("pendingReason") or {}
        return (
            '<div class="table-pending">%s<p class="table-pending-hint">%s</p>'
            '<p class="table-pending-reason">%s</p></div>'
            % (
                label,
                bilingual(*copy.pair("tables.pending_hint")),
                bilingual(*byte_pair(reason)) if reason else "",
            )
        )

    # ---- 整页 -----------------------------------------------------------

    def render_byte(self, template, address):
        byte = self.entry_of(address)
        offset = address - byte["address"]
        copy = self.byte_copy(byte, address)
        zh, en = copy.pair("byte.title")
        title_zh, title_en = plain(zh), plain(en)
        return render(
            copy.expand(template),
            dict(
                self.values,
                title_zh=title_zh,
                title_en=title_en,
                address=address,
                address_hex=hex_address(address),
                length=byte.get("length", 1),
                section=self.section_html(address),
                field=self.field_html(byte),
                offset=self.offset_html(byte, offset),
                encoding=self.encoding_html(byte, address),
                reserved=self.reserved_html(byte),
                bits=self.bits_html(byte),
                checksum=self.checksum_html(byte, address),
                tables=self.tables_html(byte),
            ),
        )

    def render_index(self, template, tables_for_revision):
        title_zh, title_en = self.titles(self.copy, "index.title")
        figure = self.figure_html()
        return render(
            self.copy.expand(template),
            dict(
                self.values,
                title_zh=title_zh,
                title_en=title_en,
                rows=self.rows(),
                # 图 4-1 归 A2h：两个块共用同一份索引模板，A2h 传折叠块、
                # A0h 传空串，空值时模板里什么都不留（#29）。
                figure=figure,
                figure_link_script=self.figure_link_script_html(figure),
                tables_link=self.tables_link(),
                search_index=search_index_script(
                    search_index_of(
                        self.document,
                        tables_for_revision,
                        self.spec,
                        self.revision,
                        self.block,
                        self.search_aliases,
                    )
                ),
                search_placeholder_zh=plain(self.copy.pair("search.placeholder")[0]),
                search_placeholder_en=plain(self.copy.pair("search.placeholder")[1]),
                search_label="%s / %s"
                % (
                    plain(self.copy.pair("search.results_label")[1]),
                    plain(self.copy.pair("search.results_label")[0]),
                ),
            ),
        )

    def figure_html(self):
        """图 4-1 只归 A2h：A0h 索引页既没有图也没有折叠块（#29）。

        哪块带图只在 FIGURE_BLOCK 一处声明，不在方法里比较块标识。
        """
        if self.block != FIGURE_BLOCK:
            return ""
        return render_figure_fold(self.copy)

    def tables_link(self):
        if not self.registry:
            return ""
        return '<a href="../tables.html">%s</a>' % (
            bilingual(*self.copy.pair("nav.tables")),
        )

    def rows(self):
        """索引表按条目列：多字节字段给地址范围、只链到首地址。"""
        rows = []
        for byte in sorted(self.document["bytes"], key=lambda item: item["address"]):
            length = byte.get("length", 1)
            start = byte["address"]
            span = (
                hex_address(start)
                if length == 1
                else "%s-%s" % (hex_address(start), hex_address(start + length - 1))
            )
            name = bilingual(*byte_pair(byte["name"]))
            description = bilingual(*byte_pair(byte["description"]))
            if byte.get("reserved"):
                rows.append(
                    '<tr class="reserved"><td>%s</td><td>%s</td><td>%s</td></tr>'
                    % (span, name, description)
                )
            else:
                rows.append(
                    '<tr class="collected"><td>%s</td><td>%s%s%s</td><td>%s</td></tr>'
                    % (
                        span,
                        '<a href="%d.html">%s</a>' % (start, name),
                        self.offsets_html(byte),
                        self.figure_link_html(byte),
                        description,
                    )
                )
        return "\n      ".join(rows)

    def figure_link_script_html(self, figure):
        """展开折叠块的脚本只在有折叠块的页面加载：与图同生同灭，不在别的页空转。"""
        if not figure:
            return ""
        return '<script src="%s" defer></script>' % (self.values["figure_link_href"],)

    def figure_link_html(self, byte):
        """索引表里的「见图 4-1」：只在带图的那块、且只在页选择字节那一行出现（#30）。

        链接落在名称格而不是说明格：说明格在窄屏会被整列藏掉（#12），
        名称格始终可见。锚点指向折叠块本身，收起时也能定位到开关上。
        """
        if self.block != FIGURE_BLOCK or byte.get("address") != PAGE_SELECT_ADDRESS:
            return ""
        return ' <a class="figure-link" href="#%s">%s</a>' % (
            FIGURE_FOLD_ID,
            bilingual(*self.copy.pair("a2.figure.link")),
        )

    def offsets_html(self, byte):
        """多字节字段里的每个地址也要能从索引直达，否则「按地址打开」只剩首地址。

        链接放在字段名之后的同一格里，用全角中点分隔，扫读时仍是一行一个字段。
        """
        length = byte.get("length", 1)
        if length == 1:
            return ""
        start = byte["address"]
        # 链接之间必须留断点：16 个地址首尾相接会变成一个约 1000px 的不可断长词，
        # 把「名称」列的 min-content 撑破容器（#12）。空格比任何换行策略都可靠——
        # 它同时提供了断点与折叠后的间隙，不依赖 CJK 行内断行规则。
        links = " ".join(
            '<a href="%d.html">%s</a>' % (address, hex_address(address))
            for address in range(start + 1, start + length)
        )
        return ' <span class="offsets">%s</span>' % (links,)


def copy_with(values):
    """占位符取值：模板缺哪个键就在构建期失败，不留空位。"""
    return dict(values)


def _value_text(value, meaning, lang):
    """取值行的可搜文本：取值本身加上它指认的东西（如 01h GBIC）。"""
    parts = [value[lang]]
    if meaning is not None and meaning.get(lang):
        parts.append(meaning[lang])
    return " ".join(parts)


def _is_value_table(table):
    """只有「第一列是取值列」的表才产取值记录。

    表不是都长一个样：字节/比特/说明结构的表（如 8-1）第一列是字节
    地址，把它的行塞进取值索引只会产出「60 7」这类无意义条目。判据
    用列头：第一列表头（中或英）点明取值（取值 / value）才算取值表。
    """
    columns = table.get("columns") or []
    if not columns:
        return False
    first = columns[0]
    return "取值" in (first.get("zh") or "") or "value" in (
        (first.get("en") or "").lower()
    )


def search_index_of(
    document, tables_for_revision, spec=None, revision=None, block=None, aliases=None
):
    """一个寄存器块的扁平搜索索引：一个可搜对象一条记录。

    三类可搜对象都指向同一个落点——该字段的页面（多字节字段用首地址页）：
    - 字段本身：地址 + 中英名（保留区不进索引：没有可指认的内容）；
    - 位：位的中英名（搜索也能命中单个位）；
    - 取值：字段引用的表里的格值（中英各一格，值形如 01h/GBIC）。

    键序固定（a/h/t/z/e），排序按地址、位号降序（与位表渲染同序）、
    表号：同一输入两次构建产物逐字节一致。
    """
    entries = []
    if aliases is None:
        aliases = load_search_aliases(DEFAULT_SITE)
    alias_key = "%s@%s/%s" % (spec, revision, block)
    aliases_by_address = {}
    field_addresses = {
        byte["address"] for byte in document["bytes"] if not byte.get("reserved")
    }
    for item in aliases:
        target = item["target"]
        if target["scope"] == alias_key and target["address"] in field_addresses:
            aliases_by_address.setdefault(target["address"], []).append(item["alias"])
    for byte in sorted(document["bytes"], key=lambda item: item["address"]):
        if byte.get("reserved"):
            continue
        start = byte["address"]
        length = byte.get("length", 1)
        address = (
            hex_address(start)
            if length == 1
            else "%s-%s" % (hex_address(start), hex_address(start + length - 1))
        )
        href = "%d.html" % (start,)
        name = byte["name"]
        field_entry = {
                "a": address,
                "h": href,
                "t": "field",
                "z": name["zh"],
                "e": name["en"],
            }
        field_aliases = aliases_by_address.get(start, [])
        if field_aliases:
            field_entry["q"] = field_aliases
        entries.append(field_entry)
        for bit in sorted(byte.get("bits") or [], key=lambda item: -item["bit"]):
            if bit.get("reserved"):
                continue
            entries.append(
                {
                    "a": "%s b%d" % (hex_address(start), bit["bit"]),
                    "h": href,
                    "t": "bit",
                    "z": bit["name"]["zh"],
                    "e": bit["name"]["en"],
                }
            )
        for number in byte.get("tableRefs") or []:
            table = tables_for_revision.get(number)
            if not table or not _is_value_table(table):
                continue
            for section in table.get("sections", []):
                for row in section.get("rows", []):
                    cells = row.get("cells", [])
                    if not cells:
                        continue
                    # 一行一条取值记录：第一列是取值（与真实表文件的列序一致），
                    # 第二列是这个取值指认的东西（GBIC 之类）。两者拼成一条可搜文本——
                    # 读者搜 01h 或 GBIC 都指向同一字段页；再多列的正文不进索引，
                    # 不滑向全文检索。
                    value = cells[0]
                    meaning = cells[1] if len(cells) > 1 else None
                    entries.append(
                        {
                            "a": address,
                            "h": href,
                            "t": "value",
                            "z": _value_text(value, meaning, "zh"),
                            "e": _value_text(value, meaning, "en"),
                        }
                    )
    return entries


def load_search_aliases(site_dir):
    """读取双语搜索别名，并拒绝把同一别名分配给多个字段。"""
    path = Path(site_dir) / "search-aliases.json"
    if not path.exists():
        return []
    try:
        aliases = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        fail("搜索别名文件无效：%s" % (error,))
    if not isinstance(aliases, list):
        fail("搜索别名文件必须是数组")
    owners = {}
    for item in aliases:
        if not isinstance(item, dict) or set(item) != {"target", "alias"}:
            fail("每条搜索别名必须只含 target 与 alias")
        target, alias = item["target"], item["alias"]
        if (
            not isinstance(target, dict)
            or set(target) != {"scope", "address"}
            or not isinstance(target["scope"], str)
            or not isinstance(target["address"], int)
            or isinstance(target["address"], bool)
        ):
            fail("搜索别名 target 必须含 scope 与整数 address")
        if (
            not isinstance(alias, dict)
            or set(alias) != {"zh", "en"}
            or not all(isinstance(alias[lang], str) and alias[lang].strip() for lang in LANGS)
        ):
            fail("搜索别名必须是非空 zh/en 双语对象")
        owner = (target["scope"], target["address"])
        # The frontend searches zh and en aliases together, regardless of UI
        # language, so a spelling must not identify different fields across them.
        for lang in LANGS:
            key = alias[lang].strip().casefold()
            if key in owners and owners[key] != owner:
                fail("搜索别名 %r 指向多个字段" % (alias[lang],))
            owners[key] = owner
    return aliases


def search_index_script(entries):
    r"""把索引内嵌进页面：application/json 的 script，随页面一起下发。

    script 内容不走 HTML 转义（转义会破坏 JSON.parse），只防「</script>
    提前收尾」：把 </ 写成 <\/，JSON 语法允许，parse 后原样还原。
    """
    payload = json.dumps(entries, ensure_ascii=False, separators=(",", ":"))
    return '<script id="search-index" type="application/json">%s</script>' % (
        payload.replace("</", "<\\/"),
    )


# 一张表的状态是三种不同的事实，不能折算成一个数：generated 的内容由寄存器
# 数据渲染，collected 已收录成表文件，pending 尚未收录。摘要分别陈述，
# 数字与行的 class 都从同一个 status 派生，三项之和恒等于总数。
#
# 状态 -> 状态列的文案键。这里是代码侧唯一一份状态清单：计数、校验、行的
# class 都从它派生；再加一种状态要改它和 schema，别处不必知道有哪些状态。
STATUS_COPY = {
    "generated": "tables.status.generated",
    "collected": "tables.status.collected",
    # 「待补」是站点通用标签（索引页的未收录字段也用它），不是表页专属词。
    "pending": "index.pending",
}
TABLE_STATUSES = tuple(STATUS_COPY)


def table_status(table):
    """读一张表的状态：未知值在构建期失败，不给「静默当成别的状态」留后路。

    摘要数字、行的 class、状态列都从这里取，三处不可能是三个说法。
    """
    status = table.get("status")
    if status not in STATUS_COPY:
        fail(
            "表 %r 的状态 %r 不在 %s 之内"
            % (table.get("number"), status, TABLE_STATUSES)
        )
    return status


def table_counts(tables):
    """按状态计数：三项之和恒等于表数，不会漏掉哪一类。"""
    counts = dict.fromkeys(TABLE_STATUSES, 0)
    for table in tables:
        counts[table_status(table)] += 1
    return counts


class TablesPage(SitePage):
    """一个修订版的表格清单页：每张表一行，未收录的标「待补」且不给链接。"""

    def __init__(self, entries, spec, revision, registry, depth):
        super().__init__(entries, spec, revision, depth)
        self.registry = registry
        tables = registry.get("tables", [])
        counts = table_counts(tables)
        self.values.update(
            {
                "block": "",
                "size": 0,
                "total": len(tables),
                "generated": counts["generated"],
                "collected": counts["collected"],
                "pending": counts["pending"],
            }
        )
        self.copy = Copy(entries, self.values)

    def rows(self):
        """一行一张表：行的 class 就是它的状态，和摘要数字同出一源。

        行 class 与状态列都从 status 派生，读者看到的、样式认得的、
        摘要数出来的，三者不会是三个说法。
        """
        rows = []
        for table in self.registry.get("tables", []):
            status = table_status(table)
            number = table["number"]
            label = bilingual(
                *self.copy.with_values(number=number).pair("byte.table_ref")
            )
            # 待补的表不给链接：表页根本不会生成，链接就是死链。
            if status != "pending":
                label = '<a href="table/%s.html">%s</a>' % (
                    html.escape(number, quote=True),
                    label,
                )
            rows.append(
                '<tr class="%s"><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>'
                % (
                    status,
                    label,
                    escape_data(table["section"]),
                    bilingual(*byte_pair(table["title"])),
                    bilingual(*self.copy.pair(STATUS_COPY[status])),
                )
            )
        return "\n      ".join(rows)

    def reasons(self):
        """未收录原因：单独一张表，按表号一行一句。

        不塞进索引表的某一列——原因是整句，塞进去会把索引表撑成
        「一行 193px」那样（#12）。分开列，读者要查原因时再看。
        """
        pending = [
            table
            for table in self.registry.get("tables", [])
            if table_status(table) == "pending"
        ]
        if not pending:
            return ""
        rows = []
        for table in pending:
            reason = table.get("pendingReason") or {}
            rows.append(
                '<tr class="pending-reason"><td>%s</td><td>%s</td></tr>'
                % (
                    bilingual(
                        *self.copy.with_values(number=table["number"]).pair("byte.table_ref")
                    ),
                    bilingual(*byte_pair(reason)) if reason else "",
                )
            )
        return (
            '<section class="table-reasons"><h2>%s</h2>'
            "<p>%s</p>"
            '<table class="byte-table table-reasons-table"><thead><tr>'
            "<th>%s</th><th>%s</th></tr></thead><tbody>\n      %s\n      </tbody></table></section>"
            % (
                bilingual(*self.copy.pair("tables.reasons")),
                bilingual(*self.copy.pair("tables.pending_reason")),
                bilingual(*self.copy.pair("tables.col.number")),
                bilingual(*self.copy.pair("tables.col.reason")),
                "\n      ".join(rows),
            )
        )

    def render(self, template, switch_templates):
        title_zh, title_en = self.titles(self.copy, "tables.title")
        return self.finish(
            template,
            switch_templates,
            {
                "title_zh": title_zh,
                "title_en": title_en,
                "rows": self.rows(),
                "reasons": self.reasons(),
            },
        )


class TablePage(SitePage):
    """一张表的独立页面：/sff-8472/12.4/table/5-1.html。

    表页与字段页的就地展开调用同一个 table_html()，两处不可能长成两样；
    表页多的只是外壳（出处、表说明、表注）。
    """

    def __init__(self, entries, spec, revision, registry_entry, document, depth):
        super().__init__(entries, spec, revision, depth)
        self.registry_entry = registry_entry
        self.document = document
        self.copy = Copy(entries, self.values)

    def render(self, template, switch_templates):
        number = self.registry_entry["number"]
        title = self.registry_entry["title"]
        # 页面标题用表自己的标题（双语节点），<title> 用「表号 + 纯标题」。
        heading = "%s %s" % (
            bilingual(
                *self.copy.with_values(number=number).pair("byte.table_ref")
            ),
            bilingual(*byte_pair(title)),
        )
        title_zh = "%s %s" % (plain_copy(self.copy, number, "zh"), title["zh"])
        title_en = "%s %s" % (plain_copy(self.copy, number, "en"), title["en"])
        origin = ""
        where = self.document.get("where")
        if where:
            # 只用行内元素：这段会被放进 <p class="table-origin">。
            origin = "<strong>%s</strong> · %s" % (
                bilingual(*self.copy.pair("tables.where")),
                bilingual(*byte_pair(where)),
            )
        # 由寄存器数据生成的表要说明来历，否则读者会以为它也是正文搬运来的。
        # 「不单独维护」正是这类表存在的理由，说清楚比让人猜好。
        source = self.registry_entry.get("generatedFrom")
        generated = ""
        if source:
            generated = '<p class="table-generated">%s</p>' % (
                bilingual(*self.copy.pair("tables.generated_from")),
            )
        return self.finish(
            template,
            switch_templates,
            {
                "number": number,
                "generated": generated,
                "title_zh": title_zh,
                "title_en": title_en,
                "heading": heading,
                "origin": origin,
                "tables_href": "../tables.html",
                "note": table_note_html(self.document.get("note"), self.copy),
                "table": table_html(self.document),
                "footnotes": table_footnotes_html(self.document, self.copy),
            },
        )


def plain_copy(copy, number, lang):
    """表页 <title> 里的「表 X-Y」：纯文本，不带双语标记。

    两种语言必须各取各的：「表 5-1」出现在英文 data-title-en 里，
    浏览器标签页和分享卡片都会把它当成英文标题。
    """
    zh, en = copy.with_values(number=number).pair("byte.table_ref")
    return plain(zh if lang == "zh" else en)


def titles(copy, key):
    """<title> 与 data-title-*：纯文本，不带标签。"""
    zh, en = copy.pair(key)
    return plain(zh), plain(en)


# 图 4-1：双线地址与页选择。分区边界取自表 4-1（A0h）、表 4-2（A2h）与表 4-3 / §10.3（页），
# 只在这里声明一次：框的位置、高度、字节数、区间文字都由它推出来，模板里不写任何一个数字。
# 等 A0h 与 A2h 的寄存器数据收齐（#3、#5），这张分区表可以改成从 data/ 生成，图的形状不变。
FIGURE_BLOCK = "a2"     # 图 4-1 归 A2h 索引页（#29）：A0h 不出图，也不出折叠块
FIGURE_FOLD_ID = "bus-map-fold"   # 折叠块的页内锚点：索引表的「见图 4-1」链到这里（#30）
PAGE_SELECT_ADDRESS = 127      # 页选择字节地址：索引表里只有这一行带「见图 4-1」
FIGURE_MARGIN = 10
FIGURE_SCALE = 1.9       # 每字节多少像素：地址列共用一把尺子，框高才能跨列比较
FIGURE_MIN_BAND = 24     # 窄到放不下一行字的分区抬到一行高（0.7rem 单行约 21）；图注写明了这条规则
FIGURE_COMPACT = 34      # 低于这个高度改用紧凑单行，免得两行字被框裁掉
FIGURE_TOP = 40
FIGURE_HEAD = 28
FIGURE_HEIGHT = 700
FIGURE_A0 = (
    ("a2.figure.a0.id", 0, 95, ""),
    ("a2.figure.a0.vendor", 96, 127, ""),
    ("a2.figure.a0.reserved", 128, 255, "is-reserved"),
)
FIGURE_A2 = (
    ("a2.figure.a2.threshold", 0, 55, ""),
    ("a2.figure.a2.cal", 56, 91, ""),
    ("a2.figure.a2.reserved", 92, 95, "is-reserved"),
    ("a2.figure.a2.diag", 96, 119, ""),
    ("a2.figure.a2.vendor", 120, 126, ""),
    ("a2.figure.a2.select", 127, 127, "is-select"),
)
FIGURE_COLUMNS = (
    ("a2.figure.a0", 10, 300, FIGURE_A0),
    ("a2.figure.a2", 340, 330, FIGURE_A2),
)
FIGURE_PAGES = (
    ("a2.figure.page.00", 10, 210, ""),
    ("a2.figure.page.02", 230, 130, ""),
    ("a2.figure.page.reserved", 370, 130, "is-reserved"),
    ("a2.figure.page.vendor", 510, 160, ""),
)
FIGURE_PAGE_HEAD_Y = 566
FIGURE_PAGE_TOP = 598
FIGURE_PAGE_HEIGHT = 96
# 页 00h 的 128-255 里，前半用户可写、后半厂商控制。厂商控制再窄也要留得下一行字，
# 所以它的高度取「按字节算」与下限的较大者，剩下的全给用户区。
FIGURE_PAGE00 = ("a2.figure.page.00.user", "a2.figure.page.00.vendor", 128, 255, 248)
# 页的字节范围与切分点只写在 FIGURE_PAGE00 里，跨度算出来，不另抄一份。
FIGURE_PAGE_BYTES = FIGURE_PAGE00[3] - FIGURE_PAGE00[2] + 1
# 画布右缘由内容推出来：谁最靠右谁说了算，不手填一个和内容无关的宽度。
FIGURE_WIDTH = max(
    [x + width for _key, x, width, _bands in FIGURE_COLUMNS]
    + [x + width for _key, x, width, _extra in FIGURE_PAGES]
) + FIGURE_MARGIN


def figure_class(*names):
    """把基础类名与修饰类名拼成一个 class 属性：空格由这里管，表里只写类名。"""
    return " ".join(name for name in names if name)


def figure_range(begin, end):
    """一字节的分区写成 "127"，不要写成 "127-127"。"""
    return "%d" % (begin,) if begin == end else "%d-%d" % (begin, end)


def figure_bands(bands):
    """把分区表排成一列：高度按字节数算，窄到放不下一行字的才抬到下限。"""
    laid, top = [], FIGURE_TOP
    for key, begin, end, extra in bands:
        size = end - begin + 1
        height = max(FIGURE_MIN_BAND, int(round(size * FIGURE_SCALE)))
        laid.append(
            {
                "key": key,
                "begin": begin,
                "end": end,
                "extra": extra,
                "size": size,
                "top": top,
                "height": height,
            }
        )
        top += height
    return laid


def figure_text(x, y, width, height, lines):
    """SVG 里的文字走 HTML：双语节点、换行、字号都由浏览器处理，缩放时跟着一起放大。"""
    out = [
        '      <foreignObject x="%d" y="%d" width="%d" height="%d">'
        % (x, y, width, height)
    ]
    out.extend("        " + line for line in lines)
    out.append("      </foreignObject>")
    return out


def figure_name(copy, key, size=None):
    """分区名从文案表取；字节数由区间算出来再填进占位符，不写进文案。"""
    values = dict(copy.values)
    if size is not None:
        values["size"] = size
    return bilingual(*Copy(copy.entries, values).pair(key))


def figure_label(copy, x, y, width, key):
    return figure_text(
        x,
        y,
        width,
        FIGURE_HEAD,
        ['<div class="band-head">', "  <p>%s</p>" % (figure_name(copy, key),), "</div>"],
    )


def figure_body(copy, name_key, begin, end, height):
    """框里的字：够高就名字在上、区间在下，矮就并成一行，区间在前更好认。

    begin 为 None 表示这个框不是字节区间（比如一整页）：只写名字，不编一个区间出来。
    """
    compact = height < FIGURE_COMPACT
    span = None if begin is None else figure_range(begin, end)
    size = None if begin is None else end - begin + 1
    lines = ['<div class="band-body%s">' % (" is-compact" if compact else "")]
    if compact and span is not None:
        lines.append('  <p class="band-range">%s</p>' % (span,))
        lines.append('  <p class="band-name">%s</p>' % (figure_name(copy, name_key),))
    else:
        lines.append('  <p class="band-name">%s</p>' % (figure_name(copy, name_key, size),))
        if span is not None:
            lines.append('  <p class="band-range">%s</p>' % (span,))
    lines.append("</div>")
    return lines


def figure_band(copy, x, width, band):
    """一个分区：一个框 + 里面的名字与区间。"""
    out = [
        '      <rect class="%s" x="%d" y="%d" width="%d" height="%d"'
        ' data-bytes="%d"></rect>'
        % (
            figure_class("band-box", band["extra"]),
            x,
            band["top"],
            width,
            band["height"],
            band["size"],
        )
    ]
    out.extend(
        figure_text(
            x,
            band["top"],
            width,
            band["height"],
            figure_body(copy, band["key"], band["begin"], band["end"], band["height"]),
        )
    )
    return out


def render_figure_page00(copy, x, width):
    """页 00h：一个页框，按字节切成用户区与厂商控制两块，切分位置算出来。"""
    user_key, vendor_key, begin, end, cut = FIGURE_PAGE00
    total = end - begin + 1
    vendor_bytes = end - cut + 1
    user_bytes = cut - begin
    # 厂商控制太窄也要留得下一行字，抬起来的高度从用户区里让出来。
    vendor = min(
        FIGURE_PAGE_HEIGHT - FIGURE_COMPACT,
        max(FIGURE_MIN_BAND, int(round(vendor_bytes * FIGURE_SCALE))),
    )
    user = FIGURE_PAGE_HEIGHT - vendor
    out = [
        '      <rect class="figure-group" x="%d" y="%d" width="%d" height="%d"'
        ' data-bytes="%d"></rect>' % (x, FIGURE_PAGE_TOP, width, FIGURE_PAGE_HEIGHT, total),
        '      <rect class="band-box" x="%d" y="%d" width="%d" height="%d"'
        ' data-bytes="%d"></rect>' % (x, FIGURE_PAGE_TOP, width, user, user_bytes),
        '      <line class="band-rule" x1="%d" y1="%d" x2="%d" y2="%d"></line>'
        % (x, FIGURE_PAGE_TOP + user, x + width, FIGURE_PAGE_TOP + user),
        '      <rect class="band-box" x="%d" y="%d" width="%d" height="%d"'
        ' data-bytes="%d"></rect>'
        % (x, FIGURE_PAGE_TOP + user, width, vendor, vendor_bytes),
    ]
    out.extend(
        figure_text(
            x,
            FIGURE_PAGE_TOP,
            width,
            user,
            figure_body(copy, user_key, begin, cut - 1, user),
        )
    )
    out.extend(
        figure_text(
            x,
            FIGURE_PAGE_TOP + user,
            width,
            vendor,
            figure_body(copy, vendor_key, cut, end, vendor),
        )
    )
    return out


def render_figure(copy):
    """图 4-1：两个地址块的分区，以及页选择字节扇出的四类页。

    几何由上面的分区表推出来，文字全部来自文案表，不引用任何位图，
    所以放大到任意比例都不会糊。两个地址列包在 <g class="bus-column"> 里，
    页行包在 <g class="bus-pages"> 里：哪块是哪块由标记说清楚，不靠坐标猜。
    """
    out = [
        '<figure class="bus-map">',
        '  <svg class="bus-map-svg" viewBox="0 0 %d %d" role="img"'
        ' aria-labelledby="bus-map-title">' % (FIGURE_WIDTH, FIGURE_HEIGHT),
        "    <defs>",
        '      <marker id="bus-map-arrow" viewBox="0 0 10 10" refX="9" refY="5"'
        ' markerWidth="6" markerHeight="6" orient="auto">',
        '        <path class="flow-arrow" d="M0 0 L10 5 L0 10 Z"></path>',
        "      </marker>",
        "    </defs>",
    ]
    select_bottom = FIGURE_TOP
    for key, x, width, bands in FIGURE_COLUMNS:
        out.append("    <g class=\"bus-column\">")
        out.extend(figure_label(copy, x, 6, width, key))
        laid = figure_bands(bands)
        for band in laid:
            out.extend(figure_band(copy, x, width, band))
        out.append("    </g>")
        select_bottom = laid[-1]["top"] + laid[-1]["height"]
        select_x = x + width // 2

    out.append("    <g class=\"bus-pages\">")
    for key, x, width, _extra in FIGURE_PAGES:
        out.extend(figure_label(copy, x, FIGURE_PAGE_HEAD_Y, width, key))
    out.extend(render_figure_page00(copy, FIGURE_PAGES[0][1], FIGURE_PAGES[0][2]))
    for key, x, width, extra in FIGURE_PAGES[1:]:
        out.append(
            '      <rect class="%s" x="%d" y="%d" width="%d"'
            ' height="%d" data-bytes="%d"></rect>'
            % (
                figure_class("band-box", extra),
                x,
                FIGURE_PAGE_TOP,
                width,
                FIGURE_PAGE_HEIGHT,
                FIGURE_PAGE_BYTES,
            )
        )
        out.extend(
            figure_text(
                x,
                FIGURE_PAGE_TOP,
                width,
                FIGURE_PAGE_HEIGHT,
                figure_body(copy, key + ".body", None, None, FIGURE_PAGE_HEIGHT),
            )
        )
    out.append("    </g>")

    # 页选择在 A2h 的末尾：它往下一扇出，128-255 才落到具体的页里。
    for _key, x, width, _extra in FIGURE_PAGES:
        target = x + width // 2
        out.append(
            '      <path class="flow" d="M%d %d V500 C%d 542, %d 528, %d 558"'
            ' marker-end="url(#bus-map-arrow)"></path>'
            % (select_x, select_bottom, select_x, target, target)
        )

    out.append("  </svg>")
    out.append(
        '  <figcaption class="figure-caption" id="bus-map-title">%s</figcaption>'
        % (bilingual(*copy.pair("a2.figure.caption")),)
    )
    out.append("</figure>")
    return "\n".join(out)


def render_figure_fold(copy):
    """图 4-1 的折叠块：默认收起，展开才看图。

    收起的开关是原生 <details>，不依赖脚本；摘要条交代页选择要点，
    读者不展开也知道这一节讲什么。图本体与图注仍由 render_figure 给出。
    """
    return "\n".join(
        [
            '<details class="bus-map-fold" id="%s">' % FIGURE_FOLD_ID,
            "  <summary>%s</summary>" % (bilingual(*copy.pair("a2.figure.fold.summary")),),
            render_figure(copy),
            "</details>",
        ]
    )


# 首页托盘：一格一字节的可视图。
#
# 图 4-1 讲地址与页选择，托盘把两块的全部字节按 16 列排开：行是地址高位、
# 列是低位，格面就是两位十六进制地址。点一格在盘下展开这一字节的名称、
# 说明、表号与位定义；悬停给一份同样的摘要。键盘、触屏与深链都要能用，
# 所以格的选中态只由 data-selected 表达，脚本不重建任何标记。
#
# 数据只来一份。字段说明在 A0h / A2h 里分别有 5.6 KB 与 39 KB，逐格写进
# 标记会重复二十遍（首页多出约 74 KB）；因此去重后的字段表随页面下发一次
# （script#tray-fields），格上只留指向它的序号，浮层与详情条在运行期拼。
TRAY_COLUMNS = 16
TRAY_ROWS = 8
# 分区底色只靠 --mix 深浅区分：皮肤 token 不新增（#20 的约定）。
TRAY_ZONE_MIX = (14, 24, 34, 44)


def tray_cells(document):
    """地址 -> 字节条目；多字节字段覆盖的每个地址都指回同一条。"""
    cells = [None] * document["size"]
    for byte in document["bytes"]:
        for offset in range(byte.get("length", 1)):
            index = byte["address"] + offset
            if 0 <= index < len(cells):
                cells[index] = byte
    return cells


def tray_zone(sections, address):
    """地址落在第几个分区；一个分区都没有时归 0，不编一个假分区出来。"""
    for index, section in enumerate(sections):
        if section["start"] <= address <= section["end"]:
            return index
    return 0


def tray_mix(zone):
    return TRAY_ZONE_MIX[zone % len(TRAY_ZONE_MIX)]


def tray_refs(byte, table_set):
    """表号带上「打不打得开」：待补的表没有页面，链过去就是死链。

    待补的表号照样要出现——读者在别处看到「见表 9-5」会回来找，盘里若
    悄悄吞掉它，就成了一份看起来完整、实际缺料的索引。
    """
    refs = []
    for number in byte.get("tableRefs") or []:
        entry = None if table_set is None else table_set.entry(number)
        opened = entry is not None and table_status(entry) != "pending"
        refs.append([number, 1 if opened else 0])
    return refs


def tray_field(byte, table_set):
    """下发一条字段记录：脚本按格上的序号取它，拼浮层与详情条。"""
    record = {
        # a 是条目起点、l 是字节数：脚本据此说清「这是 0x28-0x37 的第 3 字节」。
        "a": byte["address"],
        "l": byte.get("length", 1),
        "n": [byte["name"]["zh"], byte["name"]["en"]],
        "d": [byte["description"]["zh"], byte["description"]["en"]],
        "t": tray_refs(byte, table_set),
    }
    bits = byte.get("bits")
    if bits:
        record["b"] = [
            [
                bit["bit"],
                bit["name"]["zh"],
                bit["name"]["en"],
                bit["description"]["zh"],
                bit["description"]["en"],
                1 if bit.get("reserved") else 0,
            ]
            for bit in sorted(bits, key=lambda item: -item["bit"])
        ]
    return record


def tray_note(copy, key, **values):
    """一条降级文案：占位符留到运行期再填，所以这里先填回占位符本身。"""
    zh, en = copy.with_values(**values).pair(key)
    return plain(zh), plain(en)


def tray_table(copy, spec, revision, block, document, field_index):
    """一块的整盘：8 行 × 16 格，行带写分区名，格面是两位十六进制地址。"""
    cells = tray_cells(document)
    sections = document.get("sections") or []
    span = len(TRAY_ZONE_MIX)
    # 行的数量跟着数据走：整盘固定 8 行只对 128 字节的块成立，
    # 测试用的极小数据集若照 8 行铺，就会数到根本不存在的地址上。
    rows = max(1, (len(cells) + TRAY_COLUMNS - 1) // TRAY_COLUMNS)

    def cell_html(address):
        byte = cells[address] if address < len(cells) else None
        if byte is None:
            # 数据有缺口时也留一个格：地址连续，读者才不会以为少了半行。
            return '<td class="tray-cell is-empty" id="cell-%s-%d"></td>' % (
                html.escape(block),
                address,
            )
        zone = tray_zone(sections, address)
        length = byte.get("length", 1)
        bits = sorted((bit["bit"] for bit in byte.get("bits") or []), reverse=True)
        classes = ["tray-cell", "z%d" % (zone % span)]
        if byte.get("reserved"):
            classes.append("is-reserved")
        if length > 1:
            classes.append("is-multi" if address == byte["address"] else "is-cont")
            # 字段的最后一格单独标出来：跨字节字段要读成一整块，两端得封口。
            if address == byte["address"] + length - 1:
                classes.append("is-end")
        if bits:
            classes.append("has-bits")
        href = "%s/%s/%s/%d.html#byte-%d" % (spec, revision, block, address, address)
        return (
            '<td class="%s" id="cell-%s-%d" tabindex="-1" data-a="%d" data-f="%d"'
            ' data-len="%d" data-bits="%s" data-href="%s">%02X</td>'
            % (
                " ".join(classes),
                html.escape(block),
                address,
                address,
                field_index[id(byte)],
                length,
                ",".join(str(bit) for bit in bits),
                html.escape(href, quote=True),
                address,
            )
        )

    # 分区名只写在整个盘子的第一行（分区首次出现处），往下都是同色条：
    # 每行都重写一遍「基本 ID 字段」，读者会以为换区了。
    named = set()

    def band_html(row):
        """行带：只在分区首次出现的那一行写字，同一行内换区补一道色条。"""
        zones = []
        for column in range(TRAY_COLUMNS):
            address = row * TRAY_COLUMNS + column
            if address >= len(cells) or cells[address] is None:
                continue
            zone = tray_zone(sections, address)
            if zone not in zones:
                zones.append(zone)
        if not zones:
            return '<th scope="row" class="tray-band"><span class="tray-row">%02Xh</span></th>' % (
                row * TRAY_COLUMNS,
            )
        # 左沿一条竖轨，颜色跟着这一行的分区走：连成一条就是逐行的分区边界。
        rails = "".join(
            '<span class="tray-rail z%d" aria-hidden="true"></span>' % (zone % span,)
            for zone in zones
        )
        # 名字只写一次（分区首次出现的那一行），往下靠轨道颜色接着说。
        labels = []
        for zone in zones:
            if zone in named:
                continue
            named.add(zone)
            if zone < len(sections):
                labels.append(
                    '<span class="tray-zone z%d">%s</span>'
                    % (zone % span, bilingual(*byte_pair(sections[zone]["name"])))
                )
        return (
            '<th scope="row" class="tray-band"><span class="tray-band-inner">%s'
            '<span class="tray-marks"><span class="tray-row">%02Xh</span>'
            '<span class="tray-labels">%s</span></span></span></th>'
            % (rails, row * TRAY_COLUMNS, "".join(labels))
        )

    head = "".join(
        '<th scope="col" class="tray-col">%X</th>' % (column,)
        for column in range(TRAY_COLUMNS)
    )
    body = []
    for row in range(rows):
        cells_html = "".join(
            cell_html(row * TRAY_COLUMNS + column) for column in range(TRAY_COLUMNS)
        )
        body.append("      <tr>%s%s</tr>" % (band_html(row), cells_html))
    return "\n".join(
        [
            '<table class="tray-table">',
            '  <caption class="sr">%s</caption>'
            % bilingual(
                *copy.with_values(block=block_label(block)).pair("home.tray.table")
            ),
            "  <thead>",
            '    <tr><th class="tray-band"></th>%s</tr>' % (head,),
            "  </thead>",
            "  <tbody>",
        ]
        + body
        + ["  </tbody>", "</table>"]
    )


def tray_legend(copy, sections):
    """图例：分区色块、保留字节、有位定义的格，三种读者会问的记号。"""
    items = []
    span = len(TRAY_ZONE_MIX)
    for index, section in enumerate(sections):
        items.append(
            '<span class="tray-key"><i class="tray-swatch z%d"></i>%s</span>'
            % (index % span, bilingual(*byte_pair(section["name"])))
        )
    items.append(
        '<span class="tray-key"><i class="tray-swatch is-reserved"></i>%s</span>'
        % (bilingual(*copy.pair("home.tray.reserved")),)
    )
    items.append(
        '<span class="tray-key"><i class="tray-swatch has-bits"></i>%s</span>'
        % (bilingual(*copy.pair("home.tray.bits")),)
    )
    items.append(
        '<span class="tray-key"><i class="tray-swatch is-span"></i>%s</span>'
        % (bilingual(*copy.pair("home.tray.span")),)
    )
    return '<p class="tray-legend">%s</p>' % ("".join(items),)


def render_tray(copy, blocks, table_sets=None):
    """首页托盘：两块各一盘，切页签换来换去，深链落到某一格。

    降级文案（地址越界、位不存在、片段认不出）在这里一次性写进 figure 的
    data-note-*：脚本只管挑语言，不必再认识任何一句中文。
    """
    if not blocks:
        fail("没有任何寄存器映射，托盘无从渲染")
    notes = (
        ("range", "home.tray.note.range", {"label": "{label}", "address": "{address}"}),
        ("bit", "home.tray.note.bit", {"bit": "{bit}"}),
        ("hash", "home.tray.note.hash", {"hash": "{hash}"}),
        (
            "span",
            "home.tray.note.span",
            {"field": "{field}", "offset": "{offset}", "length": "{length}"},
        ),
        ("table", "home.tray.note.table", {"number": "{number}"}),
        ("meta", "home.tray.meta", {"address": "{address}", "length": "{length}"}),
        ("ref", "byte.table_ref", {"number": "{number}"}),
    )
    attributes = []
    for name, key, values in notes:
        zh, en = tray_note(copy, key, **values)
        attributes.append('data-note-%s-zh="%s"' % (name, html.escape(zh, quote=True)))
        attributes.append('data-note-%s-en="%s"' % (name, html.escape(en, quote=True)))

    payload, tabs, panes = {}, [], []
    for index, (spec, revision, block, document) in enumerate(blocks):
        table_set = (table_sets or {}).get((spec, revision))
        fields = [tray_field(byte, table_set) for byte in document["bytes"]]
        field_index = {
            id(byte): position for position, byte in enumerate(document["bytes"])
        }
        payload[block] = {"size": document["size"], "fields": fields}
        label = block_label(block)
        tabs.append(
            '    <button type="button" class="tray-tab" role="tab" id="tray-tab-%s"'
            ' data-tray-tab="%s" aria-selected="%s" aria-controls="tray-pane-%s">%s</button>'
            % (
                html.escape(block),
                html.escape(block),
                "true" if index == 0 else "false",
                html.escape(block),
                label,
            )
        )
        panes.append(
            '<div class="tray-pane" id="tray-pane-%s" role="tabpanel"'
            ' aria-labelledby="tray-tab-%s" data-tray-pane="%s" data-block="%s"'
            ' data-label="%s" data-spec="%s" data-revision="%s" data-size="%d"'
            ' tabindex="0"%s>'
            % (
                html.escape(block),
                html.escape(block),
                html.escape(block),
                html.escape(block),
                html.escape(label),
                html.escape(spec, quote=True),
                html.escape(revision, quote=True),
                document["size"],
                "" if index == 0 else " hidden",
            )
            + "\n"
            + '  <div class="tray-board">%s</div>' % (
                tray_table(copy, spec, revision, block, document, field_index),
            )
            + "\n"
            + "  %s" % (tray_legend(copy, document.get("sections") or []),)
            + "\n</div>"
        )

    bits = "".join(
        '<span class="tray-bit" data-bit="%d">%d</span>' % (bit, bit)
        for bit in range(TRAY_COLUMNS // 2 - 1, -1, -1)
    )
    out = [
        '<section class="tray" id="tray-figure" data-tray %s>'
        % (" ".join(attributes),),
        '  <p class="tray-hint">%s</p>' % (bilingual(*copy.pair("home.tray.hint")),),
        '  <div class="tray-tabs" role="tablist">',
        "\n".join(tabs),
        "  </div>",
        '  <div class="tray-panes">',
        "\n".join(panes),
        "  </div>",
        '  <script id="tray-fields" type="application/json">%s</script>'
        % (
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace(
                "</", "<\\/"
            ),
        ),
        '  <div class="tray-tip" id="tray-tip" role="tooltip" hidden>',
        '    <p class="tray-tip-name" id="tray-tip-name"></p>',
        '    <p class="tray-tip-desc" id="tray-tip-desc"></p>',
        '    <p class="tray-tip-tables" id="tray-tip-tables"></p>',
        "  </div>",
        '  <div class="tray-detail" id="tray-detail" aria-live="polite">',
        '    <p class="tray-detail-idle" id="tray-detail-idle">%s</p>'
        % (bilingual(*copy.pair("home.tray.detail")),),
        '    <button type="button" class="tray-detail-toggle" id="tray-detail-toggle"'
        ' aria-expanded="false" aria-controls="tray-detail-body" hidden>%s</button>'
        % (bilingual(*copy.pair("home.tray.collapse")),),
        '    <div class="tray-detail-body" id="tray-detail-body" hidden>',
        '      <h3 class="tray-detail-name" id="tray-detail-name"></h3>',
        '      <p class="tray-detail-meta" id="tray-detail-meta"></p>',
        '      <p class="tray-detail-desc" id="tray-detail-desc"></p>',
        '      <p class="tray-detail-bits" id="tray-detail-bits">%s</p>' % (bits,),
        '      <p class="tray-detail-tables" id="tray-detail-tables"></p>',
        '      <p class="tray-detail-link">'
        '<a class="tray-detail-open" id="tray-detail-link" href="#">%s</a></p>'
        % (bilingual(*copy.pair("home.tray.byte_link")),),
        "    </div>",
        '    <p class="tray-detail-note" id="tray-detail-note" hidden></p>',
        "  </div>",
        "</section>",
    ]
    return "\n".join(out)


def render_home(template, entries, blocks, switch_templates, notice, table_sets=None):
    """站点首页：讲清这条总线的形状，再把已收录的映射列出去处。

    首页不依赖任何单个寄存器映射，所以先渲染它；映射清单来自 data/，
    收录了哪些就列哪些，不在这里写死。
    """
    # 协议名从 data/ 推出来，不在代码里另写一份（写两份迟早对不上）。
    # 没有数据就没有首页可渲染：校验阶段已经拦下，这里只兜住不变量。
    if not blocks:
        fail("没有任何寄存器映射，首页无从渲染")
    spec = blocks[0][0]
    values = {
        "default_lang": DEFAULT_LANG,
        "spec": spec.upper(),
        "style_href": "style.css",
        "lang_href": "lang.js",
        "skin_href": "skin.js",
        "notice_href": "notice.js",
        "tray_href": "tray.js",
        "notice": notice,
    }
    copy = Copy(entries, values)
    # 只有包含 A2h 映射的站点才有图 4-1；不渲染空链接，避免部分
    # 协议数据集（例如只有 A0h）在首页产生失效入口。
    figure_block = next(
        (item for item in blocks if item[2] == FIGURE_BLOCK),
        None,
    )
    if figure_block is not None:
        figure_href = figure_url(figure_block[0], figure_block[1])
        values["figure_entry"] = (
            '<p class="figure-entry"><a href="%s">%s</a></p>'
            % (figure_href, bilingual(*copy.pair("a2.figure.see")))
        )
    else:
        values["figure_entry"] = ""
    title_zh, title_en = titles(copy, "home.title")
    values.update(switch_values(copy, switch_templates))
    values["blocks"] = render_home_blocks(copy, blocks)
    values["tray"] = render_tray(copy, blocks, table_sets)
    return render(
        copy.expand(template),
        dict(values, title_zh=title_zh, title_en=title_en),
    )


def figure_url(spec, revision):
    """概览页「去 A2h 页看图」的落点：A2h 索引页 + 折叠块的页内锚点。

    页面结构（哪块有图、锚叫什么）只有 build.py 知道，模板不该复制一份；
    站点根到 A2h 索引页的深度固定为三层，与 SitePage 的 depth 同一套算法。
    """
    return "%s/%s/%s/index.html#%s" % (
        html.escape(spec),
        html.escape(revision),
        FIGURE_BLOCK,
        FIGURE_FOLD_ID,
    )


def render_home_blocks(copy, blocks):
    """已收录的映射：一个一行，链接到它自己的索引页。

    字节数取自 document["size"]，不写进文案：数据变了文案不该跟着错。
    """
    items = []
    for spec, revision, block, document in blocks:
        key = "home.block.%s" % (block,)
        blurb = copy.pair(key) if key in copy.entries else copy.pair("home.block.other")
        size = Copy(copy.entries, dict(copy.values, size=document["size"])).pair(
            "home.block.size"
        )
        items.append(
            '<li><a href="%s/%s/%s/index.html"><code>%s</code> '
            '<span class="block-go">%s</span></a>'
            '<span class="block-meta">%s · %s</span></li>'
            % (
                html.escape(spec),
                html.escape(revision),
                html.escape(block),
                block_label(block),
                bilingual(*copy.pair("home.open")),
                bilingual(*blurb),
                bilingual(*size),
            )
        )
    return "\n    ".join(items)


def build(data_dir, dist_dir, site_dir, schema_dir):
    _, errors = schema_check.validate_data_dir(data_dir, schema_dir)
    if errors:
        for message in errors:
            print(message, file=sys.stderr)
        fail("数据未通过校验（%d 处）" % (len(errors),))

    entries = load_copy(site_dir)
    templates = Path(site_dir) / "templates"
    byte_template = (templates / "byte.html").read_text(encoding="utf-8")
    index_template = (templates / "index.html").read_text(encoding="utf-8")
    tables_template = (templates / "tables.html").read_text(encoding="utf-8")
    table_template = (templates / "table.html").read_text(encoding="utf-8")
    switch_template = (templates / "lang-switch.html").read_text(encoding="utf-8")
    skin_template = (templates / "skin-switch.html").read_text(encoding="utf-8")
    switch_templates = (switch_template, skin_template)
    home_template = (templates / "home.html").read_text(encoding="utf-8")
    notice_template = (templates / "notice.html").read_text(encoding="utf-8")

    dist = Path(dist_dir).resolve()
    root = ROOT.resolve()
    if dist == root or root.is_relative_to(dist):
        fail("--dist %s 不安全（不能是仓库根或它的上级目录）" % (dist,))
    if dist.exists():
        shutil.rmtree(dist)
    dist.mkdir(parents=True)

    for asset in ASSETS:
        shutil.copyfile(Path(site_dir) / asset, dist / asset)
    shutil.copyfile(Path(site_dir) / "search.js", dist / "search.js")

    notice = render(Copy(entries, {"default_lang": DEFAULT_LANG}).expand(notice_template), {})


    blocks, registries = load_blocks(data_dir)
    search_aliases = load_search_aliases(site_dir)
    table_files = load_tables(data_dir)
    table_documents = table_files
    revisions = set()
    table_sets = {}
    for spec, revision, block, document in blocks:
        registry = registries.get((spec, revision))
        key = (spec, revision)
        if key not in table_sets:
            table_sets[key] = TableSet(
                spec,
                revision,
                registry,
                {name: doc for s, r, name, doc in blocks if (s, r) == key},
                table_files.get(key, {}),
            )
        out_dir = dist / spec / revision / block
        out_dir.mkdir(parents=True)
        depth = len(out_dir.relative_to(dist).parts)
        page = Page(
            entries,
            spec,
            revision,
            block,
            document,
            depth,
            registry,
            tables=table_sets[key],
            search_aliases=search_aliases,
        )
        # 字段页与索引页直接填，不经过 finish()：两者共用同一个 Page 对象。
        page.values.update(switch_values(page.copy, switch_templates))
        page.values["notice"] = notice

        # 每个地址一页：条目覆盖了哪些地址，就为哪些地址生成页面。
        for address in range(document["size"]):
            rendered = page.render_byte(byte_template, address)
            (out_dir / ("%d.html" % address)).write_text(
                rendered, encoding="utf-8", newline="\n"
            )
        (out_dir / "index.html").write_text(
            page.render_index(index_template, table_documents.get((spec, revision), {})),
            encoding="utf-8",
            newline="\n",
        )
        revisions.add((spec, revision))

    for spec, revision in sorted(revisions):
        registry = registries.get((spec, revision))
        if registry is None:
            continue
        rev_dir = dist / spec / revision
        rev_dir.mkdir(parents=True, exist_ok=True)
        depth = len(rev_dir.relative_to(dist).parts)
        page = TablesPage(entries, spec, revision, registry, depth)
        page.values["notice"] = notice
        (rev_dir / "tables.html").write_text(
            page.render(tables_template, switch_templates), encoding="utf-8", newline="\n"
        )

        # 表页：登记里说「可读」的每张表一页，按表号命名。
        # 待补的表不生成页面——索引不给链接，字段页也不展开，三处同一份判断。
        tables = table_sets.get((spec, revision))
        if tables is None:
            continue
        table_dir = rev_dir / "table"
        for entry in registry.get("tables", []):
            number = entry["number"]
            if table_status(entry) == "pending":
                continue
            document = tables.document(number, tables.page_prefix(number))
            if document is None:
                continue
            table_dir.mkdir(parents=True, exist_ok=True)
            table_page = TablePage(
                entries,
                spec,
                revision,
                entry,
                document,
                len(table_dir.relative_to(dist).parts),
            )
            table_page.values["notice"] = notice
            (table_dir / ("%s.html" % (number,))).write_text(
                table_page.render(table_template, switch_templates),
                encoding="utf-8",
                newline="\n",
            )

    (dist / "index.html").write_text(
        render_home(
            home_template, entries, blocks, switch_templates, notice, table_sets
        ),
        encoding="utf-8",
        newline="\n",
    )

    print("构建完成：%d 个寄存器映射，产物在 %s" % (len(blocks), dist))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="把 data/ 渲染成静态站点 dist/")
    parser.add_argument("--data", default=str(DEFAULT_DATA), help="数据目录，默认 data/")
    parser.add_argument("--dist", default=str(DEFAULT_DIST), help="产物目录，默认 dist/")
    parser.add_argument("--site", default=str(DEFAULT_SITE), help="站点源目录（templates/、style.css、lang.js、skin.js、i18n.json），默认 site/")
    parser.add_argument("--schema", default=str(DEFAULT_SCHEMA), help="schema 目录，默认 schema/")
    args = parser.parse_args(argv)
    return build(args.data, args.dist, args.site, args.schema)


if __name__ == "__main__":
    sys.exit(main())
