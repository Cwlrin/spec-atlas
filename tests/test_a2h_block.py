"""A2h 0-127：四个分区、位域节点与 CC_DMI：对构建产物与校验断言。

与 test_a0_block.py 同一接缝：`tools/build.py`（data + site -> dist）、`tools/validate.py`、
`tools/build_data.py`（data-src -> data）。
"""

import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from support import address_coverage, bilingual_entries, build, load_block, run  # noqa: E402

A2_FILE = ROOT / "data" / "sff-8472" / "rev-12.4" / "a2.json"
TABLE_INDEX = ROOT / "data" / "sff-8472" / "rev-12.4" / "table-registry.json"
DIST = ROOT / "dist"
BLOCK_DIR = DIST / "sff-8472" / "12.4" / "a2"
REV_DIR = DIST / "sff-8472" / "12.4"

# 规范正文按位定义过的字节：每一位都要有节点，保留位也要写出来。
BIT_BYTES = (
    56, 57, 58, 59, 60, 62, 63, 64, 65, 71, 72, 73, 74,
    110, 112, 113, 114, 115, 116, 117, 118, 119,
)
# 整字节就是一个数值、没有独立比特含义的字节：不得凭空拆出位节点。
# 61 是自适应用时（整字节毫秒数）、66 是最大功耗、67 是合规代码；64 例外，表 9-14 把该字节
# 分成高 4 位与低 4 位两组最大值，所以它有位节点。
VALUE_BYTES = (61, 66, 67)

# 四个分区按地址顺序首尾相接；分区名里必须出现这四组词。
SECTION_KEYWORDS = ("告警", "校准", "实时", "标志")


def document():
    return load_block(A2_FILE)


def entry_at(doc, address):
    for byte in doc["bytes"]:
        if byte["address"] <= address < byte["address"] + byte.get("length", 1):
            return byte
    raise AssertionError("A2h 地址 %d 没有任何定义" % (address,))


class A2hCoverageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build()

    def test_every_address_is_defined_exactly_once(self):
        missing, overlaps = address_coverage(document())
        self.assertEqual(missing, [], "A2h 有字节没有定义：%r" % (missing,))
        self.assertEqual(overlaps, [], "地址被多条定义覆盖：%r" % (overlaps,))

    def test_every_byte_entry_is_bilingual_and_has_description(self):
        for label, text in bilingual_entries(document()):
            self.assertIsInstance(text, dict, "%s 不是双语对象" % (label,))
            self.assertTrue(text["zh"].strip(), "%s 缺中文" % (label,))
            self.assertTrue(text["en"].strip(), "%s 缺英文" % (label,))

    def test_four_sections_tile_the_whole_block(self):
        """四个分区必须首尾相接盖满 0-127：任何一段没被分组，页面上「所属分组」就空着。"""
        doc = document()
        sections = doc["sections"]
        self.assertEqual(len(sections), 4, "票里要的是四个分区")
        cursor = 0
        for section in sections:
            self.assertEqual(section["start"], cursor, "分区之间不能有空隙或重叠")
            self.assertLessEqual(section["start"], section["end"])
            self.assertTrue(section["name"]["zh"].strip())
            self.assertTrue(section["name"]["en"].strip())
            cursor = section["end"] + 1
        self.assertEqual(cursor, doc["size"], "分区没有盖满整块")
        names = "".join(section["name"]["zh"] for section in sections)
        for keyword in SECTION_KEYWORDS:
            self.assertIn(keyword, names, "四个分区里找不到「%s」这一区" % (keyword,))

    def test_every_address_has_a_page(self):
        pages = sorted(int(p.stem) for p in BLOCK_DIR.glob("*.html") if p.stem.isdigit())
        self.assertEqual(pages, list(range(128)), "A2h 字节页不是 0..127 全覆盖")

    def test_block_index_lists_every_entry(self):
        html = (BLOCK_DIR / "index.html").read_text(encoding="utf-8")
        rows = len(re.findall(r'<tr class="(?:collected|reserved)"', html))
        self.assertEqual(rows, len(document()["bytes"]), "索引行数必须等于字段条数")

    def test_unconditionally_reserved_bytes_are_explicit(self):
        """92-94 与 111 在两种用途下都保留：必须显式标 reserved，不能靠「没有定义」表达。"""
        doc = document()
        reserved = set()
        for byte in doc["bytes"]:
            if not byte.get("reserved"):
                continue
            for offset in range(byte.get("length", 1)):
                reserved.add(byte["address"] + offset)
            self.assertIn("保留", byte["name"]["zh"] + byte["description"]["zh"])
        self.assertEqual(reserved, {92, 93, 94, 111}, "显式保留的地址集合不对")

    def test_dual_use_region_states_both_roles(self):
        """56-91 一段两用：每一条都要说清「外部校准」与「增强特性」两种解释。"""
        for address in range(56, 92):
            byte = entry_at(document(), address)
            for text, words, label in (
                    (byte["description"]["zh"], ("外部校准", "表 9-11"), "中文"),
                    (byte["description"]["en"], ("external calibration", "Table 9-11"), "英文")):
                for word in words:
                    self.assertIn(word, text, "地址 %d 的%s没有交代 %s" % (address, label, word))


class A2hBitsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build()

    def test_bit_bearing_bytes_have_all_eight_bits(self):
        doc = document()
        for address in BIT_BYTES:
            byte = entry_at(doc, address)
            self.assertEqual(byte.get("length", 1), 1, "地址 %d 不是单字节" % (address,))
            bits = byte.get("bits")
            self.assertIsNotNone(bits, "地址 %d 缺位节点" % (address,))
            self.assertEqual(
                sorted(bit["bit"] for bit in bits),
                list(range(8)),
                "地址 %d 的位节点没有覆盖 0-7，页面会缺位" % (address,),
            )

    def test_table_references_match_the_byte_scope(self):
        """表引用决定了页面上「相关表格」链到哪：链到不定义该字节的表就是误导。

        4-3 只定义页 128-255，10-2 只涉及比特位 110.3 与 118.3，都不该出现在别处。
        """
        scoped = {"4-3": (127,), "10-2": (118,), "4-2": (127,)}
        for byte in document()["bytes"]:
            for reference in byte.get("tableRefs", []):
                allowed = scoped.get(reference)
                if allowed is None:
                    continue
                self.assertIn(
                    byte["address"], allowed,
                    "字节 %d 引了表 %s，但该表不定义这个地址" % (byte["address"], reference),
                )

    def test_bit_notes_are_not_verbatim_copies(self):
        """4 位代码拆成 4 个节点后，说明若只差位权就等于没解释；每位的文字必须真的不同。"""
        for address in (114, 115):
            notes = [bit["description"]["zh"] for bit in entry_at(document(), address)["bits"]]
            self.assertEqual(len(notes), 8, "字节 %d 应有 8 个位节点" % (address,))
            self.assertEqual(len(set(notes)), 8, "字节 %d 的位说明有整段重复" % (address,))

    def test_numeric_value_bytes_have_no_bit_nodes(self):
        doc = document()
        for address in VALUE_BYTES:
            self.assertNotIn("bits", entry_at(doc, address), "地址 %d 整字节是数值" % (address,))

    def test_bit_nodes_are_bilingual_and_described(self):
        """回归：生成脚本曾把英文括号与词尾截断，双语断言必须连标点一起看。"""
        for label, text in bilingual_entries(document()):
            if not label.startswith(tuple("%d." % a for a in BIT_BYTES)):
                continue
            for field in ("zh", "en"):
                self.assertTrue(text[field].strip(), "%s 的 %s 是空的" % (label, field))
            self.assertEqual(
                text["en"].count("("), text["en"].count(")"),
                "%s 的英文括号不配对，多半是截断：%r" % (label, text["en"]),
            )

    def test_reserved_bits_are_marked_reserved(self):
        doc = document()
        expected = {
            113: (0, 1),
            117: (0, 1),
            118: (5, 6, 7),
            119: (5, 6, 7),
        }
        for address, numbers in expected.items():
            bits = {bit["bit"]: bit for bit in entry_at(doc, address)["bits"]}
            for number in numbers:
                self.assertTrue(
                    bits[number].get("reserved"),
                    "地址 %d 比特 %d 是保留位，必须标 reserved" % (address, number),
                )
                self.assertIn("保留", bits[number]["name"]["zh"])

    def test_alarm_and_warning_bits_match_high_or_low_threshold_direction(self):
        """每个告警/警告位必须指向同方向阈值，不能把高低阈值混写。"""
        doc = document()
        seen = []
        for address in (112, 113, 116, 117):
            for bit in entry_at(doc, address)["bits"]:
                if "保留" in bit["name"]["zh"]:
                    continue
                # 每个量占四对阈值字节，依次为高告警、低告警、高警告、低警告。
                quantity = (address % 2) * 4 + (7 - bit["bit"]) // 2
                high = bit["bit"] % 2 == 1
                warning = address >= 116
                start = quantity * 8 + (4 if warning else 0) + (0 if high else 2)
                seen.append(start)
                span = f"{start}-{start + 1}"
                zh = "高" if high else "低"
                kind = "警告" if warning else "告警"
                comparison = "above the high" if high else "below the low"
                flag = "warning" if warning else "alarm"
                with self.subTest(address=address, bit=bit["bit"]):
                    self.assertIn(zh + kind, bit["name"]["zh"])
                    self.assertIn(f"{zh}于字节 {span} 中的{zh}{kind}阈值", bit["description"]["zh"])
                    self.assertIn(f"{comparison} {flag} threshold in bytes {span}.", bit["description"]["en"])
        self.assertEqual(sorted(seen), list(range(0, 56, 2)))

    def test_byte_page_renders_every_bit(self):
        html = (BLOCK_DIR / "110.html").read_text(encoding="utf-8")
        self.assertIn('class="bit-table"', html)
        rows = len(re.findall(r'<tr class="(?:defined|reserved)">', html))
        self.assertEqual(rows, 8, "字节页没有把 8 位都列出来")
        self.assertIn("TX Disable State", html)
        self.assertIn("Data_Not_Ready", html)

    def test_two_bit_codes_are_split_into_single_bit_nodes(self):
        """两位代码在数据模型里没有「位范围」，只能一位一个节点：两个节点要说清各自的位置。"""
        doc = document()
        byte56 = {bit["bit"]: bit for bit in entry_at(doc, 56)["bits"]}
        self.assertIn("squelch", byte56[3]["name"]["en"].lower())
        self.assertIn("squelch", byte56[2]["name"]["en"].lower())
        self.assertNotEqual(byte56[3]["name"]["en"], byte56[2]["name"]["en"])
        self.assertIn("high bit", byte56[3]["name"]["en"].lower())
        self.assertIn("low bit", byte56[2]["name"]["en"].lower())
        byte114 = {bit["bit"]: bit for bit in entry_at(doc, 114)["bits"]}
        self.assertIn("RATE=HIGH", byte114[7]["name"]["zh"])
        self.assertIn("RATE=LOW", byte114[3]["name"]["zh"])
        # 同一组高 4 位（或低 4 位）的四个节点必须靠位权区分，否则页面上四位写成同一句话。
        names = [byte114[number]["name"]["zh"] for number in (7, 6, 5, 4)]
        self.assertEqual(len(set(names)), 4)


class A2hChecksumTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build()

    def test_cc_dmi_rule_is_declared(self):
        rules = {rule["id"]: rule for rule in document()["checksums"]}
        self.assertIn("cc-dmi", rules)
        rule = rules["cc-dmi"]
        self.assertEqual((rule["start"], rule["end"], rule["target"]), (0, 94, 95))
        self.assertEqual(rule["algorithm"], "sum-low8")
        self.assertIn("CC_DMI", rule["name"]["zh"])

    def test_checksum_byte_points_at_the_rule(self):
        byte = entry_at(document(), 95)
        self.assertEqual(byte.get("checksumFor"), "cc-dmi")

    def test_checksum_page_names_the_range(self):
        html = (BLOCK_DIR / "95.html").read_text(encoding="utf-8")
        self.assertIn("0x00", html)
        self.assertIn("0x5E", html)
        self.assertIn("CC_DMI", html)


class A2hTableRegistryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build()

    def test_table_4_2_is_generated_from_a2h_data(self):
        registry = json.loads(TABLE_INDEX.read_text(encoding="utf-8"))
        table = next(item for item in registry["tables"] if item["number"] == "4-2")
        self.assertEqual(table["status"], "generated", "A2h 已收录，4-2 不该再标待补")
        self.assertEqual(table.get("generatedFrom"), "a2")
        self.assertNotIn("note", table, "表已收录，旧说明要一起删掉")

    def test_table_page_shows_4_2_as_generated(self):
        copy = json.loads((ROOT / "site" / "i18n.json").read_text(encoding="utf-8"))
        html = (REV_DIR / "tables.html").read_text(encoding="utf-8")
        row = re.search(r'<tr class="generated"><td>.*?data-zh="表 4-2".*?</tr>', html, re.S)
        self.assertIsNotNone(row, "4-2 没有按已生成渲染")
        self.assertIn(copy["tables.status.generated"]["zh"], row.group(0))
        self.assertNotIn(copy["index.pending"]["zh"], row.group(0))

    def test_control_code_tables_cover_defined_and_reserved_codes(self):
        table_dir = A2_FILE.parent / "tables"
        expected = {
            "9-18": ["11xx", "1011"] + [format(value, "04b") for value in range(10, -1, -1)],
            "9-19": ["1xxx"] + [format(value, "04b") for value in range(7, -1, -1)],
        }
        for number, codes in expected.items():
            doc = json.loads((table_dir / ("table-" + number + ".json")).read_text(encoding="utf-8"))
            actual = [row["cells"][0]["en"] for row in doc["sections"][0]["rows"]]
            self.assertEqual(actual, codes)
            address = 114 if number == "9-18" else 115
            self.assertIn(number, entry_at(document(), address)["tableRefs"])
            for row in doc["sections"][0]["rows"]:
                code, meaning, unit = row["cells"]
                if unit["en"] == "dB":
                    self.assertEqual(meaning["en"], f"{int(code['en'], 2)} dB")
                else:
                    self.assertNotEqual(meaning["zh"], meaning["en"])

    def test_table_9_5_projects_exactly_the_28_threshold_fields(self):
        registry = json.loads(TABLE_INDEX.read_text(encoding="utf-8"))
        table = next(item for item in registry["tables"] if item["number"] == "9-5")
        self.assertEqual(table["status"], "generated")
        self.assertEqual(table["generatedFrom"], "a2")
        self.assertEqual(table["generatedFilter"], "tableRefs")
        page = (REV_DIR / "table" / "9-5.html").read_text(encoding="utf-8")
        block = document()
        self.assertEqual(page.count('<section class="table-section">'), 1)
        links = re.findall(r'<td><a href="\.\./a2/(\d+)\.html">', page)
        self.assertEqual([int(value) for value in links], list(range(0, 56, 2)))
        expected = [item for item in block["bytes"] if "9-5" in item.get("tableRefs", [])]
        self.assertEqual([item["address"] for item in expected], list(range(0, 56, 2)))
        self.assertTrue(all(item["length"] == 2 for item in expected))
        for item in expected:
            self.assertIn('href="../a2/%d.html"' % item["address"], page)
            self.assertIn(item["name"]["zh"], page)
            self.assertIn(item["name"]["en"], page)
        for address in (56, 96, 112):
            item = next(item for item in block["bytes"] if item["address"] == address)
            self.assertNotIn(item["name"]["zh"], page)


class A2hRebuildTest(unittest.TestCase):
    def test_data_dir_is_rebuilt_from_source(self):
        result = run("tools/build_data.py", "--check")
        self.assertEqual(
            result.returncode, 0, "data/ 与 data-src/ 不一致：\n%s" % (result.stdout + result.stderr)
        )


if __name__ == "__main__":
    unittest.main()
