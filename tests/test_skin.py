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

from artifacts import DIST, node  # noqa: E402
from support import build  # noqa: E402

STYLE_CSS = ROOT / "site" / "style.css"
SKIN_PROBE = ROOT / "tests" / "fixtures" / "skin-probe.js"

# 样式表里的四块 token 声明：默认皮肤没有属性，所以它那块的选择器是 :root。
# 这组名字（default）和页面按钮上的取值（e）不是一回事，故意分开写：
# 拿一组名字当两种含义用，看的人得先猜这里指的是哪一层。
TOKEN_SKINS = ("default", "b", "j", "m")
# 页头按钮 data-skin-set 的四个取值，与 tools/build.py 的 SKINS 同序同值。
PAGE_SKINS = ("e", "b", "j", "m")
# 每套皮肤必须自己决定的 token：颜色与形状。字体与投影允许继承默认值——
# 一套皮肤主张「就用默认字体」是个合法决定，没必要把默认值抄一遍占三行。
REQUIRED = {
    "--ink", "--muted", "--line", "--accent", "--bg", "--bg-muted",
    "--radius", "--radius-sm",
}


def read(path):
    return Path(path).read_text(encoding="utf-8")


def skin(scenario):
    """跑 node 侧的皮肤行为桩：规则在 site/skin.js 里，桩只提供最小 DOM。"""
    return node(SKIN_PROBE, scenario)


def squeezed(css):
    return re.sub(r"\s+", "", re.sub(r"/\*.*?\*/", "", css, flags=re.S))


def narrow_block():
    """≤40rem 那段媒体查询的原文（去注释、保留空白，便于逐条读规则）。"""
    css = read(STYLE_CSS)
    match = re.search(r"@media\s*\(max-width:\s*40rem\)\s*\{(.*?)\n\}", css, re.S)
    if not match:
        raise AssertionError("≤40rem 的媒体查询不见了")
    return re.sub(r"/\*.*?\*/", "", match.group(1), flags=re.S)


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
        self.assertEqual(set(self.tokens), set(TOKEN_SKINS), "皮肤块与预期不符")
        for name in TOKEN_SKINS:
            missing = REQUIRED - set(self.tokens[name])
            self.assertFalse(missing, "皮肤 %s 缺 token：%s" % (name, sorted(missing)))

    def test_inherited_tokens_fall_back_to_the_default_skin(self):
        """没覆盖的 token 从 :root 继承，且继承得到的是个值、不是空的。"""
        for name in TOKEN_SKINS:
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
        for name in TOKEN_SKINS:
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
        for name in TOKEN_SKINS:
            with self.subTest(skin=name):
                table = resolved(self.tokens, name)
                ratio = contrast(table["--ink"], table["--bg"])
                self.assertGreaterEqual(ratio, 4.5, "%s 的正文对背景只有 %.2f:1" % (name, ratio))

    def test_muted_text_is_readable_on_every_skin(self):
        for name in TOKEN_SKINS:
            with self.subTest(skin=name):
                table = resolved(self.tokens, name)
                ratio = contrast(table["--muted"], table["--bg"])
                self.assertGreaterEqual(ratio, 4.5, "%s 的次要文字对背景只有 %.2f:1" % (name, ratio))

    def test_links_are_readable_on_every_skin(self):
        """链接就是 --accent：它必须在每一层底面都还读得出来。

        --bg-muted 是页眉页脚、字段卡片底、<details> 摘要条这些地方的底色，
        链接与弱化文字同样长在上面；只按 --bg 校一次，B 那套就会剩下
        4.22:1 的一处——它比 --bg 深，光看正文背景永远发现不了。"""
        for name in TOKEN_SKINS:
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
        for name in TOKEN_SKINS:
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
        self.assertIn(
            '.skin-menubutton[aria-pressed="true"]{background:var(--accent);color:var(--bg)', structure,
            "皮肤选中态不再用 --bg 压在 --accent 上，对比度断言的前提变了",
        )
        for name in TOKEN_SKINS:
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


class SkinSwitchTest(unittest.TestCase):
    """切换器本身：每页都有、四套都可选、默认态是「没有属性」。"""

    @classmethod
    def setUpClass(cls):
        build()

    def test_every_page_offers_the_four_skins(self):
        """页头按钮要出现在每一页：只做首页就等于把皮肤锁在入口上。"""
        for path in sorted(DIST.rglob("*.html")):
            html = path.read_text(encoding="utf-8")
            values = [
                value
                for value in re.findall(r'data-skin-set="([^"]+)"', html)
            ]
            self.assertEqual(
                sorted(values), sorted(PAGE_SKINS),
                "%s 的皮肤按钮与四套皮肤对不上" % (path.relative_to(DIST).as_posix(),),
            )

    def test_every_page_loads_skin_js_before_the_first_paint(self):
        """脚本必须是同源同级文件、且同步放在 head：异步会先闪一下默认配色。"""
        for path in sorted(DIST.rglob("*.html")):
            html = path.read_text(encoding="utf-8")
            href = re.search(r'<script src="([^"]*skin\.js)"></script>', html)
            self.assertIsNotNone(
                href, "%s: 页面没有引用 skin.js" % (path.relative_to(DIST).as_posix(),)
            )
            target = (path.parent / href.group(1)).resolve()
            self.assertTrue(target.is_file(), "skin.js 相对路径解析不到：%s" % (target,))
            self.assertEqual(target, (DIST / "skin.js").resolve())
            head = html.split("</head>", 1)[0]
            self.assertIn("skin.js", head, "skin.js 不在 head 里，首屏会先闪默认皮肤")

    def test_default_skin_is_the_absence_of_an_attribute(self):
        """默认皮肤 E 由 :root 定义，所以产物根元素上不该出现 data-skin。"""
        for path in sorted(DIST.rglob("*.html")):
            html = path.read_text(encoding="utf-8")
            root = re.search(r"<html[^>]*>", html)
            self.assertIsNotNone(root, "%s 没有根元素" % (path.name,))
            self.assertNotIn(
                "data-skin", root.group(0),
                "%s 的根元素带了 data-skin：默认皮肤必须是没有属性" % (path.name,),
            )

    def test_the_skin_switch_is_a_dropdown_that_starts_closed(self):
        """四态收进 <details>：收起时页头只多一个触发条，四项不占版面。"""
        for path in sorted(DIST.rglob("*.html")):
            html = path.read_text(encoding="utf-8")
            self.assertRegex(
                html, r'<details class="skin-switch">',
                "%s: 皮肤切换器不再是 <details> 下拉" % (path.name,),
            )
            self.assertNotIn(
                "<details class=\"skin-switch\" open", html,
                "%s: 下拉默认就是打开的，页头会被四项一直占着" % (path.name,),
            )
            summary = re.search(r"<summary[^>]*>(.*?)</summary>", html, re.S)
            self.assertIsNotNone(summary, "%s: 下拉没有触发条" % (path.name,))
            self.assertIn("skin-dot", summary.group(1), "%s: 触发条上没有随皮肤变色的圆点" % (path.name,))
            self.assertIn('aria-label="Skin / 皮肤"', summary.group(0), "%s: 触发条没有可及名" % (path.name,))
            menu = re.search(r'<div class="skin-menu">(.*?)</div>', html, re.S)
            self.assertIsNotNone(menu, "%s: 下拉里没有菜单容器" % (path.name,))
            self.assertEqual(
                len(re.findall(r"data-skin-set=", menu.group(1))), 4,
                "%s: 菜单里不是四项" % (path.name,),
            )

    def test_the_menu_opens_inward_so_it_cannot_leave_the_page(self):
        """菜单绝对定位，必须向内展开：对齐触发条的右边缘，才可能不出屏。

        这是「窄屏不横滚」那条验收的机制。真正会不会越界取决于宽度，只能量；
        但量出来成立的前提是这两条声明——锚点 relative、菜单 right:0。
        320px 宽实测：触发条右边缘 300，菜单左边落在 172，没出屏。
        """
        css = squeezed(read(STYLE_CSS))
        self.assertIn(".skin-switch{position:relative", css, "下拉没有相对定位锚点，菜单会去贴最近的祖先")
        self.assertIn(".skin-menu{position:absolute", css, "菜单不在流里，会顶开页头")
        self.assertIn("right:0", css.split(".skin-menu{", 1)[1].split("}", 1)[0], "菜单没有向内对齐右边缘")
        self.assertNotIn("left:0", css.split(".skin-menu{", 1)[1].split("}", 1)[0], "菜单向左展开可能顶出屏外")

    def test_narrow_header_lets_the_controls_take_their_own_line(self):
        """语言两态加皮肤触发条，和面包屑挤一行会把两边都压扁；窄屏要整组换行。

        「独占一行」在 flex 里只有一种写法：basis 取满一行（100%），且允许
        伸缩。只写 flex-wrap 不够——换行是让不开时的结果，不是一条断言。
        """
        block = narrow_block()
        rule = re.search(r"\.header-controls\s*\{([^}]*)\}", block)
        self.assertIsNotNone(rule, "窄屏没有给页头控件任何规则，切换器仍与面包屑挤一行")
        body = rule.group(1)
        self.assertRegex(body, r"flex:\s*1\s+1\s+100%", "窄屏没有给页头控件整组一行")

    def test_the_skin_switch_sits_beside_the_language_switch(self):
        """两个切换器要并排在同一组里；分到页头两端就成了两件不相干的事。"""
        for path in sorted(DIST.rglob("*.html")):
            html = path.read_text(encoding="utf-8")
            header = html.split('<header class="site-header">', 1)
            self.assertEqual(len(header), 2, "%s 没有页头" % (path.name,))
            body = header[1].split("</header>", 1)[0]
            self.assertEqual(
                body.count('class="header-controls"'), 1,
                "%s 的页头控件组不是唯一的一处" % (path.name,),
            )
            start = body.index('class="header-controls"')
            lang_at = body.index("lang-switch")
            skin_at = body.index("skin-switch")
            # 两个切换器都要在控件组之后，也就是都在那一个 div 里；顺序语言在前、
            # 皮肤在后，与页头从左到右的读法一致。
            self.assertGreater(lang_at, start, "%s: 语言切换不在控件组里" % (path.name,))
            self.assertGreater(skin_at, lang_at, "%s: 皮肤切换没有紧跟在语言切换后面" % (path.name,))


class SkinSwitchingBehaviourTest(unittest.TestCase):
    """AC：选择记在 localStorage，刷新后保持，脏值回默认 E，切回 E 摘属性。"""

    @classmethod
    def setUpClass(cls):
        build()

    def test_first_visit_uses_the_default_skin_and_stores_nothing(self):
        state = skin("fresh")
        self.assertIsNone(state["skin"], "默认皮肤是「没有属性」，不是 data-skin=\"e\"")
        self.assertIsNone(state["stored"], "首次访问不该写入任何选择")
        self.assertEqual(
            state["pressed"], ["true", "false", "false", "false"],
            "默认状态下只有 E 那个按钮该是按下态",
        )

    def test_a_remembered_choice_survives_a_reload(self):
        """刷新后仍然是上次那套：这正是这条改动的由来（原来要改模板再重建）。"""
        state = skin("remembered-j")
        self.assertEqual(state["skin"], "j")
        self.assertEqual(state["pressed"], ["false", "false", "true", "false"])

    def test_a_corrupt_stored_value_falls_back_to_the_default_skin(self):
        state = skin("corrupt")
        self.assertIsNone(state["skin"], "存了读不懂的值应该回默认皮肤")

    def test_switching_writes_one_attribute_and_the_choice(self):
        state = skin("switch-m")
        self.assertEqual(state["skin"], "m")
        self.assertEqual(state["stored"], "m", "选择没记进 spec-atlas.skin")
        self.assertEqual(
            state["attributeKeys"], ["data-lang", "data-skin", "lang"],
            "切换动了根元素上别的属性：换肤只该加这一个",
        )

    def test_switching_back_to_the_default_removes_the_attribute(self):
        state = skin("switch-back-e")
        self.assertIsNone(state["skin"], "切回 E 必须摘掉属性，写成 data-skin=\"e\" 会顶掉 :root")
        self.assertEqual(state["stored"], "e")
        self.assertEqual(
            state["attributeKeys"], ["data-lang", "lang"],
            "切回默认皮肤后根元素的属性没回到原样",
        )

    def test_picking_a_skin_closes_the_menu_and_gives_the_focus_back(self):
        """选完要收起菜单，并把焦点交回触发条。

        菜单收起时按钮跟着消失，焦点若还停在那颗按钮上，键盘读者的焦点会
        掉回 body——下一次按 Tab 得从头数一遍。收起菜单和交回焦点是同一件事，
        只做前一半等于把剩下的一半留给读者自己找。
        """
        state = skin("switch-m")
        self.assertFalse(state["menuOpen"], "选完菜单还开着，会盖住正文")
        self.assertEqual(
            state["focusReturns"], 1,
            "焦点没有回到触发条：菜单收起后键盘阅读的落点丢了",
        )

    def test_denied_storage_keeps_the_choice_for_this_page(self):
        state = skin("storage-denied")
        self.assertEqual(state["skin"], "m", "写不进 localStorage 也要当次生效")

    def test_blocked_storage_falls_back_to_the_default_skin(self):
        """连 window.localStorage 这个属性都读不到（Safari 隐私模式）：不该炸，回默认 E。

        notice.js 守的正是同一条：有些浏览器在取属性这一步就抛，而不是等到
        调 getItem 才抛。守 getItem 挡不住它，脚本会直接从第一行崩掉——
        崩在 head 里，连页头都不会出现。
        """
        state = skin("storage-blocked")
        self.assertIsNone(state["skin"])
        self.assertEqual(
            state["attributeKeys"], ["data-lang", "lang"],
            "存储被禁时根元素的属性被改坏了",
        )
        self.assertEqual(
            state["pressed"], ["true", "false", "false", "false"],
            "存储被禁时控件状态没标回默认皮肤",
        )

    def test_a_choice_still_applies_when_the_storage_property_itself_throws(self):
        """同上去点 M：存不下来也要当次生效，页面不能因为禁写就失灵。"""
        state = skin("switch-when-blocked")
        self.assertEqual(state["skin"], "m")
        self.assertIsNone(state["stored"], "存储被禁时不该凭空多出一条记录")
        self.assertEqual(state["pressed"], ["false", "false", "false", "true"])


if __name__ == "__main__":
    unittest.main()
