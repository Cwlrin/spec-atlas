"""#10：皮肤以 token 落地，窄屏仍可读，正文对比度过线。

断言分四类，对着票面的四条验收条件：
  1. 换肤不改结构 —— 全套皮肤只覆盖 :root 一层 token，不碰布局选择器；
  2. 结构规则只用 token —— 皮肤色不许再写死在别处；
  3. 对比度 —— 从 style.css 里读出各皮肤的取值算 WCAG 对比度；
  4. 窄屏可读 —— 窄屏规则仍保留隐藏说明列与不溢出的前提。

对比度是算出来的，不是量出来的：色值全在 CSS 里，算比用浏览器量更稳，
也不依赖字体渲染。
"""

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from support import build  # noqa: E402

STYLE_CSS = ROOT / "site" / "style.css"
DIST = ROOT / "dist"

SKINS = ("default", "b", "j", "m")
# 每套皮肤必须自己决定的 token：颜色与形状。字体与投影允许继承默认值——
# 一套皮肤主张「就用默认字体」是个合法决定，没必要把默认值抄一遍占三行。
REQUIRED = {
    "--ink", "--muted", "--line", "--accent", "--bg", "--bg-muted",
    "--radius", "--radius-sm",
}


def read(path):
    return Path(path).read_text(encoding="utf-8")


def squeezed(css):
    return re.sub(r"\s+", "", re.sub(r"/\*.*?\*/", "", css, flags=re.S))


def blocks(css):
    """产出 (选择器, 规则体)，含 @media 内层。"""
    return re.findall(r"([^{}]+)\{([^{}]*)\}", squeezed(css))


def strip_token_blocks(css):
    """去掉 :root 与 [data-skin] 两层的整块声明，只留结构规则。"""
    return re.sub(r'(:root|\[data-skin="[a-z]+"\])\{[^{}]*\}', "", squeezed(css))


def root_tokens(css):
    """(:root 或 [data-skin=...], {token: 值})。"""
    out = {}
    for selector, body in blocks(css):
        if selector == ":root":
            key = "default"
        else:
            match = re.fullmatch(r'\[data-skin="([a-z]+)"\]', selector)
            if not match:
                continue
            key = match.group(1)
        out[key] = dict(re.findall(r"(--[a-z-]+):([^;]+)", body))
    return out


def resolved(tokens, skin):
    """皮肤实际生效的 token：没覆盖的从 :root 继承——这正是 CSS 的规则。"""
    merged = dict(tokens["default"])
    merged.update(tokens.get(skin, {}))
    return merged


def luminance(hex_color):
    raw = hex_color.lstrip("#")
    if len(raw) == 3:
        raw = "".join(ch * 2 for ch in raw)
    channels = []
    for i in (0, 2, 4):
        value = int(raw[i : i + 2], 16) / 255
        channels.append(value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast(one, two):
    a, b = luminance(one), luminance(two)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


class SkinTokenTest(unittest.TestCase):
    """AC1 皮肤以 token 形式定义，换肤不改结构。输入只有 site/style.css，不构建。"""

    @classmethod
    def setUpClass(cls):
        cls.css = read(STYLE_CSS)
        cls.tokens = root_tokens(cls.css)

    def test_every_skin_covers_the_tokens_that_make_it_itself(self):
        """四套皮肤都必须自己决定颜色与圆角：漏一个就会在换肤时留着上一套的配色。"""
        self.assertEqual(set(self.tokens), set(SKINS), "皮肤块与预期不符")
        for name in SKINS:
            missing = REQUIRED - set(self.tokens[name])
            self.assertFalse(missing, "皮肤 %s 缺 token：%s" % (name, sorted(missing)))

    def test_inherited_tokens_fall_back_to_the_default_skin(self):
        """没覆盖的 token 从 :root 继承，且继承得到的是个值、不是空的。"""
        for name in SKINS:
            for token, value in resolved(self.tokens, name).items():
                self.assertTrue(value.strip(), "皮肤 %s 的 %s 是空值" % (name, token))

    def test_skin_override_selectors_never_touch_structure(self):
        """皮肤块的选择器只能是 :root 或 [data-skin="x"]：带元素或类名就说明
        换肤改了结构，而那正是这条验收条件禁止的。"""
        for selector, _ in blocks(self.css):
            if not selector.startswith("[data-skin="):
                continue
            self.assertRegex(
                selector, r'^\[data-skin="[a-z]+"\]$',
                "皮肤选择器带上了结构：%r" % (selector,),
            )

    def test_structure_never_hardcodes_a_skin_colour(self):
        """结构规则只用 token，不写死皮肤色：写死一处，换肤就漏一处。

        这一步只证明「没有哪个皮肤的 token 取值被抄进结构」。它管不到
        结构里新写一个谁都没定义为 token 的颜色（比如从别处抄来的 #fff），
        那由下面 test_structure_has_no_colour_literals 兜住。"""
        structure = strip_token_blocks(self.css).lower()
        for name in SKINS:
            for token, value in self.tokens[name].items():
                if not re.fullmatch(r"#[0-9a-fA-F]{3,6}", value.strip()):
                    continue
                self.assertNotIn(
                    value.strip().lower(), structure,
                    "%s（皮肤 %s）写死在结构里，换肤会漏掉那一处" % (value, name),
                )

    def test_structure_has_no_colour_literals(self):
        """结构里一个颜色字面量都不许有，无论它是不是某个皮肤的取值。

        上面的断言是拿 token 取值去结构里比对，只能抓到「抄了现有皮肤色」；
        结构里新写一个没人定义为 token 的颜色（历史遗留的 color: #fff）它抓不到，
        而那一处换肤时同样不会跟着变。颜色只有 token 块能写。"""
        structure = strip_token_blocks(self.css)
        literals = re.findall(r"#[0-9a-fA-F]{3,8}\b|(?:rgba?|hsla?)\(", structure)
        self.assertEqual(literals, [], "结构里写死了颜色：%s" % (literals,))

    def test_every_token_is_consumed_by_some_rule(self):
        """token 只在有人 var() 它的时候才是活契约。

        定义了没人读的变量，和写死的颜色是同一类问题：它看起来可换，
        实际换不换都没效果，还会让下一个改皮肤的人以为那是可调的旋钮。"""
        structure = strip_token_blocks(self.css)
        for token in resolved(self.tokens, "default"):
            self.assertIn(
                "var(%s)" % (token,), structure,
                "%s 定义了却没有一条结构规则用它" % (token,),
            )


class SkinContrastTest(unittest.TestCase):
    """AC4 正文对比度达到可读标准（WCAG AA：正文 4.5:1）。输入只有 site/style.css，不构建。"""

    @classmethod
    def setUpClass(cls):
        cls.tokens = root_tokens(read(STYLE_CSS))

    def test_body_text_is_readable_on_every_skin(self):
        for name in SKINS:
            with self.subTest(skin=name):
                table = resolved(self.tokens, name)
                ratio = contrast(table["--ink"], table["--bg"])
                self.assertGreaterEqual(ratio, 4.5, "%s 的正文对背景只有 %.2f:1" % (name, ratio))

    def test_muted_text_is_readable_on_every_skin(self):
        for name in SKINS:
            with self.subTest(skin=name):
                table = resolved(self.tokens, name)
                ratio = contrast(table["--muted"], table["--bg"])
                self.assertGreaterEqual(ratio, 4.5, "%s 的次要文字对背景只有 %.2f:1" % (name, ratio))

    def test_links_are_readable_on_every_skin(self):
        """链接就是 --accent：它必须在每一层底面都还读得出来。

        --bg-muted 是页眉页脚、字段卡片底、<details> 摘要条这些地方的底色，
        链接与弱化文字同样长在上面；只按 --bg 校一次，B 那套就会剩下
        4.22:1 的一处——它比 --bg 深，光看正文背景永远发现不了。"""
        for name in SKINS:
            with self.subTest(skin=name):
                table = resolved(self.tokens, name)
                for surface in ("--bg", "--bg-muted"):
                    ratio = contrast(table["--accent"], table[surface])
                    self.assertGreaterEqual(
                        ratio, 4.5,
                        "%s 的链接对 %s 只有 %.2f:1" % (name, surface, ratio),
                    )


    def test_line_separators_are_visible_on_every_skin(self):
        """--line 画的是行线、表框、卡片边——1px 的浅色细线。

        它不是文字，不受 WCAG 4.5:1 约束（那条只管正文），但也不能低到看不见：
        B 原先的 #fff0f6 与 --bg-muted（#fff0f6）是同一个颜色：页眉页脚、卡片底、
        <details> 摘要条上的边框直接消失，两层面之间没有任何分界。下限取 1.1:1——
        E 原本的 1.11:1 就是这套站点的既有观感，再低才叫「配了颜色但等于没配」。"""
        for name in SKINS:
            with self.subTest(skin=name):
                table = resolved(self.tokens, name)
                for surface in ("--bg", "--bg-muted"):
                    ratio = contrast(table["--line"], table[surface])
                    self.assertGreaterEqual(
                        ratio, 1.1,
                        "%s 的行线对 %s 只有 %.2f:1，看起来就像没有行线" % (name, surface, ratio),
                    )

    def test_accent_background_keeps_its_text_readable(self):
        """反过来的那一面：语言切换的选中态是 background: var(--accent) +
        color: var(--bg)。只校 --accent 对 --bg 的比值不够说明这件事——
        它成立的前提正是这两条声明用的是同一对 token，这条断言把这个前提钉住。"""
        structure = squeezed(read(STYLE_CSS))
        self.assertIn(
            '.lang-switchbutton[aria-pressed="true"]{background:var(--accent);color:var(--bg)', structure,
            "语言切换选中态不再用 --bg 压在 --accent 上，对比度断言的前提变了",
        )
        for name in SKINS:
            with self.subTest(skin=name):
                table = resolved(self.tokens, name)
                ratio = contrast(table["--bg"], table["--accent"])
                self.assertGreaterEqual(ratio, 4.5, "%s 的强调色底上文字只有 %.2f:1" % (name, ratio))


class NarrowViewportTest(unittest.TestCase):
    """AC2/AC3 窄屏能读，且不出现横向溢出导致的截断。"""

    @classmethod
    def setUpClass(cls):
        build()
        cls.css = read(STYLE_CSS)

    def test_narrow_rules_keep_the_page_from_scrolling_sideways(self):
        """窄屏靠「藏一列 + 表格自己滚」解决，不靠整页横向滚动。"""
        narrow = re.search(r"@media\s*\(max-width:\s*40rem\)\s*\{(.*?)\n\}", self.css, re.S)
        self.assertIsNotNone(narrow, "≤40rem 的媒体查询不见了")
        body = squeezed(narrow.group(1))
        self.assertIn("display:none", body, "窄屏没有隐藏任何列")
        self.assertIn("table-layout:fixed", squeezed(self.css), "表格不是 fixed 布局，窄屏仍会被内容撑破")
        # 窄屏必须把表页那张表的 min-width 放回 auto：桌面靠 36rem 撑出横滚，
        # 窄屏若留着它，滚动的就是整页，正是这条验收条件禁止的那种截断。
        # 窄屏取消的是桌面那条 36rem。桌面那条本身也得在，否则「取消」无从谈起：
        # 删掉 36rem 之后窄屏断言照样通过，而宽表在桌面上会挤成一团。
        wide = squeezed(self.css)
        self.assertIn(
            ".table-section>.table-detail{min-width:36rem;}", wide,
            "桌面没有给表页设 min-width，宽表不再在自己的容器里横滚",
        )
        self.assertIn(".table-section>.table-detail{min-width:0", body, "窄屏没有取消表格的 min-width")
        self.assertIn("white-space:normal", body, "窄屏的表页单元格仍不折行")

    def test_sideways_scrolling_is_confined_to_the_table(self):
        """宽表允许横滚，但滚动容器必须是表格自己，不能把整页拽出去。"""
        body = squeezed(self.css)
        self.assertIn(".table-section{overflow-x:auto", body, "表格没有自己的横向滚动容器")

    def test_built_pages_carry_the_skin_tokens(self):
        """token 要真的进到产物里：样式表是外链，复制失败就没有皮肤。"""
        self.assertTrue((DIST / "style.css").is_file(), "dist 里没有 style.css")
        built = read(DIST / "style.css")
        self.assertIn("--radius", built, "产物样式表里没有皮肤 token")
        self.assertIn('[data-skin="j"]', built, "产物样式表里没有备选皮肤")


if __name__ == "__main__":
    unittest.main()
