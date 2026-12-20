"""#30：索引表 127 行加「见图 4-1」页内锚点。

接缝与 #29 相同（tools/build.py 的产物 + site/figure-link.js 的行为）：
- A2h 索引表 127 行在**名称格**（第二列）里带一条指向折叠块的页内链接；
- 链接的 href 在本页里解析得到一个真实的 id（不是死链）；
- A0h 索引页没有这条链接（它不出图，链接只能是死链）；
- 窄屏 ≤40rem 藏掉的是说明列（第三列）；链接落在恒显的第二列，由样式声明读出，不量浏览器；
- 点了直达图：地址栏片段命中折叠块时它必须是展开的（首载与 hashchange 都算），
  脚本不在时链接仍落到折叠块的开关上，不是落到看不见的图上。

哪行该带链接由数据说（地址 127），不由测试硬编码位置；文案走 i18n。
"""

import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from artifacts import A0_INDEX, A2_INDEX, ROOT, build, node  # noqa: E402

FIGURE_LINK = re.compile(r'<a class="figure-link" href="#([^"]+)">')
FOLD_ID = re.compile(r'<details class="bus-map-fold" id="([^"]+)">')
STYLE_CSS = ROOT / "site" / "style.css"
PROBE = ROOT / "tests" / "fixtures" / "figure-link-probe.js"


def read(path):
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def collected_row(html, address_hex):
    """整行（含地址格）：返回 <tr ...>...</tr>，找不到给空串。"""
    found = re.search(
        r'<tr class="collected"><td>%s</td>.*?</tr>' % re.escape(address_hex), html, re.S
    )
    return found.group(0) if found else ""


class FigureAnchorMarkupTest(unittest.TestCase):
    """AC1-AC4：标记与样式。"""

    @classmethod
    def setUpClass(cls):
        build()
        cls.a2 = read(A2_INDEX)
        cls.a0 = read(A0_INDEX)

    def test_row_127_links_to_the_fold_from_the_name_cell(self):
        """AC1：127 行的链接在名称格（第二个 <td>）里，不在说明格。"""
        cells = collected_row(self.a2, "0x7F")
        self.assertTrue(cells, "A2h 索引页没有 127（0x7F）这一行")
        tds = re.findall(r"<td>(.*?)</td>", cells, re.S)
        self.assertEqual(len(tds), 3, "127 行不是三格")
        self.assertIsNotNone(FIGURE_LINK.search(tds[1]), "127 行的名称格里没有「见图 4-1」链接")
        self.assertIsNone(
            FIGURE_LINK.search(tds[2]), "链接落在说明格里：窄屏会把它一起藏掉"
        )

    def test_link_target_exists_on_this_page(self):
        """AC2：href 指向的 id 就是本页折叠块的 id，不是死链。"""
        link = FIGURE_LINK.search(self.a2)
        self.assertIsNotNone(link, "A2h 索引页没有 figure-link")
        target = link.group(1)
        fold = FOLD_ID.search(self.a2)
        self.assertIsNotNone(fold, "折叠块 <details> 没有 id，链接无处可落")
        self.assertEqual(
            target,
            fold.group(1),
            "链接目标 %r 不是折叠块的 id %r" % (target, fold.group(1)),
        )
        self.assertEqual(
            len(re.findall(r'id="%s"' % re.escape(target), self.a2)),
            1,
            "id %s 在页里不唯一" % target,
        )

    def test_link_text_is_bilingual_and_names_the_figure(self):
        link = FIGURE_LINK.search(self.a2)
        inner = self.a2.split(link.group(0), 1)[1].split("</a>", 1)[0]
        self.assertIn('class="i18n"', inner, "链接文字没有中英两版")
        self.assertIn("4-1", inner, "链接文字没有提到图 4-1")
        self.assertNotIn("{{", inner, "链接文字有占位符没被展开")

    def test_a0h_index_has_no_such_link(self):
        """AC3：A0h 不出图，也就不能有指向图的链接。"""
        self.assertIsNone(FIGURE_LINK.search(self.a0), "A0h 索引页出现了见图链接")
        self.assertIsNone(FOLD_ID.search(self.a0), "A0h 索引页出现了折叠块")

    def test_only_the_page_select_row_carries_the_link(self):
        """链接只挂在页选择那一行：别的行指向图只会是噪音。"""
        self.assertEqual(len(FIGURE_LINK.findall(self.a2)), 1, "索引表里不止一行带见图链接")

    def test_narrow_viewport_keeps_the_link_cell_visible(self):
        """AC4：≤40rem 只藏第三列；链接所在的第二列没有 display: none。"""
        css = re.sub(r"/\*.*?\*/", "", read(STYLE_CSS), flags=re.S)
        narrow = re.search(r"@media\s*\(max-width:\s*40rem\)\s*\{(.*?)\n\}", css, re.S)
        self.assertIsNotNone(narrow, "≤40rem 的媒体查询不见了")
        body = re.sub(r"\s+", "", narrow.group(1))
        self.assertIn(
            ".byte-indexth:nth-child(3),.byte-indextd:nth-child(3){display:none;}",
            body,
            "窄屏藏说明列的规则不见了",
        )
        hidden = re.findall(r"([^{}]*\.byte-index[^{}]*)\{([^{}]*display:none[^{}]*)\}", body)
        self.assertTrue(hidden, "窄屏下没有任何藏列规则，判定空转")
        for selector, _rule in hidden:
            self.assertNotIn(
                "nth-child(2)",
                selector,
                "窄屏把名称列也藏了，链接会跟着消失：%s" % selector,
            )

    def test_link_is_styled_as_a_table_link(self):
        css = re.sub(r"/\*.*?\*/", "", read(STYLE_CSS), flags=re.S)
        self.assertRegex(
            css,
            r"\.byte-index\s+\.figure-link\s*\{[^}]*\}",
            ".byte-index .figure-link 没有样式声明",
        )


class FigureAnchorBehaviourTest(unittest.TestCase):
    """AC1 补充：点了直达图——片段命中折叠块时它是展开的。"""

    def scenario(self, name):
        return node(PROBE, name)

    def test_hash_on_load_opens_the_fold(self):
        seen = self.scenario("load-with-hash")
        self.assertEqual(seen["hash"], "#bus-map-fold")
        self.assertTrue(seen["open"], "带着 #bus-map-fold 进来，折叠块没有展开")

    def test_load_without_hash_keeps_the_fold_closed(self):
        seen = self.scenario("load-plain")
        self.assertFalse(seen["open"], "没有片段时折叠块不该默认展开（#29 的契约）")

    def test_hashchange_after_click_opens_the_fold(self):
        seen = self.scenario("click-link")
        self.assertTrue(seen["open"], "点了见图链接，折叠块没有展开")

    def test_repeat_link_reopens_fold_without_hashchange(self):
        seen = self.scenario("repeat-link")
        self.assertFalse(seen["modifiedOpen"], "在新标签打开链接不该改变当前页")
        self.assertTrue(seen["open"], "收起后再点同一锚点，图没有重新展开")

    def test_leaving_the_fold_hash_leaves_it_as_the_reader_set_it(self):
        seen = self.scenario("leave-hash")
        self.assertTrue(seen["open"], "脚本把读者已经展开的折叠块又合上了")


if __name__ == "__main__":
    unittest.main()
