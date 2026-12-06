"""#23：页脚文字对齐到内容列（内层容器 + 单一宽度源）。

根因不是「页脚少了 margin」，而是两处各自持有宽度的真相：`.page` 封顶
60rem 并居中，`.site-footer` 却是通栏 + 自己的左右内边距，于是视口越宽
错得越远。修法与断言都围着同一个不变量转：页脚文字的左边缘和正文列的左
边缘，必须由**同一个**宽度 token、**同一份**左右留白、**同一种**居中方式
算出来。三者少一样，两条竖线就会漂。

断言分三类：
  1. 结构 —— 每个页面的 footer 里只有一个 `.site-footer-inner`，所有 `<p>` 都在它里面；
  2. CSS 契约 —— `--column` 与 `--gutter` 各只有一处真相，页脚外层不持有左右内边距、
     也不封顶，所以底色仍然通栏；
  3. 算出的几何 —— 按盒模型用 CSS 里的取值算 1280 视口下两侧文字的 x，两者必须相等。

第三类是把「对齐」这件事算出来，而不是读代码相信它。票面验收第三条要的是
浏览器实测；本机沙箱里 Chromium 起不来（mojo 通道被拒），所以这里复算同一个
不变量——和 tests/test_skin.py 用 CSS 算 WCAG 对比度是同一种做法：只要两侧
真的同源，x 必然相等，与浏览器具体实现无关。反过来，谁只改单边留白、
或者给页脚外层加上 max-width，这里就会红。
"""

import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from artifacts import DIST, pages  # noqa: E402
from artifacts import footer  # noqa: E402
from support import declared, paddings, px, read, sides, STYLE_CSS, build  # noqa: E402

# 根字号：style.css 只给 body 定了 16px，html 上没写字号，所以 1rem = 16px。
REM = 16.0
# 票面实测用的视口宽度，以及「页脚文字应与 h1 同一条竖线」的期望值。
VIEWPORT = 1280
EXPECTED_TEXT_X = 180

INNER = re.compile(r'<div class="site-footer-inner">(.*?)</div>', re.S)


def text_left(max_width, padding):
    """居中盒子里文字左边缘的 x：左右各留一半空白，再加自己的内边距。

    只在 box-sizing: border-box 下成立——max-width 卡的是边框盒，内边距落在它
    里面。content-box 下同样的 max-width 会让盒子再向外长出一圈内边距，文字
    跟着漂。所以 test_layout_model_holds 单独钉住这条前提。"""
    gap = max(0.0, (VIEWPORT - max_width) / 2)
    return gap + padding


class FooterMarkupTest(unittest.TestCase):
    """AC2 的结构一半：每个页面的页脚都有一层内层容器，且它包住所有段落。"""

    @classmethod
    def setUpClass(cls):
        build()

    def test_every_page_has_exactly_one_footer_inner(self):
        for page in pages():
            source = page.read_text(encoding="utf-8")
            relative = page.relative_to(DIST).as_posix()
            body = footer(source)
            self.assertIsNotNone(body, "%s 没有 footer" % (relative,))
            self.assertEqual(
                body.count("site-footer-inner"), 1,
                "%s 的页脚内层容器应当恰好一个" % (relative,),
            )

    def test_footer_inner_wraps_every_paragraph(self):
        """页脚里只要有一个 <p> 留在内层外面，那一行就还是贴在视口左边。"""
        for page in pages():
            source = page.read_text(encoding="utf-8")
            relative = page.relative_to(DIST).as_posix()
            body = footer(source)
            self.assertIsNotNone(body, "%s 没有 footer" % (relative,))
            inner = INNER.search(body)
            self.assertIsNotNone(
                inner, "%s 的页脚没有 <div class=\"site-footer-inner\">" % (relative,),
            )
            self.assertGreater(
                body.count("<p"), 0, "%s 的页脚一个段落都没有" % (relative,),
            )
            self.assertEqual(
                body.count("<p"), inner.group(1).count("<p"),
                "%s 有段落跑到页脚内层容器外面去了" % (relative,),
            )


class FooterColumnContractTest(unittest.TestCase):
    """AC2 的样式表一半：宽度、左右留白、居中方式三者同源。"""

    @classmethod
    def setUpClass(cls):
        cls.css = read(STYLE_CSS)
        cls.tokens = declared(cls.css, ":root")
        cls.page = declared(cls.css, ".page")
        cls.inner = declared(cls.css, ".site-footer-inner")
        cls.outer = declared(cls.css, ".site-footer")

    def test_column_token_is_declared_once_in_root(self):
        """宽度只有一处真相：定义两遍就已经是两个真相了（皮肤块里也不许再写）。"""
        self.assertEqual(
            len(re.findall(r"--column\s*:", self.css)), 1,
            "--column 全文应当只声明一次",
        )
        self.assertEqual(self.tokens.get("--column"), "60rem", "--column 应当等于 60rem")

    def test_gutter_token_is_declared_once_in_root(self):
        """左右留白同理：正文和页脚各写一个 1.25rem，就是又一次「碰巧相等」。"""
        self.assertEqual(
            len(re.findall(r"--gutter\s*:", self.css)), 1,
            "--gutter 全文应当只声明一次",
        )
        self.assertEqual(self.tokens.get("--gutter"), "1.25rem", "--gutter 应当等于 1.25rem")

    def test_page_and_footer_inner_take_the_same_width_token(self):
        self.assertEqual(
            self.page.get("max-width"), "var(--column)",
            ".page 的 max-width 应当写成 var(--column)",
        )
        self.assertEqual(
            self.inner.get("max-width"), "var(--column)",
            ".site-footer-inner 的 max-width 应当写成 var(--column)",
        )

    def test_footer_outer_layer_holds_no_horizontal_padding(self):
        """页脚外层一旦留左右内边距，内层就被再内缩一次，两条竖线又错开。"""
        edges = paddings(self.outer, self.tokens)
        self.assertEqual(
            (edges["left"][1], edges["right"][1]), (0.0, 0.0),
            "页脚外层不该有左右内边距：内层会被再内缩一次，两条竖线又错开",
        )

    def test_footer_outer_layer_is_not_capped(self):
        """外层一封顶，页脚底色就不再通栏——AC3 的后半句就是这么丢的。

        文字 x 由内层决定，外层封不封顶它都不变，所以只钉几何抓不到这一条。"""
        self.assertNotIn("max-width", self.outer, "页脚外层不该有 max-width")
        margin = self.outer.get("margin", "")
        self.assertNotIn("auto", margin, "页脚外层不该居中：底色要横贯视口")

    def test_footer_inner_matches_the_page_gutter(self):
        """同宽还不够：左右留白也得取自同一个 token，而不是两处都写 1.25rem。"""
        page_edges = paddings(self.page, self.tokens)
        inner_edges = paddings(self.inner, self.tokens)
        self.assertEqual(
            inner_edges["left"], page_edges["left"],
            "两边的左留白应当同源（都取 --gutter）",
        )
        self.assertEqual(
            inner_edges["right"], page_edges["right"],
            "两边的右留白应当同源（都取 --gutter）",
        )
        self.assertEqual(
            page_edges["left"][0], "--gutter", "正文列的左右留白应当取自 --gutter",
        )

    def test_footer_inner_is_centred_like_the_page(self):
        """居中方式也得同源：上下贴齐（0）、左右各 auto，和 .page 一个写法。"""
        top, right, bottom, left = sides(self.inner.get("margin", ""))
        self.assertEqual((top, bottom), ("0", "0"), "页脚内层上下不该有外边距")
        self.assertEqual((left, right), ("auto", "auto"), "页脚内层应当以 auto 居中")

    def test_layout_model_holds(self):
        """下面那条几何断言按 border-box 算；模型的前提本身也得钉住，否则会假绿。"""
        universal = declared(self.css, "*")
        self.assertEqual(
            universal.get("box-sizing"), "border-box",
            "缺了 * { box-sizing: border-box }，那条几何断言的算式就不成立了",
        )

    def test_both_text_edges_land_on_the_same_x(self):
        """AC3 在样式表层面能算出来的部分：1280 视口下两侧文字的 x 必须相等。

        期望值 180 = (1280 - 960) / 2 + 20，与票面实测一致；这里是从 token 复算的，
        所以它测的不是「某个数字被抄进测试」，而是两条规则是否真的同源。"""
        column = px(self.tokens["--column"], REM)
        page_gutter = paddings(self.page, self.tokens)["left"][1]
        footer_gutter = paddings(self.inner, self.tokens)["left"][1]
        content_x = text_left(column, page_gutter)
        footer_x = text_left(column, footer_gutter)
        self.assertEqual(
            footer_x, content_x,
            "1280 视口下页脚文字 x=%s，正文列 x=%s，两条竖线没有对齐" % (footer_x, content_x),
        )
        self.assertEqual(content_x, EXPECTED_TEXT_X, "正文列左边缘与票面实测值不符")


if __name__ == "__main__":
    unittest.main()
