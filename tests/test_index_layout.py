"""#12：索引表在桌面宽度下不溢出容器，行高回到正常值。

根因不在「说明」列，而在「名称」列：多字节字段把字段内每个地址的链接
（`0x04`、`0x05`……）首尾相接塞进同一格，中间没有任何空白，于是整串
变成一个约 1000px 的不可断长词。auto 布局把这个长词换算成该列的
min-content，列宽一路被撑到 1041px，整表 1199px 撑破 960px 的容器，
「说明」列则被压到 80px、整个跑到视口外。

所以断言分两类：一类钉住直接病因（链接之间有断点、列宽由声明决定），
一类钉住结构前提（fixed 布局 + 声明列宽）。真实视口下的数字由浏览器
实测复核，见票面。
"""

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from support import build  # noqa: E402

DIST = ROOT / "dist"
A0_INDEX = DIST / "sff-8472" / "12.4" / "a0" / "index.html"
A2_INDEX = DIST / "sff-8472" / "12.4" / "a2" / "index.html"
STYLE_CSS = ROOT / "site" / "style.css"
TABLES_PAGE = DIST / "sff-8472" / "12.4" / "tables.html"

OFFSETS = re.compile(r'<span class="offsets">(.*?)</span>', re.S)
ADJACENT = re.compile(r"</a><a")


def read(path):
    return Path(path).read_text(encoding="utf-8")


def squeezed(css):
    """去掉注释并把空白压掉，便于按选择器找规则块。"""
    return re.sub(r"\s+", "", re.sub(r"/\*.*?\*/", "", css, flags=re.S))


def rules(css):
    """产出 (选择器, 规则体)，媒体查询内的规则照常产出。"""
    return re.findall(r"([^{}]+)\{([^{}]*)\}", squeezed(css))


class IndexTableLayoutTest(unittest.TestCase):
    """AC1-AC5：不溢出、说明列为主列、地址列窄且不换行、窄屏仍隐藏第三列。"""

    @classmethod
    def setUpClass(cls):
        build()

    def test_field_address_links_have_a_break_opportunity(self):
        """直接病因：字段内地址链接首尾相接，整串成为一个不可断的长词。"""
        for page in (A0_INDEX, A2_INDEX):
            spans = OFFSETS.findall(read(page))
            self.assertTrue(spans, "%s: 没有找到字段内地址链接" % (page.name,))
            for span in spans:
                self.assertIsNone(
                    ADJACENT.search(span),
                    "%s: 字段内地址链接首尾相接，没有任何断点：%r" % (page.name, span[:120]),
                )

    def test_offsets_are_still_links_to_real_pages(self):
        """断点不能靠删链接换来：字段内每个地址仍要指向真实页面。"""
        html = read(A0_INDEX)
        for href in re.findall(r'href="(\d+)\.html"', html):
            self.assertTrue(
                (A0_INDEX.parent / ("%s.html" % href)).is_file(),
                "索引里的 %s.html 没有对应页面" % (href,),
            )
        # 0x03 起的 8 字节字段：字段内每个地址都该在索引里直达。
        for address in range(4, 11):
            self.assertIn('href="%d.html"' % address, html, "字段内地址 %d 不可直达" % (address,))

    def test_index_uses_fixed_layout(self):
        """列宽必须由声明决定：auto 布局会把不可断内容换算成 min-content 后撑破容器。"""
        fixed = [b for s, b in rules(read(STYLE_CSS)) if ".byte-index" in s and "table-layout:fixed" in b]
        self.assertTrue(fixed, "索引表没有声明 table-layout: fixed，列宽仍由内容决定")

    def test_address_and_name_columns_are_bounded(self):
        """地址列定宽且不换行；名称列封顶，剩下的宽度归说明列。"""
        css = read(STYLE_CSS)
        widths = {}
        for selector, body in rules(css):
            if ".byte-index" not in selector:
                continue
            column = re.search(r"nth-child\((\d)\)", selector)
            width = re.search(r"width:([0-9.]+)(%|rem)", body)
            if column and width:
                widths[int(column.group(1))] = (float(width.group(1)), width.group(2))
        self.assertEqual(widths.get(1, (None, None))[1], "rem", "地址列应当定宽（rem）")
        self.assertIn(2, widths, "名称列没有声明宽度")
        self.assertEqual(widths[2][1], "%", "名称列应当按百分比封顶")
        self.assertLessEqual(widths[2][0], 50.0, "名称列拿到 %s%%，说明列不可能比它宽" % (widths[2][0],))

        nowrap = [
            b for s, b in rules(css) if ".byte-index" in s and "nth-child(1)" in s and "white-space:nowrap" in b
        ]
        self.assertTrue(nowrap, "地址列没有声明 white-space: nowrap，短地址会折行")

    def test_narrow_viewport_still_hides_the_description_column(self):
        """AC5：≤40rem 仍隐藏说明列，规则不能被这次改动吃掉。"""
        css = read(STYLE_CSS)
        narrow = re.search(r"@media\s*\(max-width:\s*40rem\)\s*\{(.*?)\n\}", css, re.S)
        self.assertIsNotNone(narrow, "≤40rem 的媒体查询不见了")
        body = squeezed(narrow.group(1))
        self.assertIn(
            ".byte-indexth:nth-child(3),.byte-indextd:nth-child(3){display:none;}", body
        )

    def test_reasons_table_does_not_inherit_registry_nowrap(self):
        """「未收录的表」原因表不得复用清单类。

        table-registry 是给清单用的：第一列等宽字体、第二列不换行。
        原因表只有两列，第二列就是整句解释，继承 nowrap 就排成
        一行长句把表撑破；继承窄屏藏列规则则把解释整列藏掉。
        所以它自带两列声明，且第二列能换行。
        """
        match = re.search(r'<table class="([^"]*table-reasons-table[^"]*)"', read(TABLES_PAGE))
        self.assertIsNotNone(match, "收录页里没有原因表")
        self.assertNotIn(
            "table-registry",
            match.group(1).split(),
            "原因表又复用了清单类：会继承「第二列不换行」与窄屏藏列",
        )

        css = read(STYLE_CSS)
        cells = [
            b
            for sel, b in rules(css)
            if ".table-reasons-table" in sel and "nth-child(2)" in sel and "white-space:normal" in b
        ]
        self.assertTrue(cells, "原因表第二列没有声明可换行，整句解释会把表撑宽")

    def test_reasons_table_is_never_hidden(self):
        """原因表是两列表，第二列就是全部内容，任何宽度下都不得藏它。

        藏列规则是给清单写的（藏「章节」或「标题」），原因表不该被它们命中，
        也不应靠源码顺序反覆盖回来——那样只要调换两条规则的位置就会静默坏掉。
        """
        for selector, body in rules(read(STYLE_CSS)):
            if ".table-reasons-table" not in selector:
                continue
            self.assertNotIn(
                "display:none",
                body,
                "有规则把原因表藏了：%s { %s }" % (selector, body),
            )

    def test_built_tables_page_carries_the_reasons_table(self):
        """构建产物里原因表要带它自己的类名，CSS 才能命中它。"""
        html = read(TABLES_PAGE)
        self.assertIn('class="byte-table table-reasons-table"', html)
        self.assertIn('class="table-reasons"', html)


if __name__ == "__main__":
    unittest.main()
