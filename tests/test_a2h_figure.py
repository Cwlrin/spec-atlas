"""#29：图 4-1 进 A2h 索引页，索引表之后、默认收起。

断言只落在 dist/ 产物上（接缝仍是 tools/build.py）：
- A2h 索引页在索引表之后带一个默认收起的 <details class="bus-map-fold">，
  展开才是图 4-1；摘要条交代页选择要点；
- 图注在既有说明之外补一句「本站只收录到 127」；
- A0h 索引页与首页共用不出图：没有折叠块，也不留空壳容器；
- 首页撤图后正文仍要先讲页选择（图性质断言见 test_figure.py，改指 A2h 页）。
"""

import re
import unittest

from artifacts import A0_INDEX, A2_INDEX, CAPTION, FOLD, FIGURE, HOME, build, normalized


def read(path):
    return path.read_text(encoding="utf-8") if path.is_file() else ""


class A2hFigureFoldTest(unittest.TestCase):
    """AC1-AC4：图在 A2h 索引表之后、默认收起；A0h 什么都不是。"""

    @classmethod
    def setUpClass(cls):
        build()
        cls.a2 = read(A2_INDEX)
        cls.a0 = read(A0_INDEX)

    def fold(self, html):
        found = FOLD.search(html)
        return normalized(found.group(0)) if found else ""

    def test_a2h_index_carries_the_fold_after_the_index_table(self):
        """图收在折叠块里，且整块出现在索引表结束之后。"""
        fold = self.fold(self.a2)
        self.assertTrue(fold, "A2h 索引页没有 <details class=\"bus-map-fold\">")
        self.assertIn('class="bus-map"', fold, "折叠块里没有图 4-1")
        self.assertNotIn("<details open", fold, "折叠块带了 open，默认就是展开的")
        table_end = self.a2.find("</table>")
        self.assertGreater(table_end, -1, "A2h 索引页没有索引表")
        self.assertLess(
            table_end,
            self.a2.index('class="bus-map-fold"'),
            "折叠块不在索引表之后",
        )

    def test_summary_tells_the_page_select_point(self):
        """摘要条要把页选择要点说清，读者不展开也知道这节讲什么。"""
        summary = re.search(r"<summary[^>]*>(.*?)</summary>", self.fold(self.a2), re.S)
        self.assertIsNotNone(summary, "折叠块没有 <summary>")
        self.assertIn("127", summary.group(1), "摘要条没提 127 号页选择字节")
        self.assertIn("页选择", summary.group(1), "摘要条没有页选择要点")

    def test_caption_adds_the_collection_bound(self):
        """图注补一句「本站只收录到 127」，与既有的页互斥、不按比例并列。"""
        figure = FIGURE.search(self.a2)
        self.assertIsNotNone(figure, "A2h 页里没有图 4-1")
        caption = CAPTION.search(figure.group(0))
        self.assertIsNotNone(caption, "图 4-1 没有图注")
        self.assertIn("本站只收录到 127", normalized(caption.group(1)))

    def test_a0h_index_has_no_figure_and_no_fold(self):
        """A0h 索引页保持原样：没有图、没有折叠块、没有空壳容器。"""
        self.assertNotIn("bus-map", self.a0, "A0h 索引页出现了图或折叠块")

    def test_home_keeps_no_empty_fold_shell(self):
        """首页撤图后不能留下空的 <details class="bus-map-fold"> 壳。

        判据是容器标记本身（折叠块的开始标签、图的开始标签），不是裸字符串
        bus-map：#31 之后首页有一条指向 A2h 页 #bus-map-fold 的入口链接，锚名
        里含这串字符，但那是链接不是容器。
        """
        home = read(HOME)
        for marker, problem in (
            ('<details class="bus-map-fold"', "首页仍有图 4-1 的折叠块壳"),
            ("<figure", "首页仍有图容器"),
            ('class="bus-map"', "首页仍有图 4-1 的容器标记"),
        ):
            self.assertNotIn(
                marker,
                home,
                "%s（#29 已把图搬进 A2h 索引页，首页不留壳）" % problem,
            )

    def test_home_prose_still_explains_the_page_select(self):
        """撤图之后首页正文仍要先讲页选择：读者到了 A2h 页才看图，概念在首页已经交代。"""
        self.assertIn("页选择", read(HOME), "首页正文不再讲页选择")


if __name__ == "__main__":
    unittest.main()
