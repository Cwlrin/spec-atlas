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
    files = {n: json.loads(read(DATA / f"tables/table-{n}.json")) for n in ("9-18", "9-19")}
    tables = site_build.TableSet("sff-8472", "12.4", registry(), {"a2": source}, files)
    return tables.document(number, prefix)


class BitTableTest(unittest.TestCase):
    def check_rows(self, number, expected):
        source = block()
        fields = {field["address"]: field for field in source["bytes"]}
        result = projected(number, source)
        if number in ENHANCED:
            self.assertEqual(len(result["sections"]), 1)
            parent = next(s for s in source["sections"] if s["start"] <= min(expected) <= s["end"])
            self.assertEqual(result["sections"][0]["heading"], parent["name"])
        rows = (row for section in result["sections"] for row in section["rows"])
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
                    origin = field if address in (114, 115) else first
                    self.assertEqual(description, origin["description"])
                else:
                    self.assertEqual(field.get("reserved", False), token.startswith("*"))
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

    def test_mixed_rows(self):
        self.check_rows("9-16", {
            **{i: "15-0" for i in range(96, 110, 2)},
            110: "7 6 5 4 3 2 1 0", 111: "*7-0",
        })
        self.check_rows("9-17", {
            112: "7 6 5 4 3 2 1 0", 113: "7 6 5 4 3 2 *1 *0",
            114: "7-4 3-0", 115: "7-4 3-0",
            116: "7 6 5 4 3 2 1 0", 117: "7 6 5 4 3 2 *1 *0",
        })
        readings, status = projected("9-16", block())["sections"]
        self.assertEqual(len(readings["rows"]), 7)
        self.assertEqual(len(status["rows"]), 9)
        self.assertEqual(status["rows"][-1]["cells"][2], {"zh": "保留", "en": "Reserved"})

    def test_rendered_control_codes_and_threshold_directions(self):
        doc = projected("9-17", block())
        html = site_build.table_html(doc)
        for number in ("9-18", "9-19"):
            self.assertEqual(html.count(f'href="../table/{number}.html"'), 2)
        seen = []
        for row in doc["sections"][0]["rows"]:
            address, position, name, description = row["cells"]
            byte = int(address["en"])
            if byte in (114, 115):
                self.assertEqual(row["codeTable"], "9-18" if byte == 114 else "9-19")
                rate = "RATE=HIGH" if position["en"] == "7-4" else "RATE=LOW"
                for lang in ("zh", "en"):
                    self.assertIn(rate, name[lang])
                continue
            bit = int(position["en"])
            if byte in (113, 117) and bit < 2:
                self.assertIn("保留", name["zh"])
                self.assertIn("Reserved", name["en"])
                continue
            high = bit % 2 == 1
            offset = (byte % 2 * 4 + (7 - bit) // 2) * 8
            start = offset + (4 if byte >= 116 else 0) + (0 if high else 2)
            seen.append(start)
            zh = ("高" if high else "低") + ("警告" if byte >= 116 else "告警")
            en = ("high " if high else "low ") + ("warning" if byte >= 116 else "alarm")
            self.assertIn(zh, name["zh"])
            self.assertIn(en, name["en"])
            self.assertIn(f"字节 {start}-{start + 1} 中的{zh}阈值", description["zh"])
            self.assertIn(f"{en} threshold in bytes {start}-{start + 1}.", description["en"])
        self.assertEqual(sorted(seen), list(range(0, 56, 2)))

    def test_mixed_pages_and_inline_links(self):
        build()
        for number, address in (("9-16", 96), ("9-17", 114)):
            page = read(DIST / f"table/{number}.html")
            inline = read(DIST / f"a2/{address}.html")
            for section in projected(number, block())["sections"]:
                for row in section["rows"]:
                    self.assertIn('href="%s"' % row["href"], page)
                    self.assertIn('href="%s"' % row["href"].removeprefix("../a2/"), inline)
                    for lang in ("zh", "en"):
                        self.assertIn(site_build.escape_data(row["cells"][2][lang]), page)
            if number == "9-17":
                for code in ("9-18", "9-19"):
                    self.assertIn(f'href="../table/{code}.html"', inline)
