# -*- coding: utf-8 -*-
"""07 搜索：构建期扁平索引 + 前端过滤（验收 #8）。

断言全部落在构建产物 dist-probe-search 上，不碰实现内部：
- 索引在构建期生成并内嵌进块索引页（页面加载不额外请求——正文里没有
  运行时 fetch/XHR 的痕迹，索引以 application/json 的 script 内嵌）；
- 地址片段（0x28 / 28）、中英文名、取值三类都能命中各自的条目；
- 命中条目链接到字段页，多字节字段链接首地址页；
- 无匹配时给出明确的空状态文案（中英双语，从 i18n.json 读期望值）。
"""

import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from support import build  # noqa: E402
sys.path.insert(0, str(ROOT / "tools"))
import build as build_module  # noqa: E402

SEARCH_DATA = ROOT / "tests" / "fixtures" / "search-data"
SEARCH_DIST = ROOT / "dist-probe-search"
BLOCK_INDEX = SEARCH_DIST / "sff-8472" / "12.4" / "a0" / "index.html"

COPY = json.loads((ROOT / "site" / "i18n.json").read_text(encoding="utf-8"))


def search_index(html):
    """从块索引页里抽出内嵌的扁平索引（application/json 的 script）。"""
    match = re.search(
        r'<script id="search-index" type="application/json">(.*?)</script>',
        html,
        re.S,
    )
    if not match:
        raise AssertionError("块索引页没有内嵌搜索索引 script#search-index")
    return json.loads(match.group(1))


class SearchIndexTest(unittest.TestCase):
    """构建期索引：扁平、内嵌、可按三类关键词命中。"""

    @classmethod
    def setUpClass(cls):
        build("--data", str(SEARCH_DATA), "--dist", str(SEARCH_DIST))
        cls.html = BLOCK_INDEX.read_text(encoding="utf-8")
        cls.index = search_index(cls.html)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(SEARCH_DIST, ignore_errors=True)

    def test_index_embedded_without_runtime_fetch(self):
        """索引内嵌进页面：没有指向索引文件的额外请求，也没有运行时 XHR。"""
        self.assertIn('<script id="search-index" type="application/json">', self.html)
        self.assertNotIn('fetch(', self.html)
        self.assertNotIn('XMLHttpRequest', self.html)

    def test_search_script_present_with_no_extra_fetch(self):
        """过滤逻辑在 search.js，同样不发额外请求。"""
        self.assertIn('search.js', self.html)
        self.assertNotIn('fetch(', self.html)

    def test_address_fragment_hits_field_entry(self):
        """地址片段（如 0x08 / 8）能命中对应字段条目。"""
        entries = [e for e in self.index if e.get("a") == "0x08"]
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].get("h"), "8.html")

    def test_multibyte_field_links_first_address(self):
        """多字节字段条目链接首地址页（0x01-0x02 -> 1.html）。"""
        entries = [e for e in self.index if e.get("a") == "0x01-0x02"]
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].get("h"), "1.html")

    def test_zh_and_en_names_hit(self):
        """中英文名都在索引里（成对出现）。"""
        names = [e for e in self.index if e.get("z") == "探测位域"]
        self.assertEqual(len(names), 1)
        self.assertEqual(names[0].get("e"), "Probe flags")
        names_en = [e for e in self.index if e.get("e") == "Extended identifier code"]
        self.assertEqual(len(names_en), 1)
        self.assertEqual(names_en[0].get("z"), "扩展标识码")

    def test_br_max_alias_targets_only_a0_byte_66(self):
        """The verified BR max alias is searchable on byte 66, not nominal byte 12."""
        document = json.loads(
            (ROOT / "data/sff-8472/rev-12.4/a0.json").read_text(encoding="utf-8")
        )
        indexed = build_module.search_index_of(document, {}, "sff-8472", "12.4", "a0")
        max_rate = [entry for entry in indexed if entry.get("a") == "0x42"]
        nominal = [entry for entry in indexed if entry.get("a") == "0x0c"]
        self.assertEqual(len(max_rate), 1)
        self.assertEqual(max_rate[0]["h"], "66.html")
        self.assertEqual(max_rate[0]["z"], "最大信号速率")
        self.assertEqual(max_rate[0]["e"], "Signaling rate, max")
        self.assertEqual(max_rate[0]["q"], [{"zh": "BR max", "en": "BR max"}])
        self.assertFalse(any("q" in entry for entry in nominal))

    def test_missing_alias_target_is_ignored_for_partial_data(self):
        document = json.loads(
            (SEARCH_DATA / "sff-8472/rev-12.4/a0.json").read_text(encoding="utf-8")
        )
        indexed = build_module.search_index_of(
            document,
            {},
            "sff-8472",
            "12.4",
            "a0",
            build_module.load_search_aliases(ROOT / "site"),
        )
        self.assertFalse(any("q" in entry for entry in indexed))

    def test_aliases_can_be_loaded_from_a_custom_site_directory(self):
        import tempfile

        alias = {
            "target": {"scope": "sff-8472@12.4/a0", "address": 66},
            "alias": {"zh": "速率上限", "en": "rate ceiling"},
        }
        temp = tempfile.mkdtemp(prefix="dist-probe-search-custom-site-", dir=SEARCH_DIST)
        self.addCleanup(shutil.rmtree, temp, ignore_errors=True)
        (Path(temp) / "search-aliases.json").write_text(
            json.dumps([alias], ensure_ascii=False), encoding="utf-8"
        )
        custom_aliases = build_module.load_search_aliases(temp)
        document = json.loads(
            (ROOT / "data/sff-8472/rev-12.4/a0.json").read_text(encoding="utf-8")
        )
        indexed = build_module.search_index_of(
            document, {}, "sff-8472", "12.4", "a0", custom_aliases
        )
        entry = next(item for item in indexed if item.get("a") == "0x42")
        self.assertEqual(entry["q"], [alias["alias"]])

    def test_duplicate_alias_across_targets_is_rejected(self):
        """A normalized alias must identify one target; ambiguous mappings fail closed."""
        import tempfile

        aliases = [
            {"target": {"scope": "sff-8472@12.4/a0", "address": 66}, "alias": {"zh": "BR max", "en": "BR max"}},
            {"target": {"scope": "sff-8472@12.4/a0", "address": 12}, "alias": {"zh": "br max", "en": "br max"}},
        ]
        temp = tempfile.mkdtemp(prefix="dist-probe-search-alias-ambiguous-", dir=SEARCH_DIST)
        self.addCleanup(shutil.rmtree, temp, ignore_errors=True)
        path = Path(temp) / "search-aliases.json"
        path.write_text(json.dumps(aliases), encoding="utf-8")
        with self.assertRaises(SystemExit):
            build_module.load_search_aliases(temp)

    def test_duplicate_alias_across_languages_and_targets_is_rejected(self):
        """Search combines both languages, so cross-language collisions are ambiguous."""
        import tempfile

        aliases = [
            {
                "target": {"scope": "sff-8472@12.4/a0", "address": 66},
                "alias": {"zh": "BR max", "en": "maximum rate"},
            },
            {
                "target": {"scope": "sff-8472@12.4/a0", "address": 12},
                "alias": {"zh": "标称速率", "en": "br max"},
            },
        ]
        temp = tempfile.mkdtemp(prefix="dist-probe-search-alias-cross-language-")
        self.addCleanup(shutil.rmtree, temp, ignore_errors=True)
        path = Path(temp) / "search-aliases.json"
        path.write_text(json.dumps(aliases), encoding="utf-8")
        with self.assertRaises(SystemExit):
            build_module.load_search_aliases(temp)

    def test_repeated_alias_for_same_target_is_allowed(self):
        """A repeated bilingual spelling for one field does not create ambiguity."""
        import tempfile

        alias = {"target": {"scope": "sff-8472@12.4/a0", "address": 66}, "alias": {"zh": "BR max", "en": "BR max"}}
        temp = tempfile.mkdtemp(prefix="dist-probe-search-alias-unique-", dir=SEARCH_DIST)
        self.addCleanup(shutil.rmtree, temp, ignore_errors=True)
        path = Path(temp) / "search-aliases.json"
        path.write_text(json.dumps([alias, alias]), encoding="utf-8")
        self.assertEqual(len(build_module.load_search_aliases(temp)), 2)

    def test_bits_are_searchable(self):
        """位名可搜（搜索也能命中单个位）。"""
        bits = [e for e in self.index if e.get("z") == "GBIC 探测位"]
        self.assertEqual(len(bits), 1)
        self.assertEqual(bits[0].get("h"), "8.html")

    def test_table_values_are_searchable(self):
        """取值（引用表里的格值）可搜：01h / GBIC 命中标识符字段条目。"""
        value_entries = [e for e in self.index if e.get("t") == "value"]
        self.assertTrue(value_entries, "索引里没有任何取值条目")
        values = {e.get("z") for e in value_entries}
        self.assertTrue(any("GBIC" in v for v in values), values)
        self.assertTrue(any("01h" in v for v in values), values)
        for entry in value_entries:
            self.assertEqual(entry.get("h"), "0.html")

    def test_bit_tables_do_not_feed_value_index(self):
        """5-3 是字节/比特/说明结构的表：位定义不是取值，不进取值索引。

        第一列是字节地址，混进去会产出「3 7」这类无意义条目——
        真实数据里 8-1 就长这样，教训沉淀成这条守卫。
        """
        value_entries = [e for e in self.index if e.get("t") == "value"]
        for entry in value_entries:
            self.assertNotIn("合规码", entry.get("z", ""))
            self.assertNotIn("保留", entry.get("z", ""))


class SearchUICopyTest(unittest.TestCase):
    """搜索 UI 文案：双语成对、空状态明确、术语合规。"""

    @classmethod
    def setUpClass(cls):
        build("--data", str(SEARCH_DATA), "--dist", str(SEARCH_DIST))
        cls.html = BLOCK_INDEX.read_text(encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(SEARCH_DIST, ignore_errors=True)

    def test_search_box_present(self):
        """块索引页有搜索框。"""
        self.assertIn('role="search"', self.html)
        self.assertIn('type="search"', self.html)

    def test_empty_state_copy_is_bilingual_from_i18n(self):
        """空状态文案来自 i18n.json 且双语成对出现。"""
        empty_zh = COPY["search.empty"]["zh"]
        empty_en = COPY["search.empty"]["en"]
        self.assertIn('data-zh="%s"' % empty_zh, self.html)
        self.assertIn('data-en="%s"' % empty_en, self.html)

    def test_placeholder_copy_from_i18n(self):
        self.assertIn(COPY["search.placeholder"]["zh"], self.html)
        self.assertIn(COPY["search.placeholder"]["en"], self.html)


def node(scenario):
    """跑 search.js 的 DOM 桩场景（模式与 test_i18n 的 lang 桩一致）。"""
    probe = ROOT / "tests" / "fixtures" / "search-probe.js"
    result = subprocess.run(
        ["node", str(probe), scenario],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode != 0:
        raise AssertionError(
            "node 场景 %s 失败（%s）\nstdout:\n%s\nstderr:\n%s"
            % (scenario, result.returncode, result.stdout, result.stderr)
        )
    return json.loads(result.stdout)


class SearchFilterProbeTest(unittest.TestCase):
    """前端过滤（site/search.js + DOM 桩）：三类命中与空状态、清空复位。

    期望值不写死在桩里：这里按固定索引逐条断言命中落点（href 与双语名），
    桩只提供与真实页面同构的节点。
    """

    def test_address_fragment_hits_and_links_field_page(self):
        out = node("filter-address")
        self.assertFalse(out["resultsHidden"])
        self.assertEqual(out["emptyHidden"], True)
        self.assertEqual(
            out["links"],
            [
                {"href": "8.html", "z": "探测位域", "e": "Probe flags"},
                {"href": "8.html", "z": "探测高位", "e": "Probe high bit"},
                {"href": "8.html", "z": "GBIC 探测位", "e": "GBIC probe bit"},
            ],
        )

    def test_bare_address_number_hits(self):
        # 裸写法 8 与 0x08 等价：都能指到 0x08 的字段与位。
        out = node("filter-address-bare")
        hrefs = {link["href"] for link in out["links"]}
        self.assertIn("8.html", hrefs)
        self.assertTrue(all(link["href"] == "8.html" for link in out["links"] if link["z"] != "厂商料号"))

    def test_multibyte_address_matches_any_address_in_range(self):
        # 片段 02 命中 0x01-0x02（按区间展开后的地址比对）。
        out = node("filter-address-range")
        hrefs = {link["href"] for link in out["links"]}
        self.assertIn("1.html", hrefs)

    def test_0x28_address_query_still_hits_vendor_part_number(self):
        out = node("filter-address-0x28")
        self.assertTrue(any(link["href"] == "28.html" for link in out["links"]))

    def test_mid_range_address_fragment_hits_multibyte_field(self):
        # 30 在 0x28-0x37 区间中段：厂商料号 16 字节，任一字节片段都该指到它。
        out = node("filter-address-mid-range")
        self.assertEqual(out["resultCount"], 1)
        self.assertEqual(out["links"][0]["href"], "28.html")
        self.assertEqual(out["links"][0]["z"], "厂商料号")

    def test_padded_address_fragment_hits(self):
        # 两位写法 08 与 0x08、8 三种片段都能命中 0x08 的字段与位。
        out = node("filter-address-padded")
        self.assertEqual(out["resultCount"], 3)

    def test_zh_name_filter_hits_field_and_bits(self):
        out = node("filter-zh")
        self.assertEqual(out["resultCount"], 3)

    def test_en_name_filter_hits_same_entries(self):
        out = node("filter-en")
        self.assertEqual(out["resultCount"], 3)

    def test_alias_filter_keeps_original_visible_name_and_address(self):
        out = node("filter-alias")
        self.assertEqual(out["resultCount"], 1)
        self.assertEqual(
            out["links"],
            [{"href": "66.html", "z": "最大信号速率", "e": "Signaling rate, max"}],
        )

    def test_value_filter_links_field_page(self):
        out = node("filter-value")
        hrefs = {link["href"] for link in out["links"]}
        self.assertIn("0.html", hrefs)

    def test_no_match_shows_empty_state(self):
        out = node("filter-none")
        self.assertFalse(out["emptyHidden"])
        self.assertTrue(out["resultsHidden"])
        self.assertEqual(out["resultCount"], 0)

    def test_clearing_query_resets(self):
        out = node("filter-cleared")
        self.assertTrue(out["resultsHidden"])
        self.assertTrue(out["emptyHidden"])
        self.assertEqual(out["resultCount"], 0)

    def test_placeholder_follows_language(self):
        self.assertIn("搜索", node("placeholder-zh")["placeholder"])
        self.assertIn("Search", node("placeholder-en")["placeholder"])
