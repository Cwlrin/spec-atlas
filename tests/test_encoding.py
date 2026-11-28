"""编码元数据：每个数值字节声明自己怎么从原始 16 位换算成工程单位。

接缝是构建产物：`data/` 里的条目必须带 encoding，schema 必须认这些字段，
缺字段或字段不完整要在 `tools/build.py` 之前就被 `tools/validate.py` 拦下。
换算的**算术**不在这里测——那是 `tools/decode.py` 的接缝。
"""

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from support import build, load_block, run  # noqa: E402

DATA = ROOT / "data" / "sff-8472" / "rev-12.4"
A2_FILE = DATA / "a2.json"

# 规范 9.3 明确定义的五个内部校准量；A2h 上的地址与 LSB 都来自规范正文。
EXPECTED = {
    96: ("temperature", "celsius", "signed", 256),
    98: ("voltage", "volt", "unsigned", 10000),
    100: ("bias-current", "milliampere", "unsigned", 500),
    102: ("tx-power", "milliwatt", "unsigned", 10000),
    104: ("rx-power", "milliwatt", "unsigned", 10000),
}


def entry(address):
    for byte in load_block(A2_FILE)["bytes"]:
        if byte["address"] <= address < byte["address"] + byte.get("length", 1):
            return byte
    raise AssertionError("地址 %d 没有条目" % (address,))


class EncodingMetadataTest(unittest.TestCase):
    def test_every_numeric_field_declares_its_encoding(self):
        for address, (quantity, unit, encoding, divisor) in EXPECTED.items():
            with self.subTest(address=address):
                byte = entry(address)
                self.assertIn("encoding", byte, "地址 %d 没有 encoding" % (address,))
                self.assertEqual(
                    {
                        "quantity": byte["encoding"]["quantity"],
                        "unit": byte["encoding"]["unit"],
                        "raw": byte["encoding"]["raw"],
                        "divisor": byte["encoding"]["divisor"],
                    },
                    {
                        "quantity": quantity,
                        "unit": unit,
                        "raw": encoding,
                        "divisor": divisor,
                    },
                )

    def test_encoding_is_only_on_whole_numbers(self):
        """位域字节与校验和字节不许带 encoding：它们不是「一个数」。"""
        offenders = [
            byte["address"]
            for byte in load_block(A2_FILE)["bytes"]
            if "encoding" in byte and (byte.get("bits") or byte.get("checksumFor"))
        ]
        self.assertEqual(offenders, [])

    def test_schema_rejects_incomplete_encoding(self):
        """少一个必需字段就要被校验器拦下，而不是等到渲染时 KeyError。"""
        source = (ROOT / "data-src" / "sff-8472" / "rev-12.4" / "a2.json").read_text(
            encoding="utf-8"
        )
        document = json.loads(source)
        target = next(byte for byte in document["bytes"] if byte["address"] == 96)
        del target["encoding"]["divisor"]

        broken = ROOT / ".tmp-encoding" / "sff-8472" / "rev-12.4"
        broken.mkdir(parents=True, exist_ok=True)
        (broken / "a2.json").write_text(
            json.dumps(document, ensure_ascii=False), encoding="utf-8"
        )
        try:
            result = run(
                "tools/build.py",
                "--data",
                ROOT / ".tmp-encoding",
                "--dist",
                ROOT / ".tmp-encoding-dist",
            )
            self.assertNotEqual(result.returncode, 0, "缺 divisor 竟然构建成功")
            self.assertIn("divisor", result.stderr + result.stdout)
        finally:
            for path in (ROOT / ".tmp-encoding", ROOT / ".tmp-encoding-dist"):
                if path.exists():
                    import shutil

                    shutil.rmtree(path)


if __name__ == "__main__":
    unittest.main()
