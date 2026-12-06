"""首页托盘：一格一字节的可视图（接缝仍是 tools/build.py）。

#20 定的是尺寸与分区：一格一字节、16 列 × 8 行、可点击区 ≥44 CSS px、分区色跟着
document["sections"] 走；#18 定的是交互：悬停给摘要、点击展开详情、盘面只占一个
Tab 停靠点、Esc 分层收起。所以这里分两半测——

标记（产物）：格是谁、写的是什么、连到哪页，全部与 data/ 里的定义对齐；
行为（site/tray.js）：用 node 跑一遍真实脚本 + 最小 DOM 桩（tests/fixtures/tray-probe.js），
    测规则本身，而不是模板里恰好写着的一句话。

托盘把字段原文内嵌进首页（script#tray-fields），运行期才拼浮层与详情条，
因此节点里没有现成的说明文字：断言只看结构、data-* 与降级文案，不看散文。
"""

import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from artifacts import DIST, build, node  # noqa: E402

HOME = DIST / "index.html"
PROBE = ROOT / "tests" / "fixtures" / "tray-probe.js"
DATA_DIR = ROOT / "data" / "sff-8472" / "rev-12.4"
STYLE_CSS = ROOT / "site" / "style.css"
BLOCKS = ("a0", "a2")

TRAY = re.compile(r'<section class="tray".*?</section>', re.S)
CELL = re.compile(r'<td class="(tray-cell[^"]*)"([^>]*)>([^<]*)</td>')
PAYLOAD = re.compile(
    r'<script id="tray-fields" type="application/json">(.*?)</script>', re.S
)
ATTR = re.compile(r'([\w-]+)="([^"]*)"')
TAB = re.compile(r'<button type="button" class="tray-tab"[^>]*>')
PANE = re.compile(r'<div class="tray-pane"[^>]*>')
TIP = re.compile(r'<div class="tray-tip"[^>]*>(.*?)</div>', re.S)
BIT_SPAN = re.compile(r'<span class="tray-bit" data-bit="(\d)">')


def document(block):
    """读一份生成后的寄存器块数据：格的期望值全部由它算出来，不另抄一份。"""
    path = DATA_DIR / ("%s.json" % (block,))
    return json.loads(path.read_text(encoding="utf-8"))


def zone_of(sections, address):
    """地址落在第几个分区；与 tools/build.py 的 tray_zone 同一条规则。"""
    for index, section in enumerate(sections):
        if section["start"] <= address <= section["end"]:
            return index
    return 0


def expectations():
    """地址 -> (分区序号, 是否保留, 字段长度, 位号列表)，两块分开记。"""
    table = {}
    for block in BLOCKS:
        data = document(block)
        sections = data.get("sections") or []
        cells = {}
        for byte in data["bytes"]:
            for offset in range(byte.get("length", 1)):
                cells[byte["address"] + offset] = (
                    zone_of(sections, byte["address"] + offset),
                    bool(byte.get("reserved")),
                    byte.get("length", 1),
                    byte["address"],
                    [bit["bit"] for bit in byte.get("bits") or []],
                )
        table[block] = cells
    return table


def cells_of(markup):
    """全部格：(块, 地址, class, data-*, 格面文字)。"""
    found = []
    for classes, rest, text in CELL.findall(markup):
        attrs = dict(ATTR.findall(rest))
        ident = attrs.get("id", "")
        match = re.match(r"cell-([a-z0-9]+)-(\d+)$", ident)
        if not match:
            raise AssertionError("格的 id 不成形：%r" % (ident,))
        found.append(
            {
                "block": match.group(1),
                "address": int(match.group(2)),
                "classes": classes.split(),
                "attrs": attrs,
                "text": text.strip(),
            }
        )
    return found


class TrayMarkupTest(unittest.TestCase):
    """产物：一块格盘该长的样子。"""

    @classmethod
    def setUpClass(cls):
        build()
        cls.html = HOME.read_text(encoding="utf-8")
        found = TRAY.search(cls.html)
        cls.markup = found.group(0) if found else ""
        payload = PAYLOAD.search(cls.html)
        cls.payload = json.loads(payload.group(1)) if payload else {}
        cls.cells = cells_of(cls.markup)
        cls.expected = expectations()

    def test_overview_embeds_the_tray_between_the_cards_and_the_index(self):
        """#15 的位置：概念卡之后、已收录清单之前。

        图 4-1 已搬进 A2h 索引页（#29），首页的前锚换成概念卡；
        锚找不到时直接失败，不再让 find() 的 -1 把断言静默放过去。
        """
        start = self.html.find('<section class="tray"')
        self.assertGreaterEqual(start, 0, "首页没有托盘")
        cards = self.html.find('class="card-grid"')
        listing = self.html.find('class="block-list"')
        self.assertGreaterEqual(cards, 0, "首页没有概念卡")
        self.assertGreaterEqual(listing, 0, "首页没有已收录清单")
        self.assertLess(cards, start, "托盘跑到概念卡前面去了")
        self.assertLess(start, listing, "托盘跑到已收录清单后面去了")

    def test_one_cell_per_byte_and_nothing_else(self):
        """256 个字节就是 256 个格：不漏、不多、没有重复地址。"""
        wanted = sum(len(self.expected[block]) for block in BLOCKS)
        self.assertEqual(len(self.cells), wanted, "格数与字节数对不上")
        seen = {(cell["block"], cell["address"]) for cell in self.cells}
        self.assertEqual(len(seen), len(self.cells), "有格重复了同一个地址")

    def test_each_cell_is_its_own_address(self):
        """格面写的是它自己的地址：两位十六进制，与 data-a / id 三处一致。"""
        for cell in self.cells:
            self.assertEqual(
                cell["text"],
                "%02X" % (cell["address"],),
                "cell-%s-%d 的格面不是它自己的地址"
                % (cell["block"], cell["address"]),
            )
            self.assertEqual(
                cell["attrs"].get("data-a"),
                str(cell["address"]),
                "cell-%s-%d 的 data-a 与 id 不一致"
                % (cell["block"], cell["address"]),
            )

    def test_cells_follow_the_sections_and_the_data(self):
        """分区色、保留、跨字节、有位定义：四件事都从 data/ 推出来，不是另写一份。"""
        for cell in self.cells:
            block, address = cell["block"], cell["address"]
            wanted = self.expected[block].get(address)
            if wanted is None:
                self.assertIn(
                    "is-empty", cell["classes"], "空位没有标成空位"
                )
                continue
            zone, reserved, length, head, bits = wanted
            self.assertIn(
                "z%d" % (zone % 4),
                cell["classes"],
                "cell-%s-%d 没落在第 %d 个分区" % (block, address, zone),
            )
            self.assertEqual(
                "is-reserved" in cell["classes"],
                reserved,
                "cell-%s-%d 的保留标记与数据不一致" % (block, address),
            )
            if length > 1:
                mark = "is-multi" if address == head else "is-cont"
                self.assertIn(
                    mark,
                    cell["classes"],
                    "cell-%s-%d 少了跨字节的 %s" % (block, address, mark),
                )
            self.assertEqual(
                "has-bits" in cell["classes"],
                bool(bits),
                "cell-%s-%d 的位域标记与数据不一致" % (block, address),
            )
            self.assertEqual(
                cell["attrs"].get("data-len"),
                str(length),
                "cell-%s-%d 的字段长度不对" % (block, address),
            )
            self.assertEqual(
                (cell["attrs"].get("data-bits") or ""),
                ",".join(str(bit) for bit in sorted(bits, reverse=True)),
                "cell-%s-%d 的位号列不出来" % (block, address),
            )

    def test_grid_is_sixteen_columns_by_eight_rows(self):
        """16 列 × 8 行：列头 0-F 各一组，行带 00h 起每 16 一格。"""
        heads = re.findall(r'<th scope="col" class="tray-col">([0-9A-F])</th>', self.markup)
        self.assertEqual(len(heads), 16 * len(BLOCKS), "列头不是两块各 16 个")
        self.assertEqual(heads[:16], [format(value, "X") for value in range(16)])
        rows = re.findall(r'<span class="tray-row">(\d\dh)</span>', self.markup)
        self.assertEqual(len(rows), 8 * len(BLOCKS), "行带不是两块各 8 条")
        self.assertEqual(
            rows[:8], ["%02Xh" % (row * 16,) for row in range(8)], "行带的地址不对"
        )

    def test_tabs_name_the_block_and_stay_readable(self):
        """两块各一盘：标签始终可见，因为它决定了 92 是哪一块的 92。"""
        tabs = TAB.findall(self.markup)
        self.assertEqual(len(tabs), len(BLOCKS), "页签不是每块一个")
        panes = PANE.findall(self.markup)
        self.assertEqual(len(panes), len(BLOCKS), "盘面不是每块一个")
        for index, (tab, pane) in enumerate(zip(tabs, panes)):
            tab_attrs = dict(ATTR.findall(tab))
            pane_attrs = dict(ATTR.findall(pane))
            block = BLOCKS[index]
            self.assertEqual(tab_attrs.get("role"), "tab")
            self.assertEqual(tab_attrs.get("data-tray-tab"), block)
            self.assertEqual(
                tab_attrs.get("aria-controls"), pane_attrs.get("id"), "页签没指向自己的盘"
            )
            self.assertEqual(pane_attrs.get("role"), "tabpanel")
            self.assertEqual(pane_attrs.get("aria-labelledby"), tab_attrs.get("id"))
            self.assertEqual(
                tab_attrs.get("aria-selected"),
                "true" if index == 0 else "false",
                "同时展开两个盘会让人比错地址",
            )
        self.assertIn("A0h", self.markup, "页签没有写块名")
        self.assertIn("A2h", self.markup, "页签没有写块名")
        # 只有第二块默认收起：同时摆两个盘，读者会拿错地址去比。
        self.assertNotIn("hidden", panes[0], "第一块不该默认收起")
        self.assertIn("hidden", panes[1], "第二块没有默认收起")

    def test_every_cell_can_open_its_byte_page(self):
        """格是入口：data-href 指向真实页面，锚点就是 #16 定下的 #byte-N。"""
        pattern = re.compile(r"^sff-8472/12\.4/(a0|a2)/(\d+)\.html#byte-(\d+)$")
        for cell in self.cells:
            href = cell["attrs"].get("data-href") or ""
            match = pattern.match(href)
            self.assertIsNotNone(
                href and match,
                "cell-%s-%d 没有指向逐字节页：%r"
                % (cell["block"], cell["address"], href),
            )
            self.assertEqual(match.group(1), cell["block"], "链接连到了另一块")
            self.assertEqual(int(match.group(2)), cell["address"], "链接地址与格不符")
            self.assertEqual(int(match.group(3)), cell["address"], "锚点不是这一格")
        # 抽查两页真的带着这个锚点（256 页都读一遍太贵，锚点是同一处渲染）。
        for block, address in (("a0", 92), ("a2", 92)):
            page = (DIST / "sff-8472" / "12.4" / block / ("%d.html" % (address,))).read_text(
                encoding="utf-8"
            )
            self.assertIn('id="byte-%d"' % (address,), page, "逐字节页没有锚点")

    def test_detail_panel_announces_its_state(self):
        """#18 的第 2 条：详情条是 disclosure，开合状态挂在 aria-expanded 上。"""
        self.assertIn('id="tray-detail"', self.markup)
        self.assertRegex(self.markup, r'id="tray-detail"[^>]*aria-live="polite"')
        toggle = re.search(r'<button[^>]*id="tray-detail-toggle"[^>]*>', self.markup)
        self.assertIsNotNone(toggle, "详情条没有开合按钮")
        attrs = dict(ATTR.findall(toggle.group(0)))
        self.assertEqual(attrs.get("aria-expanded"), "false", "初始不该是展开的")
        self.assertEqual(attrs.get("aria-controls"), "tray-detail-body")
        self.assertIn("hidden", toggle.group(0), "没选中时按钮不该露面")
        body = re.search(r'<div[^>]*id="tray-detail-body"[^>]*>', self.markup)
        self.assertIsNotNone(body, "详情条没有内容容器")
        self.assertIn("hidden", body.group(0), "没选中时内容不该占位")

    def test_the_tip_holds_no_links(self):
        """浮层里放链接等于在格上再叠一个焦点陷阱：摘要就只给摘要。"""
        tip = TIP.search(self.markup)
        self.assertIsNotNone(tip, "首页没有浮层节点")
        self.assertIn("hidden", TIP.search(self.markup).group(0))
        self.assertNotIn("<a", tip.group(1), "浮层里出现了链接")

    def test_bit_ruler_counts_from_seven_to_zero(self):
        """位尺固定 8 格、7→0：保留位也要占位置，否则 5 与 4 会看错行。"""
        ruler = re.search(r'id="tray-detail-bits">(.*?)</p>', self.markup, re.S)
        self.assertIsNotNone(ruler, "详情条没有位尺")
        self.assertEqual(
            BIT_SPAN.findall(ruler.group(1)),
            ["7", "6", "5", "4", "3", "2", "1", "0"],
            "位尺不是从 7 数到 0",
        )

    def test_degradation_copy_travels_with_the_tray(self):
        """三条降级文案要跟着图走：脚本取不到 i18n，只能读 figure 上的 data-*。"""
        opening = re.search(r'<section class="tray"[^>]*>', self.markup).group(0)
        attrs = dict(ATTR.findall(opening))
        for name in ("range", "bit", "hash"):
            for lang in ("zh", "en"):
                key = "data-note-%s-%s" % (name, lang)
                value = attrs.get(key) or ""
                self.assertTrue(value.strip(), "缺 %s" % (key,))
                self.assertIn(
                    "{", value, "%s 没有留给脚本填空的位置：%r" % (key, value)
                )

    def test_tray_does_not_depend_on_bitmaps(self):
        for banned in ("<img", "data:image", ".png", ".jpg", ".jpeg", ".gif", ".webp"):
            self.assertNotIn(banned, self.markup, "托盘依赖了位图：%r" % (banned,))

    def test_cells_keep_a_forty_four_pixel_target(self):
        """#20 的硬条件：可点击区 ≥44×44；缩格等于把它作废，所以几何写死在样式里。"""
        css = STYLE_CSS.read_text(encoding="utf-8")
        rule = re.search(r"\.tray-cell\s*\{(.*?)\}", css, re.S)
        self.assertIsNotNone(rule, "样式里没有 .tray-cell")
        body = rule.group(1)
        self.assertRegex(body, r"width:\s*44px", "格宽不是 44px")
        self.assertRegex(body, r"height:\s*44px", "格高不是 44px")

    def test_payload_carries_one_record_per_definition(self):
        """内嵌的字段表按定义去重：跨字节字段只有一条，续格指向同一条。"""
        for block in BLOCKS:
            data = document(block)
            fields = self.payload[block]["fields"]
            self.assertEqual(
                len(fields),
                len(data["bytes"]),
                "%s 的字段条数不是定义的条数" % (block,),
            )
            self.assertEqual(self.payload[block]["size"], data["size"])
            for field in fields:
                self.assertIn("a", field)
                self.assertIn("l", field)
                self.assertEqual(len(field["n"]), 2, "字段名不是双语")
                self.assertEqual(len(field["d"]), 2, "说明不是双语")
                for lang in field["n"] + field["d"]:
                    self.assertTrue(lang.strip(), "字段文案有一版是空的")

    def test_payload_marks_which_tables_can_be_opened(self):
        """表号带一个「能不能打开」的位：待补的表照样报号，但不给链接。"""
        registry = json.loads(
            (DATA_DIR / "table-registry.json").read_text(encoding="utf-8")
        )
        status = {entry["number"]: entry["status"] for entry in registry["tables"]}
        marked = 0
        for block in BLOCKS:
            for field in self.payload[block]["fields"]:
                for number, openable in field["t"]:
                    self.assertEqual(
                        bool(openable),
                        status.get(number) in ("generated", "collected"),
                        "表 %s 的链接标记与它的状态不一致" % (number,),
                    )
                    marked += 1
        self.assertGreater(marked, 0, "没有任何字段引用表，这条断言等于没跑")

    def test_every_referenced_table_page_exists(self):
        """标成可打开的表，页面就得真的在：链接指空等于把读者送进 404。"""
        for block in BLOCKS:
            for field in self.payload[block]["fields"]:
                for number, openable in field["t"]:
                    if not openable:
                        continue
                    page = DIST / "sff-8472" / "12.4" / "table" / ("%s.html" % (number,))
                    self.assertTrue(page.is_file(), "表 %s 的页面不存在" % (number,))


class TrayBehaviourTest(unittest.TestCase):
    """行为：site/tray.js 的规则，用 node 桩跑。"""

    @classmethod
    def setUpClass(cls):
        build()

    def scenario(self, name):
        return node(PROBE, name)

    def test_click_opens_the_detail_below_the_grid(self):
        seen = self.scenario("select")
        self.assertEqual(seen["selected"], ["cell-a0-92"], "点完没有选中这一格")
        detail = seen["detail"]
        self.assertEqual(detail["expanded"], "true", "详情条没有展开")
        self.assertTrue(detail["name"].strip(), "详情条没有字段名")
        self.assertTrue(detail["desc"].strip(), "详情条没有说明")
        self.assertEqual(detail["meta"], "0x5C", "详情条的地址不是这一格")
        self.assertTrue(detail["idleHidden"], "选中之后还留着问句")
        self.assertTrue(
            detail["link"].endswith("sff-8472/12.4/a0/92.html#byte-92"),
            "详情条没有指向逐字节页：%r" % (detail["link"],),
        )
        self.assertEqual(seen["hash"], "#cell-a0-92", "选中没有写回地址栏")

    def test_bit_ruler_separates_reserved_from_defined(self):
        """保留位不能与已定义位同色：看不清哪几位真的定义了。#18 的硬条件。"""
        bits = self.scenario("select")["detail"]["bits"]
        classes = {row["bit"]: row["className"] for row in bits}
        self.assertEqual(
            [row["bit"] for row in bits], [7, 6, 5, 4, 3, 2, 1, 0], "位尺顺序不对"
        )
        for bit, name in classes.items():
            self.assertIn(
                "is-reserved" if bit in (7, 1, 0) else "is-defined",
                name,
                "第 %d 位的着色与数据不一致" % (bit,),
            )

    def test_hover_opens_a_summary(self):
        seen = self.scenario("hover")
        self.assertFalse(seen["open"]["hidden"], "悬停没有给出摘要")
        self.assertEqual(seen["describedBy"], "tray-tip", "浮层没有与格绑定")
        self.assertTrue(seen["open"]["name"].strip(), "浮层没有字段名")
        self.assertTrue(seen["open"]["desc"].strip(), "浮层没有说明")
        self.assertFalse(seen["open"]["tablesHidden"], "浮层没有报表号")
        self.assertTrue(seen["afterLeave"]["hidden"], "指针离开后浮层没收起")

    def test_hover_does_not_touch_the_selection(self):
        """三态之一：悬停只换浮层，选中留在原处。"""
        seen = self.scenario("hover-keeps-selection")
        self.assertEqual(seen["selected"], ["cell-a0-0"])
        self.assertNotEqual(seen["hoveredName"], "", "悬停没有显示另一格的摘要")
        self.assertEqual(seen["nameBefore"], seen["nameAfter"], "悬停改动了选中")

    def test_keyboard_walks_the_grid(self):
        """盘只占一个 Tab 停靠点：进去落在首格，方向键按地址走，Home/End 到行首行尾。"""
        seen = self.scenario("keyboard")
        self.assertEqual(seen["start"], "cell-a0-0", "走进盘面没有落在首格")
        self.assertEqual(
            seen["trail"],
            [
                "cell-a0-0",
                "cell-a0-1",
                "cell-a0-17",
                "cell-a0-33",
                "cell-a0-32",
                "cell-a0-47",
                "cell-a0-46",
            ],
            "方向键的走位不对（→ ↓ ↓ Home End ←）",
        )
        self.assertTrue(all(seen["prevented"]), "方向键没有拦住页面滚动")

    def test_enter_selects_the_focused_cell(self):
        seen = self.scenario("keyboard-enter")
        self.assertEqual(seen["selected"], ["cell-a0-1"], "回车没有选中焦点所在的格")
        self.assertEqual(seen["hash"], "#cell-a0-1", "回车没有写回地址栏")

    def test_escape_closes_one_layer_at_a_time(self):
        """Esc 先收浮层，第二下才清选中：一下全清等于把读者刚看的东西抹掉。"""
        seen = self.scenario("escape-layers")
        # 桩里的 tip 是「浮层是否收起」这一位：true 表示已经收起来了。
        self.assertTrue(seen["afterFirst"]["tip"], "第一下 Esc 没有收起浮层")
        self.assertEqual(
            seen["afterFirst"]["selected"], ["cell-a0-92"], "第一下 Esc 不该动选中"
        )
        self.assertEqual(seen["afterSecond"]["selected"], [], "第二下 Esc 没有清选中")
        detail = seen["detail"]
        self.assertFalse(detail["idleHidden"], "清掉之后没有回到问句")
        self.assertTrue(detail["bodyHidden"], "清掉之后详情还占着位置")
        self.assertEqual(detail["expanded"], "false", "aria-expanded 没有回落")

    def test_switching_blocks_drops_the_selection(self):
        """A2h 的 92 与 A0h 的 92 是两件事：换盘还留着选中就是在说同一件事。"""
        seen = self.scenario("tab-switch")
        self.assertEqual(seen["before"], ["cell-a0-92"])
        self.assertEqual(seen["after"], [], "换盘之后选中还在")
        panes = {pane["block"]: pane for pane in seen["panes"]}
        self.assertEqual(panes["a2"]["selected"], "true")
        self.assertFalse(panes["a2"]["hidden"], "换过去的盘没有展开")
        self.assertTrue(panes["a0"]["hidden"], "原来那块没有收起")

    def test_deep_link_opens_the_named_block_and_cell(self):
        """#16 的深链：#cell-a2-92-bit4 要落到 A2h 的 92，并且认得出位不存在。"""
        seen = self.scenario("deep-link")
        self.assertEqual(seen["selected"], ["cell-a2-92"], "深链没有落到这一格")
        panes = {pane["block"]: pane for pane in seen["panes"]}
        self.assertFalse(panes["a2"]["hidden"], "深链没有展开 A2h")
        self.assertTrue(panes["a0"]["hidden"], "深链没有收起 A0h")
        detail = seen["detail"]
        self.assertTrue(detail["name"].strip())
        self.assertIn("3", detail["meta"], "详情条没有说这是个 3 字节字段")
        self.assertFalse(detail["noteHidden"], "位不存在却没有说")
        self.assertIn("第 4 位", detail["note"], "没说清是哪一位不存在")
        self.assertTrue(detail["bitsHidden"], "没有位域却摆了一把位尺")
        self.assertEqual(seen["scrolled"], ["cell-a2-92"], "深链没有把格滚进视线")
        self.assertEqual(
            seen["hash"], "#cell-a2-92", "位不该单独写回片段（#bit<n> 不自足）"
        )

    def test_out_of_range_deep_link_does_not_clamp(self):
        """越界地址不 clamp：把 300 挪成 127 会让读者以为那是他要找的字节。"""
        seen = self.scenario("deep-link-range")
        self.assertEqual(seen["selected"], [], "越界地址居然选中了某一格")
        self.assertIsNone(seen["hash"], "越界地址不该写回地址栏")
        detail = seen["detail"]
        self.assertFalse(detail["noteHidden"], "越界了却没有说")
        for term in ("300", "128", "127"):
            self.assertIn(term, detail["note"], "降级文案没有说清范围")

    def test_a_bit_that_does_not_exist_does_not_fake_a_selection(self):
        seen = self.scenario("deep-link-bit")
        self.assertEqual(
            seen["selected"], ["cell-a0-0"], "保留字节本身仍然该被选中"
        )
        detail = seen["detail"]
        self.assertFalse(detail["noteHidden"], "位不存在却没有说")
        self.assertIn("第 4 位", detail["note"])
        self.assertTrue(detail["bitsHidden"], "没有位域却摆了一把位尺")

    def test_unreadable_fragment_still_opens_the_grid(self):
        seen = self.scenario("deep-link-garbage")
        self.assertEqual(seen["selected"], [], "认不出的片段不该选中任何格")
        panes = {pane["block"]: pane for pane in seen["panes"]}
        self.assertFalse(panes["a0"]["hidden"], "认不出的片段连盘面都没展开")

    def test_language_switch_refills_the_panel(self):
        """双语走既有 bilingual()：切语言只重拼一次文字，不重建页面、不请求。"""
        seen = self.scenario("language")
        zh, en = seen["zh"], seen["en"]
        self.assertNotEqual(zh["name"], en["name"], "切语言没有换字段名")
        self.assertNotIn("诊断", en["name"], "英文版还留着中文")
        self.assertNotEqual(zh["desc"], en["desc"], "切语言没有换说明")
        self.assertIn("表", zh["tables"], "中文版没报表号")
        self.assertIn("Table", en["tables"], "英文版没报表号")
        self.assertTrue(seen["tipHidden"], "切语言时浮层该收起，否则会挂着旧语言的文字")

    def test_pending_tables_are_named_not_placeheld(self):
        """待补的表要把号说出来：详情条里出现「{number}」就是漏了填空。"""
        seen = self.scenario("deep-link")
        self.assertNotIn("{", seen["detail"]["tables"], "详情条漏填了表号")
        self.assertNotIn("{", seen["detail"]["note"], "降级文案漏填了")


if __name__ == "__main__":
    unittest.main()

