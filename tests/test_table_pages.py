"""04 表系统：表页、字段页就地展开、表索引标出未收录原因（#5）。

断言全部落在构建产物上，接缝仍是 tools/build.py（data + site -> dist）。
固定数据在 tests/fixtures/table-pages-data/：两个字节各引用不同状态的表——
0x00 引用一张已收录表（5-1）与一张由寄存器数据生成的表（4-1），
0x01 引用一张尚未收录的表（9-9）。三种状态都走一遍，才能看出「展开」
与「不给链接」是两条不同的路径，而不是同一个分支碰巧都过得去。
"""

import html as html_module
import json
import re
import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from support import build, run  # noqa: E402

PAGES_DATA = ROOT / "tests" / "fixtures" / "table-pages-data"
PAGES_DIST = ROOT / "dist-probe-table-pages"
REV = PAGES_DIST / "sff-8472" / "12.4"
BYTE_0 = REV / "a0" / "0.html"
BYTE_1 = REV / "a0" / "1.html"
INDEX = REV / "tables.html"
TABLE_51 = REV / "table" / "5-1.html"
TABLE_41 = REV / "table" / "4-1.html"
COPY_FILE = ROOT / "site" / "i18n.json"
NO_REASON_DATA = ROOT / "tests" / "fixtures" / "pending-no-reason-data"

HREF = re.compile(r'href="([^"]+)"')


def read(path):
    return Path(path).read_text(encoding="utf-8")


def copy_text(key, lang="zh"):
    return json.loads(COPY_FILE.read_text(encoding="utf-8"))[key][lang]


def plain_copy(key, lang="zh"):
    """文案模板去掉占位符，用于断言「页面里确实出现了这句话」。"""
    return re.sub(r"\{\w+\}", "", copy_text(key, lang))


class TablePageTest(unittest.TestCase):
    """表页：每张已收录（或由寄存器数据生成）的表各有一页，可按表号访问。"""

    @classmethod
    def setUpClass(cls):
        build("--data", str(PAGES_DATA), "--dist", str(PAGES_DIST))
        cls.registry = json.loads((PAGES_DATA / "sff-8472" / "rev-12.4" / "table-registry.json").read_text(encoding="utf-8"))
        cls.table_51 = json.loads((PAGES_DATA / "sff-8472" / "rev-12.4" / "tables" / "table-5-1.json").read_text(encoding="utf-8"))
        cls.a0 = json.loads((PAGES_DATA / "sff-8472" / "rev-12.4" / "a0.json").read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(PAGES_DIST, ignore_errors=True)

    def test_collected_table_has_its_own_page(self):
        self.assertTrue(TABLE_51.is_file(), "已收录的表 5-1 没有独立表页")

    def test_table_page_shows_number_title_and_columns(self):
        page = read(TABLE_51)
        self.assertIn("5-1", page)
        entry = next(t for t in self.registry["tables"] if t["number"] == "5-1")
        for text in (entry["title"]["zh"], entry["title"]["en"]):
            self.assertIn(text, page)
        for column in self.table_51["columns"]:
            for lang in ("zh", "en"):
                self.assertIn(column[lang], page)

    def test_table_page_shows_cell_values_in_both_languages(self):
        page = read(TABLE_51)
        for row in self.table_51["sections"][0]["rows"]:
            for cell in row["cells"]:
                for lang in ("zh", "en"):
                    self.assertIn(html_module.escape(cell[lang]), page)

    def test_table_page_states_where_the_table_comes_from(self):
        page = read(TABLE_51)
        for lang in ("zh", "en"):
            self.assertIn(self.table_51["where"][lang], page)

    def test_generated_table_is_rendered_from_register_data(self):
        """表 4-1 由寄存器数据生成：两个字节都是行，且首格链到字段页。"""
        page = read(TABLE_41)
        for byte in self.a0["bytes"]:
            self.assertIn(byte["name"]["zh"], page)
            self.assertIn(byte["name"]["en"], page)
        self.assertIn('href="../a0/0.html"', page)

    def test_footnotes_are_rendered_on_their_own_table_page(self):
        """表注是表的一部分：缺了它，表里的「见注 3」就没有落点。"""
        table_52 = json.loads((PAGES_DATA / "sff-8472" / "rev-12.4" / "tables" / "table-5-2.json").read_text(encoding="utf-8"))
        page = read(REV / "table" / "5-2.html")
        self.assertIn('class="table-footnotes"', page)
        for note in table_52["footnotes"]:
            for lang in ("zh", "en"):
                self.assertIn(html_module.escape(note[lang]), page)

    def test_every_link_on_table_page_resolves(self):
        page = read(TABLE_51)
        for href in HREF.findall(page):
            if href.startswith(("http://", "https://", "#")):
                continue
            self.assertTrue((TABLE_51.parent / href).is_file(), "表页里的 %r 是死链" % (href,))

    def test_pending_table_has_no_page(self):
        self.assertFalse((REV / "table" / "9-9.html").exists(), "待补的表不得生成表页")

    def test_english_page_title_is_english(self):
        """<title> 的英文版必须是英文：两种语言各取各的，不能都拿中文。"""
        page = read(TABLE_51)
        self.assertIn('data-title-en="Table 5-1', page)
        self.assertNotIn('data-title-en="表 5-1', page)

    def test_blocks_are_not_nested_inside_paragraphs(self):
        """<p> 里不能再塞 <p>：出处与「本表由数据生成」是两段，各成一行。"""
        page = read(TABLE_41)
        self.assertNotRegex(page, r'<p class="table-origin">.*?<p ', )

    def test_table_page_has_back_link_to_index(self):
        page = read(TABLE_51)
        self.assertIn('href="../tables.html"', page)


class InlineExpansionTest(unittest.TestCase):
    """正文里的「见表 X-Y」点开就地显示，不离开当前页。"""

    @classmethod
    def setUpClass(cls):
        build("--data", str(PAGES_DATA), "--dist", str(PAGES_DIST))
        cls.page = read(BYTE_0)
        cls.table_51 = json.loads((PAGES_DATA / "sff-8472" / "rev-12.4" / "tables" / "table-5-1.json").read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(PAGES_DIST, ignore_errors=True)

    def test_reference_is_expandable_in_place(self):
        """就地展开用 <details>：不依赖脚本，也不导航到别的页。"""
        self.assertIn('<details class="table-inline" data-table-number="5-1">', self.page)
        self.assertNotIn("window.open", self.page)

    def test_expanded_content_is_the_whole_table(self):
        """展开后看到的必须就是表页的那张表，而不是一句链接。"""
        block = self.page[self.page.index('data-table-number="5-1"') :]
        block = block[: block.index("</details>")]
        for row in self.table_51["sections"][0]["rows"]:
            for cell in row["cells"]:
                self.assertIn(html_module.escape(cell["zh"]), block)
                self.assertIn(html_module.escape(cell["en"]), block)

    def test_expanded_table_carries_its_column_headers(self):
        block = self.page[self.page.index('data-table-number="5-1"') :]
        block = block[: block.index("</details>")]
        for column in self.table_51["columns"]:
            self.assertIn(html_module.escape(column["zh"]), block)

    def test_expansion_has_no_navigating_link(self):
        """验收要的是「不离开当前页」：引用本身不该是一条跳转链接。"""
        block = self.page[self.page.index('data-table-number="5-1"') :]
        block = block[: block.index("</details>")]
        summary = block[: block.index("</summary>")]
        self.assertNotIn("<a ", summary, "表引用的摘要行里不该出现跳转链接")

    def test_generated_table_also_expands_in_place(self):
        self.assertIn('data-table-number="4-1"', self.page)

    def test_pending_reference_shows_the_reason_instead_of_a_dead_link(self):
        """引用了未收录的表：给出原因，且不生成指向不存在页面的链接。"""
        page = read(BYTE_1)
        self.assertIn('class="table-pending"', page)
        self.assertNotIn('href="../table/9-9.html"', page)
        self.assertNotIn('data-table-number="9-9"', page)
        self.assertIn(plain_copy("tables.pending_hint"), page)
        registry = json.loads((PAGES_DATA / "sff-8472" / "rev-12.4" / "table-registry.json").read_text(encoding="utf-8"))
        reason = next(t for t in registry["tables"] if t["number"] == "9-9")["pendingReason"]
        for lang in ("zh", "en"):
            self.assertIn(html_module.escape(reason[lang]), page)

    def test_every_link_on_byte_page_resolves(self):
        for page_path in (BYTE_0, BYTE_1):
            for href in HREF.findall(read(page_path)):
                if href.startswith(("http://", "https://", "#")):
                    continue
                self.assertTrue((page_path.parent / href).is_file(), "%s 里的 %r 是死链" % (page_path.name, href))


class TableIndexTest(unittest.TestCase):
    """表索引：已收录的表链到表页，未收录的标出原因且不给链接。"""

    @classmethod
    def setUpClass(cls):
        build("--data", str(PAGES_DATA), "--dist", str(PAGES_DIST))
        cls.page = read(INDEX)
        cls.registry = json.loads((PAGES_DATA / "sff-8472" / "rev-12.4" / "table-registry.json").read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(PAGES_DIST, ignore_errors=True)

    def test_collected_and_generated_rows_link_to_their_pages(self):
        for number in ("5-1", "4-1"):
            self.assertIn('href="table/%s.html"' % (number,), self.page, "表 %s 没有链到表页" % (number,))

    def test_pending_row_has_no_link_and_is_marked(self):
        rows = re.findall(r"<tr[^>]*>.*?</tr>", self.page, re.S)
        pending = [row for row in rows if 'class="pending"' in row]
        self.assertTrue(pending, "索引里没有待补的表行")
        for row in pending:
            self.assertNotIn("<a ", row, "待补的表不得给链接：%r" % (row,))

    def test_pending_row_states_why_the_table_is_not_collected(self):
        """原因单独成表列在索引页上：索引行保持紧凑，原因整句排得开（见 #12）。"""
        rows = re.findall(r'<tr class="pending-reason">(.*?)</tr>', self.page, re.S)
        self.assertTrue(rows, "索引页上没有未收录原因")
        for table in self.registry["tables"]:
            if table["status"] != "pending":
                continue
            row = next((r for r in rows if table["number"] in r), None)
            self.assertIsNotNone(row, "表 %s 没有列出未收录原因" % (table["number"],))
            for lang in ("zh", "en"):
                self.assertIn(
                    html_module.escape(table["pendingReason"][lang]),
                    row,
                    "表 %s 的 %s 版原因没出现在索引上" % (table["number"], lang),
                )

    def test_index_links_never_point_at_missing_pages(self):
        for href in HREF.findall(self.page):
            if href.startswith(("http://", "https://", "#")):
                continue
            self.assertTrue((INDEX.parent / href).is_file(), "表索引里的 %r 是死链" % (href,))

    def test_index_explains_what_pending_means(self):
        """「待补」不等于「不存在」：索引自己要说清这一点（用户故事 15）。"""
        self.assertIn(plain_copy("tables.pending_reason"), self.page)


class PendingReasonValidationTest(unittest.TestCase):
    """未收录的表必须写明原因：没有原因就无法在索引上解释「为什么点不开」。"""

    def test_pending_table_without_reason_fails_validation(self):
        result = run("tools/validate.py", "--data", str(NO_REASON_DATA))
        output = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, "待补的表缺原因时校验必须失败")
        self.assertIn("pendingReason", output)
        self.assertIn("9-9", output)

    def test_real_data_passes_validation(self):
        result = run("tools/validate.py")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
