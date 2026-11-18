"""实时诊断量在页面上的呈现：原始读数与换算值并排。

接缝是构建产物 `dist/`：页面里必须同时出现原始 16 位读数与工程单位，
两者都来自 `data/` 的 encoding 声明，而不是模板里写死的数字。

这些断言刻意盯着**渲染出来的 HTML**而不是内部函数：双语节点的嵌套、占位符
二次转义、同一段文案重复出现，都只在成形的标记里看得见，在数据层一切正常。
"""

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from support import build  # noqa: E402

DIST = ROOT / "dist"
BLOCK_DIR = DIST / "sff-8472" / "12.4" / "a2"

# 五个量所在的首地址，以及页面上必须出现的单位与 LSB。
QUANTITIES = {
    "96": ("°C", "1/256"),
    "98": ("V", "100 µV"),
    "100": ("mA", "2 µA"),
    "102": ("dBm", "0.1 µW"),
    "104": ("dBm", "0.1 µW"),
}

SECTION = re.compile(r'<section class="encoding">.*?</section>', re.S)
# 双语节点把同一段文字同时放进 data-zh 属性和可见的 span 里——读者只看得见
# 后者，所以统计重复要数可见文本，不能数原始标记。
VISIBLE = re.compile(
    r'<span class="i18n-(?:zh|en)" lang="[^"]+">(.*?)</span>', re.S
)


def page(address):
    return (BLOCK_DIR / ("%s.html" % (address,))).read_text(encoding="utf-8")


def encoding_section(address):
    match = SECTION.search(page(address))
    return match.group(0) if match else ""


def visible_text(address):
    return "\n".join(VISIBLE.findall(encoding_section(address)))


class RealtimePageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build()

    def test_each_page_shows_raw_and_engineering_value(self):
        for address, (unit, lsb) in QUANTITIES.items():
            with self.subTest(address=address):
                section = encoding_section(address)
                self.assertTrue(section, "地址 %s 没有换算区块" % (address,))
                self.assertIn(unit, section)
                self.assertIn(lsb, section)
                self.assertIn("原始 16 位读数", section)
                self.assertIn("换算值", section)
                self.assertIn("Raw 16-bit reading", section)

    def test_temperature_page_states_the_signed_format(self):
        """温度最容易写错：必须写明有符号二进制补码，负温度才不会被读成正数。"""
        section = encoding_section("96")
        self.assertIn("有符号二进制补码", section)
        self.assertIn("two&#x27;s complement", section)
        self.assertIn("−128", section)

    def test_power_pages_report_dbm_besides_the_native_unit(self):
        for address in ("102", "104"):
            with self.subTest(address=address):
                section = encoding_section(address)
                self.assertIn("dBm", section)
                self.assertIn("0.1 µW", section)
                self.assertIn("log₁₀", section)

    def test_no_placeholder_leaks_into_the_markup(self):
        """占位符没被填掉就会原样出现在页面上；这是最容易漏的一类错。"""
        for address in QUANTITIES:
            with self.subTest(address=address):
                section = encoding_section(address)
                self.assertNotRegex(section, r"\{\w+\}", "占位符没填：%s" % (address,))

    def test_markup_is_not_double_escaped(self):
        """把已经成形的双语节点再转义一次，读者会看到一片 &lt;span。"""
        for address in QUANTITIES:
            with self.subTest(address=address):
                section = encoding_section(address)
                for bad in ("&lt;span", "&amp;lt;", "data-zh=&quot;"):
                    self.assertNotIn(bad, section, "转义了两遍：%r" % (bad,))

    def test_each_line_appears_once(self):
        """同一句话重复两遍，说明中英两版被各拼了一次（各拼一次就成双）。"""
        for address in QUANTITIES:
            with self.subTest(address=address):
                text = visible_text(address)
                for phrase in ("内部校准器件", "外部校准器件"):
                    expected = 1 if address != "104" else 0
                    self.assertEqual(
                        text.count(phrase),
                        expected,
                        "%s 在地址 %s 的可见文本里出现了 %d 次"
                        % (phrase, address, text.count(phrase)),
                    )
                if address == "104":
                    self.assertIn("4 次多项式", text)

    def test_no_visible_line_repeats(self):
        """一行字读起来重复，多半是把同一个键既当标签又当内容用了。"""
        for address in QUANTITIES:
            with self.subTest(address=address):
                lines = [
                    line.strip()
                    for line in visible_text(address).split("\n")
                    if line.strip()
                ]
                self.assertEqual(
                    len(lines),
                    len(set(lines)),
                    "地址 %s 有重复行：%s"
                    % (address, [line for line in lines if lines.count(line) > 1]),
                )

    def test_encoding_section_is_absent_from_non_numeric_pages(self):
        """状态/控制字节不是「一个数」，不该凭空给出换算区块。"""
        html = page("110")
        self.assertNotIn('class="encoding"', html)

    def test_non_first_address_of_a_field_has_no_second_copy(self):
        """0x61 是温度的低字节；同样的公式不该在低字节再讲一遍。"""
        html = page("97")
        self.assertNotIn('class="encoding"', html)

    def test_pages_show_a_worked_example(self):
        """「同时展示原始值与解读值」要有具体的一对，不能只说公式。"""
        expected = {
            "96": ("6400", "25"),
            "98": ("34272", "3.4272"),
            "100": ("4344", "8.688"),
            "102": ("10000", "1"),
            "104": ("10000", "1"),
        }
        for address, (raw, value) in expected.items():
            with self.subTest(address=address):
                section = encoding_section(address)
                self.assertIn(raw, section, "没有给出原始读数示例 %s" % (raw,))
                self.assertIn(value, section, "没有给出换算值示例 %s" % (value,))

    def test_worked_example_is_arithmetically_true(self):
        """示例里的换算值必须等于同一份算术算出来的结果，不许手抄。"""
        import sys as _sys

        _sys.path.insert(0, str(ROOT / "tools"))
        import units

        cases = {
            "96": (6400, "signed", 256),
            "98": (34272, "unsigned", 10000),
            "100": (4344, "unsigned", 500),
            "102": (10000, "unsigned", 10000),
            "104": (10000, "unsigned", 10000),
        }
        for address, (raw, encoding, divisor) in cases.items():
            with self.subTest(address=address):
                expected = units.format_value(units.scaled(raw, encoding, divisor))
                self.assertIn(
                    expected,
                    encoding_section(address),
                    "示例值 %s 与算术结果 %s 不符" % (address, expected),
                )

    def test_pages_say_which_calibration_the_module_uses(self):
        """内外部校准决定换算走哪条式子，读者必须知道该看哪一条。"""
        for address in QUANTITIES:
            with self.subTest(address=address):
                section = encoding_section(address)
                self.assertIn("A0h 字节 92", section, "没说清校准位在哪")
                self.assertIn("比特 4", section, "没给出外部校准位的位号")

    def test_pages_are_bilingual(self):
        for address in QUANTITIES:
            with self.subTest(address=address):
                section = encoding_section(address)
                self.assertIn('data-zh="', section)
                self.assertIn('data-en="', section)


if __name__ == "__main__":
    unittest.main()
