"""A2h 生成表的分组、来源覆盖与站内链接。"""

import json
import sys
import unittest
from pathlib import Path

from support import build, read

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import build as site_build  # noqa: E402
import build_data  # noqa: E402
import validate  # noqa: E402

DATA = ROOT / "data/sff-8472/rev-12.4"
DIST = ROOT / "dist/sff-8472/12.4"


def registry():
    return json.loads(read(DATA / "table-registry.json"))


def block():
    return json.loads(read(DATA / "a2.json"))


def entry(document, number):
    return next(item for item in document["tables"] if item["number"] == number)


class GroupedTableTest(unittest.TestCase):
    def test_layout_covers_each_address_once_and_links_to_fields(self):
        doc = registry()
        table = entry(doc, "9-11")
        self.assertEqual(table["status"], "generated")
        expected = [
            ("capabilities", "能力", "Capabilities", [(56, 57), (58, 59), (60, 65), (66, 66), (67, 67), (68, 68)]),
            ("status", "状态", "Status", [(69, 70)]),
            ("control", "控制", "Control", [(71, 74), (75, 94), (95, 95)]),
        ]
        self.assertEqual(validate.table_errors(block(), doc), [])
        self.assertEqual(validate.registry_errors(doc, {"a0", "a2"}), [])
        tables = site_build.TableSet("sff-8472", "12.4", doc, {"a2": block()}, {})
        rendered = tables.document("9-11", "../a2/")
        self.assertEqual(len(rendered["sections"]), 3)
        covered = []
        for index, (category, zh, en, spans) in enumerate(expected):
            section = rendered["sections"][index]
            group = table["groups"][index]
            self.assertEqual(group["category"], category)
            self.assertEqual(section["heading"], {"zh": zh, "en": en})
            self.assertEqual(len(section["rows"]), len(spans))
            for meta, row, (start, end) in zip(group["ranges"], section["rows"], spans):
                covered.extend(range(meta["start"], meta["end"] + 1))
                self.assertEqual(row["href"], f"../a2/{start}.html")
                for lang in ("zh", "en"):
                    address = str(start) if start == end else f"{start}-{end}"
                    self.assertEqual(row["cells"][0][lang], address)
                    self.assertEqual(row["cells"][1][lang], str(end - start + 1))
                    self.assertEqual(row["cells"][2][lang], meta["name"][lang])
        self.assertEqual(covered, list(range(56, 96)))

    def test_invalid_layouts_are_rejected(self):
        schema = json.loads(read(ROOT / "schema/tables.schema.json"))
        for change in ({"start": -1}, {"end": 128}, {"name": {"en": "only"}}, {"extra": 1}):
            doc = registry()
            entry(doc, "9-11")["groups"][0]["ranges"][0].update(change)
            self.assertTrue(validate.validate(doc, schema), change)
        for start in (55, 57, 59, 60):
            doc = registry()
            entry(doc, "9-11")["groups"][0]["ranges"][1]["start"] = start
            self.assertTrue(validate.registry_errors(doc, {"a0", "a2"}))
        doc = registry()
        entry(doc, "9-11")["groups"][-1]["ranges"].pop()
        self.assertTrue(validate.table_errors(block(), doc))

    def test_group_key_order_is_deterministic(self):
        doc = registry()
        canonical = build_data.render(doc)
        group = entry(doc, "9-11")["groups"][0]
        for item in (group, group["heading"], group["ranges"][0], group["ranges"][0]["name"]):
            pairs = list(item.items())
            item.clear()
            item.update(reversed(pairs))
        self.assertEqual(build_data.render(doc), canonical)

    def test_grouped_page_and_inline_links(self):
        build()
        page = read(DIST / "table/9-11.html")
        inline = read(DIST / "a2/69.html")
        self.assertEqual(page.count('<section class="table-section">'), 3)
        for group in entry(registry(), "9-11")["groups"]:
            for lang in ("zh", "en"):
                self.assertIn(group["heading"][lang], page)
            for row in group["ranges"]:
                self.assertIn('href="../a2/%d.html"' % row["start"], page)
                self.assertIn('href="%d.html"' % row["start"], inline)
                for lang in ("zh", "en"):
                    self.assertIn(row["name"][lang], page)
        self.assertIn("状态从 69", page)
        self.assertIn("status starts at 69", page)
