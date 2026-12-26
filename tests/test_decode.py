"""实时量的换算：从原始 16 位读数到工程单位。

两个接缝，各有明确分工：
- **转储 → 换算结果**（`tools/decode.py` 的命令行）：证明真实模块的字节确实
  能被换算成 ethtool 打印过的那些数。判据来自转储**同一次会话**里 ethtool
  解出的工程值，不是从公式反推——否则断言与实现同源，永远同真同假。
- **边界向量**（`decode_block` 函数）：规范表 9-2 / 9-3 / 9-4 给出的十六进制
  读数与十进制值，覆盖负温度、满量程与 −128 °C 这三个最容易写错的地方。
"""

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "tools"))

from support import run  # noqa: E402

import check_checksums as check_checksums_module  # noqa: E402
import decode  # noqa: E402
import validate  # noqa: E402
import units as units_module  # noqa: E402

DUMPS = ROOT / "tests" / "fixtures" / "dumps"
FINISAR = DUMPS / "a2-finisar-ftlf8524p2bnv.json"
FS = DUMPS / "a2-fs-sfp28-25gsr-85.json"
EXTERNAL = DUMPS / "a2-synthetic-external.json"

# 每份转储里 ethtool 在同一会话打印过的工程值（`ethtool -m`，紧邻 `hex on`）。
# 转储与打印相隔数秒，读数会漂移，因此容差按「同一次读取」的实际离散给出。
ORACLE = {
    FINISAR: {
        "temperature": (28.99, 0.5),
        "voltage": (3.3044, 0.005),
        "bias-current": (6.904, 0.02),
        "tx-power": (0.3997, 0.02),
        "rx-power": (0.4399, 0.02),
    },
    FS: {
        "temperature": (41.52, 0.5),
        "voltage": (3.3840, 0.005),
        "bias-current": (6.104, 0.02),
        "tx-power": (1.5198, 0.02),
        "rx-power": (1.4392, 0.02),
    },
}


def decoded(path):
    """跑一次命令行，把结果读成 {quantity: 条目}。"""
    result = run("tools/decode.py", "--dump", path, "--json")
    if result.returncode != 0:
        raise AssertionError(
            "decode.py 失败（%s）\nstdout:\n%s\nstderr:\n%s"
            % (result.returncode, result.stdout, result.stderr)
        )
    payload = json.loads(result.stdout)
    return {item["quantity"]: item for item in payload["values"]}


class RealDumpTest(unittest.TestCase):
    """两份真实模块转储：换算结果必须落在 ethtool 打印值的邻域里。"""

    def test_both_dumps_are_present_and_not_synthetic(self):
        for path in (FINISAR, FS):
            with self.subTest(dump=path.name):
                document = json.loads(path.read_text(encoding="utf-8"))
                self.assertFalse(
                    document.get("synthetic", False), "%s 被标成合成数据" % (path.name,)
                )
                self.assertEqual(document["block"], "a2")
                self.assertEqual(len(document["bytes"]), 128)
                self.assertTrue(document.get("sourceUrl"), "缺来源 URL")

    def test_decoded_values_match_the_modules_own_reading(self):
        for path, expected in ORACLE.items():
            with self.subTest(dump=path.name):
                values = decoded(path)
                self.assertEqual(set(values), set(expected))
                for quantity, (oracle, tolerance) in expected.items():
                    with self.subTest(quantity=quantity):
                        actual = values[quantity]["value"]
                        self.assertLessEqual(
                            abs(actual - oracle),
                            tolerance,
                            "%s = %r，ethtool 读的是 %r（容差 %r）"
                            % (quantity, actual, oracle, tolerance),
                        )

    def test_power_is_also_reported_in_dbm(self):
        """交流验收写的是 dBm，规范正文只是 µW；两个都要能取到。"""
        for path in (FINISAR, FS):
            with self.subTest(dump=path.name):
                values = decoded(path)
                for quantity in ("tx-power", "rx-power"):
                    item = values[quantity]
                    self.assertIn("dbm", item)
                    self.assertAlmostEqual(
                        item["dbm"],
                        10 * __import__("math").log10(item["value"]),
                        places=6,
                    )

    def test_raw_reading_is_reported_alongside(self):
        """页面要同时显示原始值与解读值，命令行先保证两者都在。"""
        values = decoded(FINISAR)
        self.assertEqual(values["temperature"]["raw"], 0x1D3B)
        self.assertEqual(values["voltage"]["raw"], 0x80F8)
        self.assertEqual(values["bias-current"]["raw"], 0x0D7B)


class SpecificationVectorTest(unittest.TestCase):
    """规范表格里的十六进制读数 -> 十进制值，逐条对照。"""

    # 表 9-2：16 位有符号二进制补码温度，LSB 1/256 °C。
    TEMPERATURE = [
        (0x7FFF, 127.996),
        (0x7D00, 125.000),
        (0x1900, 25.000),
        (0x0101, 1.004),
        (0x0100, 1.000),
        (0x00FF, 0.996),
        (0x0001, 0.004),
        (0x0000, 0.000),
        (0xFFFF, -0.004),
        (0xFF00, -1.000),
        (0xE700, -25.000),
        (0xD800, -40.000),
        (0x8001, -127.996),
    ]

    # 表 9-3 / 9-4：TEC 电流，16 位有符号，LSB 0.1 mA。
    TEC = [
        (0x7FFF, 3276.7),
        (0x7D00, 3200.0),
        (0x1900, 640.0),
        (0x0101, 25.7),
        (0x0100, 25.6),
        (0x00FF, 25.5),
        (0x0001, 0.1),
        (0x0000, 0.0),
        (0xFFFF, -0.1),
        (0xFF00, -25.6),
        (0xE700, -640.0),
        (0xD800, -1024.0),
        (0x8001, -3276.7),
        (0x8000, -3276.8),
    ]

    def test_temperature_vectors_through_the_calibration_path(self):
        """温度向量要真的走 calibrated_scale，而不是只测那一步除法。

        恒等常数（斜率 1、偏移 0）下，结果必须与表 9-2 逐条相符——
        负温度与 −128 °C 这两端最容易在「先取符号还是先乘」上翻掉。
        """
        identity = {at: 0 for at in range(56, 96)}
        identity.update({76: 1, 77: 0, 80: 1, 81: 0, 84: 1, 85: 0, 88: 1, 89: 0})
        formats = decode.load_formats()
        for raw, expected in self.TEMPERATURE:
            with self.subTest(raw=hex(raw)):
                self.assertEqual(
                    round(
                        decode.calibrated_scale(
                            "temperature", raw, "signed", 256, identity, formats
                        ),
                        3,
                    ),
                    expected,
                )

    def test_temperature_vectors(self):
        # 表 9-2 的十进制列按三位小数给出（1/256 的步进是 0.00390625，表里
        # 写作 0.004），所以断言也按表给的精度比较，不去追表外的位数。
        for raw, expected in self.TEMPERATURE:
            with self.subTest(raw=hex(raw)):
                self.assertEqual(round(decode.units.scaled(raw, "signed", 256), 3), expected)

    def test_signed_format_vectors_from_the_tec_tables(self):
        """表 9-3 / 9-4 覆盖 16 位有符号格式的整个量程，包括 −3276.8 这一端。

        本项目不换算 TEC 电流（不属 #7 的五个量，106-109 也没有 encoding），
        但这两张表是规范里唯一把有符号格式写到满量程的向量；温度用的正是同一个
        格式，所以这里测的是「格式」而不是「TEC 功能」。
        """
        path = ROOT / "data" / "sff-8472" / "rev-12.4" / "tables" / "table-9-3.json"
        lsb = json.loads(path.read_text(encoding="utf-8"))["format"]["lsb"]
        self.assertEqual(lsb, 0.1)
        for raw, expected in self.TEC:
            with self.subTest(raw=hex(raw)):
                self.assertAlmostEqual(
                    decode.units.scaled(raw, "signed", 1 / lsb), expected, places=6
                )

    def test_optical_power_saturates_at_both_ends(self):
        """光功率是无符号的，两端都不能溢出成负数。"""
        self.assertAlmostEqual(decode.units.scaled(0x0000, "unsigned", 10000), 0.0)
        self.assertAlmostEqual(decode.units.scaled(0xFFFF, "unsigned", 10000), 6.5535, places=6)
        self.assertAlmostEqual(
            decode.units.scaled(0x0001, "unsigned", 10000), 0.0001, places=6
        )

    def test_voltage_and_bias_full_scale(self):
        self.assertAlmostEqual(decode.units.scaled(0xFFFF, "unsigned", 10000), 6.5535)
        self.assertAlmostEqual(decode.units.scaled(0xFFFF, "unsigned", 500), 131.07, places=6)


class RealDumpCoverageTest(unittest.TestCase):
    """两份真实转储提供的证据强度，本身也要被检查。"""

    def test_real_dumps_are_the_ones_the_page_cites(self):
        """页面说的是「内部校准的示例」，真实转储则是验证来源；
        README 里点名的两份转储必须确实存在且能解出五个量。"""
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for name, path in (
            ("FTLF8524P2BNV", FINISAR),
            ("SFP28-25GSR-85", FS),
        ):
            with self.subTest(module=name):
                self.assertIn(name, readme)
                values = decoded(path)
                self.assertEqual(len(values), 5)

    def test_both_real_modules_use_internal_calibration_constants(self):
        """两份真实转储的斜率都是 1、偏移都是 0，等价于内部校准。

        这不是巧合，而是事实记录：它们证明不了外部校准那条算式，
        所以那份合成 fixture 才有存在的必要。这条断言同时防止有人把
        「真实转储已验证全部路径」当成结论。
        """
        for path in (FINISAR, FS):
            with self.subTest(dump=path.name):
                _, values = check_checksums_module.load_dump(path)
                for at in (76, 80, 84, 88):
                    self.assertEqual(values[at], 1, "斜率应为 1")
                    self.assertEqual(values[at + 1], 0, "斜率小数部分应为 0")
                for at in (78, 82, 86, 90):
                    self.assertEqual(values[at], 0)
                    self.assertEqual(values[at + 1], 0, "偏移应为 0")


class MalformedDumpTest(unittest.TestCase):
    """转储不完整时要给出说得清的错，而不是一段 traceback。"""

    def test_truncated_dump_fails_without_a_traceback(self):
        document = json.loads(FINISAR.read_text(encoding="utf-8"))
        del document["bytes"]["97"]  # 温度的低字节
        truncated = ROOT / ".tmp-decode-truncated.json"
        truncated.write_text(json.dumps(document), encoding="utf-8")
        try:
            result = run("tools/decode.py", "--dump", truncated)
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("Traceback", result.stderr)
            self.assertIn("97", result.stderr + result.stdout)
            self.assertIn("0x61", result.stderr + result.stdout)
        finally:
            truncated.unlink()

    def test_broken_checksum_reports_the_address(self):
        """校验和不符时要说清是哪条规则、哪个地址，而不是只说「不符」。"""
        document = json.loads(FINISAR.read_text(encoding="utf-8"))
        document["bytes"]["95"] = 0x00  # CC_DMI 被改坏
        broken = ROOT / ".tmp-decode-broken.json"
        broken.write_text(json.dumps(document), encoding="utf-8")
        try:
            result = run("tools/decode.py", "--dump", broken)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("95", result.stdout + result.stderr)
            self.assertIn("0x5F", result.stdout + result.stderr)
            self.assertIn("CC_DMI", result.stdout + result.stderr)
        finally:
            broken.unlink()


class CalibrationConstantTest(unittest.TestCase):
    """校准常数本身的格式：表 9-7 斜率、表 9-8 偏移、表 9-10 浮点。"""

    # 表 9-7：8.8 无符号定点，二进制小数点在两字节之间。
    SLOPE = [
        (0x00, 0x00, 0.0),
        (0x00, 0x01, 1 / 256),
        (0x01, 0x00, 1.0),
        (0x01, 0x08, 1.03125),
        (0x01, 0xFF, 1.99609375),
        (0x02, 0x00, 2.0),
        (0xFF, 0xFE, 255.9921875),
        (0xFF, 0xFF, 255.99609375),
    ]

    # 表 9-8：16 位有符号二进制补码。
    OFFSET = [
        (0x7F, 0xFF, 32767),
        (0x00, 0x03, 3),
        (0x00, 0x02, 2),
        (0x00, 0x01, 1),
        (0x00, 0x00, 0),
        (0xFF, 0xFF, -1),
        (0xFF, 0xFE, -2),
        (0xFF, 0xFD, -3),
        (0x80, 0x00, -32768),
    ]

    def test_slope_vectors(self):
        for high, low, expected in self.SLOPE:
            with self.subTest(raw="%02X %02X" % (high, low)):
                self.assertEqual(round(decode.slope(high, low), 6), round(expected, 6))

    def test_offset_vectors(self):
        for high, low, expected in self.OFFSET:
            with self.subTest(raw="%02X %02X" % (high, low)):
                self.assertEqual(decode.offset(high, low), expected)

    def test_float32_vectors(self):
        """表 9-10 的字节排列：高字节在前，S EEEE EEEE MMM…。"""
        self.assertEqual(decode.float32([0x3F, 0x80, 0x00, 0x00]), 1.0)
        self.assertEqual(decode.float32([0x3F, 0x00, 0x00, 0x00]), 0.5)
        self.assertEqual(decode.float32([0x00, 0x00, 0x00, 0x00]), 0.0)
        self.assertEqual(decode.float32([0x3E, 0x80, 0x00, 0x00]), 0.25)

    def test_table_format_metadata_is_readable_and_drives_decode(self):
        formats = decode.load_formats()
        self.assertEqual(formats["9-1"]["lsb"], 1 / 256)
        self.assertEqual(formats["9-7"]["fractionBits"], 8)
        self.assertEqual(formats["9-8"]["widthBits"], 16)
        self.assertEqual(formats["9-9"]["kind"], "ieee754-binary32")
        self.assertEqual(
            formats["9-6"]["linear"],
            [
                {"quantity": "temperature", "slope": 84, "offset": 86},
                {"quantity": "voltage", "slope": 88, "offset": 90},
                {"quantity": "bias-current", "slope": 76, "offset": 78},
                {"quantity": "tx-power", "slope": 80, "offset": 82},
            ],
        )
        self.assertEqual(formats["9-6"]["rxPowerCoefficients"], [56, 60, 64, 68, 72])
        values = {84: 0x01, 85: 0x08, 86: 0xFF, 87: 0xFF}
        self.assertAlmostEqual(
            decode.calibrated_scale("temperature", 0x0100, "unsigned", 256, values, formats),
            (1.03125 * 256 - 1) / 256,
        )

        # 改变地址后换算值必须跟着变，防止解码器仍从固定地址读取。
        formats["9-6"]["linear"][0]["slope"] = 88
        values.update({88: 2, 89: 0})
        self.assertEqual(
            decode.calibrated_scale("temperature", 256, "signed", 256, values, formats),
            (2 * 256 - 1) / 256,
        )

    def test_invalid_calibration_metadata_is_rejected(self):
        table_dir = ROOT / "data" / "sff-8472" / "rev-12.4" / "tables"
        for number, key, value in (
            ("9-1", "lsb", 0),
            ("9-7", "fractionBits", 16),
            ("9-8", "widthBits", 32),
            ("9-9", "widthBits", 16),
        ):
            doc = json.loads((table_dir / f"table-{number}.json").read_text(encoding="utf-8"))
            doc["format"][key] = value
            with self.subTest(number=number):
                self.assertTrue(validate.table_file_errors(doc))
        for key, value in (("quantity", "voltage"), ("offset", 84), ("slope", 128)):
            doc = json.loads((table_dir / "table-9-6.json").read_text(encoding="utf-8"))
            doc["calibrationMap"]["linear"][0][key] = value
            with self.subTest(key=key):
                self.assertTrue(validate.table_file_errors(doc))

    def test_binary32_byte_spans_match_bit_ranges(self):
        path = ROOT / "data" / "sff-8472" / "rev-12.4" / "tables" / "table-9-9.json"
        bits, spans = json.loads(path.read_text(encoding="utf-8"))["sections"][0]["rows"]
        for lang in ("zh", "en"):
            for index, expected in enumerate(("31", "30-23", "22-0"), 1):
                self.assertEqual(bits["cells"][index][lang], expected)
                byte_span = "-".join(str(int(bit) // 8) for bit in expected.split("-"))
                self.assertEqual(spans["cells"][index][lang], byte_span)

    def test_structured_bit_weight_tables_cover_both_bytes(self):
        table_dir = ROOT / "data" / "sff-8472" / "rev-12.4" / "tables"
        expected = {
            "9-1": (96, ["sign", "64", "32", "16", "8", "4", "2", "1", "1/2", "1/4", "1/8", "1/16", "1/32", "1/64", "1/128", "1/256"]),
            "9-3": (108, ["sign", "1638.4", "819.2", "409.6", "204.8", "102.4", "51.2", "25.6", "12.8", "6.4", "3.2", "1.6", "0.8", "0.4", "0.2", "0.1"]),
        }
        for number, (start, weights) in expected.items():
            doc = json.loads((table_dir / ("table-" + number + ".json")).read_text(encoding="utf-8"))
            rows = doc["sections"][0]["rows"]
            self.assertEqual(len(rows), 16)
            self.assertEqual([row["cells"][3]["en"] for row in rows], weights)
            self.assertEqual([int(row["cells"][1]["en"]) for row in rows[:8]], [start] * 8)
            self.assertEqual([int(row["cells"][1]["en"]) for row in rows[8:]], [start + 1] * 8)

    def test_structured_example_rows_match_the_format_decoders(self):
        table_dir = ROOT / "data" / "sff-8472" / "rev-12.4" / "tables"
        slope_doc = json.loads((table_dir / "table-9-7.json").read_text(encoding="utf-8"))
        offset_doc = json.loads((table_dir / "table-9-8.json").read_text(encoding="utf-8"))
        slope_rows = slope_doc["sections"][0]["rows"]
        offset_rows = offset_doc["sections"][0]["rows"]
        self.assertEqual(len(slope_rows), 8)
        self.assertEqual(len(offset_rows), 9)
        for row in slope_rows:
            decimal, msb, lsb, high_hex, low_hex = [cell["en"] for cell in row["cells"]]
            high, low = int(msb, 2), int(lsb, 2)
            self.assertEqual((high, low), (int(high_hex, 16), int(low_hex, 16)))
            self.assertAlmostEqual(decode.slope(high, low), float(decimal), delta=0.00011)
        for row in offset_rows:
            decimal, msb, lsb, high_hex, low_hex = [cell["en"] for cell in row["cells"]]
            high, low = int(msb, 2), int(lsb, 2)
            self.assertEqual((high, low), (int(high_hex, 16), int(low_hex, 16)))
            expected = int(decimal)
            self.assertEqual(decode.offset(high, low), expected)

    def test_slope_and_offset_are_not_identity_by_accident(self):
        """真实转储的常数恰好都是 1 与 0；没有非恒等用例就分不出是否真做了乘法。"""
        values = decoded(EXTERNAL)
        identity = decoded(FINISAR)
        self.assertNotEqual(
            values["temperature"]["value"],
            identity["temperature"]["value"],
            "外部校准用例的换算值和直接除法一样，说明算式没被真正执行",
        )


class ExternalCalibrationTest(unittest.TestCase):
    """外部校准：值 = (斜率 × 读数 + 偏移) ÷ LSB；接收功率用 4 次多项式。

    这份转储是合成的（真实转储的常数都是 1.0 / 0，跑不到这条路径），
    常数按规范表 9-6 的布局摆好，期望值由公式笔算得出。
    """

    # 期望值直接用算式写出来，不写四舍五入后的小数——写死的小数会把断言
    # 的精度悄悄绑到我手算的位数上。常数取值见 fixtures 的 note。
    EXPECTED = {
        "temperature": (1.03125 * 7483 + 100) / 256,
        "voltage": (0.9375 * 33016 - 256) / 10000,
        "bias-current": (1.03125 * 3451 + 100) / 500,
        "tx-power": (0.9765625 * 3996 - 20) / 10000,
        "rx-power": (0.5 * 4404 + 1.0) / 10000,
    }

    def test_external_fixture_is_marked_synthetic(self):
        document = json.loads(EXTERNAL.read_text(encoding="utf-8"))
        self.assertTrue(document.get("synthetic"))
        # 合成数据必须自己说清哪部分是编的，读的人才知道该信到什么程度。
        self.assertIn("56-91", document["note"])

    def test_each_quantity_uses_its_own_slope_and_offset(self):
        values = decoded(EXTERNAL)
        for quantity, expected in self.EXPECTED.items():
            with self.subTest(quantity=quantity):
                self.assertAlmostEqual(values[quantity]["value"], expected, places=6)

    def test_received_power_uses_the_whole_polynomial(self):
        """只保留 Rx_PWR(1) 与 Rx_PWR(0) 时，结果应等于 0.5·N + 1（µW）。"""
        values = decoded(EXTERNAL)
        self.assertAlmostEqual(
            values["rx-power"]["value"], (0.5 * 4404 + 1.0) / 10000, places=9
        )

    def test_calibration_is_not_skipped_for_extremes(self):
        """斜率不为 1 时，负温度仍然按补码先取符号再乘，顺序错了会翻符号。"""
        self.assertAlmostEqual(
            (1.03125 * units_module.signed(0xE700) + 100) / 256, -25.390625, places=6
        )
        # 0xE700 是 −6400 / 256 = −25 °C；若先当无符号再除，会得到 +101.246。
        self.assertAlmostEqual(units_module.signed(0xE700) / 256.0, -25.0, places=6)


if __name__ == "__main__":
    unittest.main()
