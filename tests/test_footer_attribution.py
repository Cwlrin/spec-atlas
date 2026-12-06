"""#24：页脚补站点署名与年份。

口径由维护者逐条拍板：署名写 Cwlrin、年份固定 2026、只写署名与年份（不发
许可）、放在 disclaimer 之下另起一行。四条都是「取一个确定值」，所以断言也
照抄这四个值，而不是绕着它们写一堆宽松匹配：

  1. 每一页的 footer 里恰好有一行 `.attribution`，且排在免责声明之后；
  2. 这一行的中英两版都恰好是「© 2026 Cwlrin」——人名与年份与界面语言无关，
     两版同形是这条文案的性质，不是漏翻；
  3. 年份是字面量而不是构建期取当前年：写死产物才不随年份漂移，测试才敢断言
     一个具体值；
  4. 署名行不重复免责声明：内容版权归 SNIA 由 `footer.disclaimer` 承担，再说
     一遍就是两处真相，改一处忘一处就自相矛盾。

仓库没有 LICENSE 文件，所以「不发许可」的落法不是查一串许可关键词，而是把
整行钉成字面量：多写一个词就会红，要用许可得先改这条测试与 DECISIONS.md，
那正是应该先被讨论的一步。
"""

import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from artifacts import DIST, bilingual_nodes, build, footer, pages  # noqa: E402

COPY_FILE = ROOT / "site" / "i18n.json"
ATTRIBUTION = re.compile(r'<p class="attribution">(.*?)</p>', re.S)

# 四条口径合起来的唯一取值：署名 Cwlrin、年份 2026、别的一律不写。
LINE = "© 2026 Cwlrin"


class FooterAttributionMarkupTest(unittest.TestCase):
    """每个页面的页脚都有一行署名，位置在免责声明之下。"""

    @classmethod
    def setUpClass(cls):
        build()

    def attribution(self):
        """逐页产出 (相对路径, 署名行内部 HTML)；缺 footer 或缺署名行就当场判失败。"""
        for page in pages():
            relative = page.relative_to(DIST).as_posix()
            body = footer(page.read_text(encoding="utf-8"))
            self.assertIsNotNone(body, "%s 没有 footer" % (relative,))
            lines = ATTRIBUTION.findall(body)
            self.assertEqual(
                len(lines), 1, "%s 的页脚应当恰好有一行 .attribution" % (relative,),
            )
            yield relative, body, lines[0]

    def test_every_page_has_exactly_one_attribution_line(self):
        """先确认枚举真的走过页面，否则上面的断言在空集合上也会绿。"""
        seen = [relative for relative, _body, _line in self.attribution()]
        self.assertGreater(len(seen), 0, "dist/ 里没有任何页面")

    def test_attribution_sits_below_the_disclaimer(self):
        """报告人要的是「底下」再写一行：挪到免责声明之上就不是他要的位置了。"""
        for relative, body, _line in self.attribution():
            disclaimer = body.find('class="disclaimer"')
            self.assertGreaterEqual(disclaimer, 0, "%s 的页脚没有免责声明" % (relative,))
            self.assertGreater(
                body.find('class="attribution"'), disclaimer,
                "%s 的署名行应当排在免责声明之后" % (relative,),
            )

    def test_attribution_reads_the_same_in_both_languages(self):
        """两版都恰好是这一行：多写「维护者」这种补充，就已经超出拍板的口径了。"""
        for relative, _body, line in self.attribution():
            nodes = bilingual_nodes(line)
            self.assertEqual(len(nodes), 1, "%s 的署名行应当是一个双语节点" % (relative,))
            self.assertEqual(nodes[0], (LINE, LINE), "%s 的署名行不是「%s」" % (relative, LINE))

    def test_attribution_does_not_repeat_the_disclaimer(self):
        """内容版权归 SNIA 由免责声明承担，署名行不再说一遍。"""
        for relative, _body, line in self.attribution():
            self.assertNotIn("SNIA", line, "%s 的署名行重复了免责声明" % (relative,))


class AttributionCopyTest(unittest.TestCase):
    """文案表层面：键在、两版都在、年份不是占位符。"""

    @classmethod
    def setUpClass(cls):
        cls.copy = json.loads(COPY_FILE.read_text(encoding="utf-8"))

    def test_key_exists_with_both_languages(self):
        entry = self.copy.get("footer.attribution")
        self.assertIsNotNone(entry, "site/i18n.json 缺 footer.attribution")
        for lang in ("zh", "en"):
            self.assertTrue(
                entry.get(lang, "").strip(), "footer.attribution 缺 %s 版" % (lang,),
            )

    def test_year_is_a_literal_not_a_placeholder(self):
        """占位符意味着构建期取值：产物每年变一次，断言也就只能放宽成「像个年份」。"""
        entry = self.copy["footer.attribution"]
        for lang in ("zh", "en"):
            self.assertNotIn("{", entry[lang], "%s 版把年份写成了占位符" % (lang,))


if __name__ == "__main__":
    unittest.main()
