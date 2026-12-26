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


# 逐行列出预期范围，独立于源数据的分组标记。星号表示保留位。
ENHANCED = {
    "9-12": {56: "*7-5 4 3-2 1 0", 57: "*7-2 1 0"},
    "9-13": {58: "*7-1 0", 59: "*7-0"},
    "9-14": {
        60: "*7-5 4-3 2 1 0", 61: "7-0", 62: "*7-5 4-3 2-1 0",
        63: "7 6 5 4 3-0", 64: "7-4 3-0", 65: "*7-0",
    },
    "9-15": {
        71: "*7-4 3 2 1 0", 72: "7-5 4 3-0", 73: "*7-5 4 3-0",
        74: "*7-6 5 4 *3 2 1 0",
    },
}


def projected(number, source, prefix="../a2/"):
    tables = site_build.TableSet("sff-8472", "12.4", registry(), {"a2": source}, {})
    return tables.document(number, prefix)


class BitTableTest(unittest.TestCase):
    def check_rows(self, number, expected):
        source = block()
        fields = {field["address"]: field for field in source["bytes"]}
        result = projected(number, source)
        self.assertEqual(len(result["sections"]), 1)
        section = result["sections"][0]
        parent = next(s for s in source["sections"] if s["start"] <= min(expected) <= s["end"])
        self.assertEqual(section["heading"], parent["name"])
        rows = iter(section["rows"])
        for address, spans in expected.items():
            field = fields[address]
            bits = {b["bit"]: b for b in field.get("bits", [])}
            visited = []
            for token in spans.split():
                row = next(rows)
                label, position, name, description = row["cells"][:4]
                span = token.lstrip("*")
                endpoints = [int(value) for value in span.split("-")]
                high, low = endpoints[0], endpoints[-1]
                link = f"../a2/{address}.html"
                if bits:
                    link += f"#bit{high}"
                    for n in range(high, low - 1, -1):
                        self.assertEqual(bits[n].get("reserved", False), token.startswith("*"))
                        visited.append(n)
                    first = bits[high]
                    self.assertEqual(name, first.get("group", first)["name"])
                    self.assertEqual(description, first["description"])
                else:
                    self.assertEqual(name, field.get("enhancedName", field["name"]))
                    self.assertEqual(description, field["description"])
                self.assertEqual(row["href"], link)
                length = field["length"]
                for lang in ("zh", "en"):
                    location = str(address) if length == 1 else f"{address}-{address + length - 1}"
                    self.assertEqual(label[lang], location)
                    self.assertEqual(position[lang], span)
                    self.assertTrue(name[lang] and description[lang])
            self.assertEqual(visited, sorted(bits, reverse=True))
        self.assertIsNone(next(rows, None))
        for field in source["bytes"]:
            if "bits" in field:
                field["bits"].reverse()
        source["bytes"].reverse()
        self.assertEqual(projected(number, source), result)

    def test_enhanced_rows(self):
        for number, expected in ENHANCED.items():
            with self.subTest(number=number):
                self.check_rows(number, expected)

    def test_invalid_or_missing_bits(self):
        source = block()
        field = next(x for x in source["bytes"] if x["address"] == 56)
        bits = {b["bit"]: b for b in field["bits"]}
        bits[2]["group"] = {"low": 1, "name": bits[2]["name"]}
        self.assertTrue(validate.bit_errors(source))
        del bits[2]["group"]
        field["bits"].remove(bits[2])
        self.assertTrue(validate.bit_errors(source))
        with self.assertRaises(SystemExit):
            projected("9-12", source)

    def test_pages_and_inline_links(self):
        build()
        for number, expected in ENHANCED.items():
            page = read(DIST / f"table/{number}.html")
            inline = read(DIST / f"a2/{min(expected)}.html")
            for row in projected(number, block())["sections"][0]["rows"]:
                self.assertIn('href="%s"' % row["href"], page)
                self.assertIn('href="%s"' % row["href"].removeprefix("../a2/"), inline)
                for lang in ("zh", "en"):
                    self.assertIn(site_build.escape_data(row["cells"][2][lang]), page)
        page = read(DIST / "table/9-14.html")
        self.assertIn("最大建立时间", page)
        self.assertIn("settling time", page)
        self.assertIn("100 ms", page)
