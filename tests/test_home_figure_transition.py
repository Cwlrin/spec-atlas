"""#31：概览页撤图，换过渡小节（接缝仍是 tools/build.py 的产物）。

图 4-1 已经在 #29 搬进 A2h 索引页，概览页原位只留一个小节：
- 原小节标题仍在，标题下是两行小结 + 一个去 A2h 页看图的入口 + 一句图注短话；
- 两行小结在同一条键里（键内换行分隔，不拆成两个键），中英成对；
- 首页不再有任何图容器，也不再出现只属于图内的标签；
- 入口链接落到 A2h 索引页唯一的图折叠块上；仅有 A0h 时保留映射入口，不留看图链接。

换行怎么变成看得见的两行是样式的事：断言落在「样式里有这条规则、且该段用了它」
这类可判定的性质上，不量像素。
"""

import json
import re
import shutil
import sys
import unittest
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))

from artifacts import (  # noqa: E402
    A0_INDEX,
    A2_INDEX,
    HOME,
    ROOT,
    TagCollector,
    bilingual_nodes,
    build,
    normalized,
)
from support import clean  # noqa: E402

COPY_FILE = ROOT / "site" / "i18n.json"
STYLE_CSS = ROOT / "site" / "style.css"

BRIEF = re.compile(r'<p class="figure-brief">(.*?)</p>', re.S)
NOTE = re.compile(r'<p class="figure-note">(.*?)</p>', re.S)
ENTRY = re.compile(
    r'<p class="figure-entry"><a href="([^"]+#[^"]+)">(.*?)</a></p>',
    re.S,
)
TITLE = re.compile(r'<h2 class="section-title">(.*?)</h2>', re.S)
SECTION = re.compile(r'<section class="figure-transition".*?</section>', re.S)

# 图内标签的取样：都是「只有图在场时才会出现」的字符串。
# 刻意不收「页选择」——它既是图里的分区标签，也是概览页正文的术语，
# 拿它当判据会把正确的正文判成残留。
FIGURE_LABELS = (
    "基本与扩展标识字段，96 字节",
    "保留（SFF-8079），128 字节",
    "告警/警告阈值（含可选），56 字节",
    "校准常数或附加增强特性，36 字节",
    "诊断、控制与标志，24 字节",
    "用户可写 EEPROM，120 字节",
    "字节 131 是接收判决阈值",
    "页 00h/01h",
    "页 02h",
    "页 03h-7Fh",
    "页 80h-FFh",
)


A0_ONLY_DATA = ROOT / "tests" / "fixtures" / "probe-data"
A0_ONLY_DIST = ROOT / "dist-probe-home-no-a2"


def read(path):
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def start_tags(source):
    collector = TagCollector()
    collector.feed(source)
    collector.close()
    return collector.tags


class HomeFigureTransitionTest(unittest.TestCase):
    """AC1-AC3、AC5：概览页没有图，原小节标题与过渡内容都在。"""

    @classmethod
    def setUpClass(cls):
        build()
        cls.home = read(HOME)

    def test_overview_has_no_figure_container(self):
        """AC1：首页不含图容器，也不留空壳（#29 已经把图送走）。

        判据是容器标记本身，不是字符串 bus-map：入口 href 里的
        #bus-map-fold 是锚名，指向 A2h 页里的折叠块，不是首页的容器。
        """
        for banned in ("<figure", 'class="bus-map', "{{figure:raw}}"):
            self.assertNotIn(banned, self.home, "概览页仍有图容器：%r" % (banned,))

    def test_overview_keeps_the_original_section_title(self):
        """AC2：原小节标题还在原位（概念卡之后、托盘小节之前）。"""
        heads = [normalized(part) for part in TITLE.findall(self.home)]
        titled = [head for head in heads if "图 4-1" in head]
        self.assertEqual(len(titled), 1, "概览页没有「图 4-1」小节标题：%r" % (heads,))
        marker = self.home.find(titled[0])
        cards = self.home.find('class="card-grid"')
        tray = self.home.find('<section class="tray"')
        self.assertGreaterEqual(cards, 0, "首页没有概念卡")
        self.assertGreaterEqual(tray, 0, "首页没有托盘")
        self.assertLess(cards, marker, "过渡小节跑到概念卡前面去了")
        self.assertLess(marker, tray, "过渡小节没有留在托盘之前")

    def test_overview_keeps_no_figure_labels(self):
        """AC3：图走了，只属于图内的标签也不该留在概览页。"""
        text = normalized(self.home)
        for label in FIGURE_LABELS:
            self.assertNotIn(
                normalized(label),
                text,
                "概览页仍含图内标签：%r" % (label,),
            )

    def test_section_lists_two_line_brief_note_and_the_way_in(self):
        """AC2：标题下有两行小结、图注短话与去 A2h 页看图的入口，且顺序如此。"""
        brief = BRIEF.search(self.home)
        self.assertIsNotNone(brief, "概览页没有两行小结")
        self.assertTrue(normalized(brief.group(1)).strip(), "小结是空的")
        note = NOTE.search(self.home)
        self.assertIsNotNone(note, "概览页没有图注短话")
        self.assertIn("127", normalized(note.group(1)), "图注短话没有说收录范围")
        entry = ENTRY.search(self.home)
        self.assertIsNotNone(entry, "概览页没有去 A2h 页看图的入口")
        self.assertLess(brief.start(), note.start(), "小结与图注的先后不对")
        self.assertLess(note.start(), entry.start(), "入口没有摆在小结之后")

    def test_brief_is_one_key_with_a_newline_between_its_two_lines(self):
        """AC5：两行在同一条键里（换行分隔），中英成对，没有拆成两个键。"""
        brief = BRIEF.search(self.home)
        self.assertIsNotNone(brief, "概览页没有两行小结")
        nodes = bilingual_nodes(brief.group(1))
        self.assertEqual(len(nodes), 1, "两行小结不是一条键渲染出的一个双语节点")
        brief_copy = json.loads(COPY_FILE.read_text(encoding="utf-8"))["a2.figure.brief"]
        for lang, rendered in zip(("zh", "en"), nodes[0]):
            with self.subTest(lang=lang):
                lines = brief_copy[lang].split("\n")
                self.assertEqual(len(lines), 2, "小结必须用一个换行分成两行")
                self.assertTrue(all(line.strip() for line in lines), "小结不能有空行")
                self.assertEqual(rendered, brief_copy[lang], "首页小结与 a2.figure.brief 不符")

    def test_brief_takes_its_line_breaks_from_the_stylesheet(self):
        """换行要真的看得见：样式里有一条规则，且小结这段用了它。"""
        self.assertIn('class="figure-brief"', self.home, "小结段没有可挂钩的类名")
        css = clean(read(STYLE_CSS))
        rule = re.search(r"\.figure-brief\s*\{([^}]*)\}", css, re.S)
        self.assertIsNotNone(rule, "样式里没有 .figure-brief")
        self.assertRegex(
            re.sub(r"\s+", "", rule.group(1)),
            r"white-space:pre-line",
            "小结段没有保留键内换行的样式声明",
        )

    def test_the_way_in_lands_on_a_real_anchor(self):
        """入口指向 A2h 索引页里真实存在的折叠块 id：点进去不是死链。"""
        entry = ENTRY.search(self.home)
        self.assertIsNotNone(entry, "概览页没有去 A2h 页看图的入口")
        href, inner = entry.group(1), entry.group(2)
        self.assertFalse(href.startswith("/"), "站点根的页面不该用绝对路径：%r" % (href,))
        path, _, anchor = href.partition("#")
        self.assertTrue(anchor, "入口没有锚点：点进去落不到图上")
        target = (HOME.parent / path).resolve()
        self.assertEqual(target, A2_INDEX.resolve(), "入口没有指向 A2h 索引页：%r" % (href,))
        tags = start_tags(read(A2_INDEX))
        folds = [
            attrs for tag, attrs in tags
            if tag == "details" and "bus-map-fold" in attrs.get("class", "").split()
        ]
        self.assertEqual(len(folds), 1, "A2h 索引页应有且仅有一个图折叠块")
        self.assertEqual(anchor, folds[0].get("id"), "入口锚点不是图折叠块的 id")
        self.assertEqual(
            sum(attrs.get("id") == anchor for _, attrs in tags),
            1,
            "图折叠块的 id 在目标页上不唯一",
        )
        nodes = bilingual_nodes(inner)
        self.assertEqual(len(nodes), 1, "入口文字不是一条双语节点")
        self.assertTrue(all(node[0] and node[1] for node in nodes), "入口文字缺一版")
        self.assertIn("图 4-1", nodes[0][0], "入口没说它通向图 4-1")

    def test_overview_omits_figure_entry_when_a2h_is_not_available(self):
        """部分数据集没有 A2h 页时，不渲染指向不存在页面的图入口。"""
        self.addCleanup(shutil.rmtree, A0_ONLY_DIST, ignore_errors=True)
        build("--data", str(A0_ONLY_DATA), "--dist", str(A0_ONLY_DIST))
        home = A0_ONLY_DIST / "index.html"
        self.assertTrue(home.is_file(), "仅有 A0h 时没有生成首页")
        tags = start_tags(read(home))
        hrefs = [attrs["href"] for tag, attrs in tags if tag == "a" and attrs.get("href")]
        a0_href = A0_INDEX.relative_to(HOME.parent).as_posix()
        self.assertIn(a0_href, hrefs, "仅有 A0h 时首页缺少 A0h 索引入口")
        self.assertTrue(read(A0_ONLY_DIST / a0_href).strip(), "A0h 入口目标缺失或为空")
        for _, attrs in tags:
            self.assertNotIn("figure-entry", attrs.get("class", "").split())
        for href in hrefs:
            link = urlsplit(href)
            self.assertNotIn("a2", link.path.split("/"), "首页仍链接到缺失的 A2h 页：%s" % href)
            self.assertNotEqual(link.fragment, "bus-map-fold", "首页仍有失效的看图链接：%s" % href)

    def test_transition_copy_is_bilingual_everywhere(self):
        """标题、小结、图注、入口：四处都中英成对，不留裸文本。"""
        section = SECTION.search(self.home)
        self.assertIsNotNone(section, "过渡小节没有被包成一个整体")
        for zh, en in bilingual_nodes(section.group(0)):
            self.assertTrue(zh, "过渡小节有节点缺中文版：%r" % (en,))
            self.assertTrue(en, "过渡小节有节点缺英文版：%r" % (zh,))


if __name__ == "__main__":
    unittest.main()
