"""把 A2h 的实时诊断量从原始 16 位读数换算成工程单位。

换算不只除以 LSB：规范 9.3 的公式是「斜率 × 读数 + 偏移」，斜率和偏移放在
A2h 字节 56-91。对「内部校准」器件斜率恒为 1、偏移恒为 0，除法恰好等价；
对外部校准器件两者都不为 1，只做除法会算错。所以这里一律按公式走，
内部校准只是它的一个特例，而不是另一条代码路径。

接收光功率是 4 次多项式（系数是 IEEE-754 单精度浮点），其余四个是一次式。

输入是一份转储（`ethtool -m ... hex on` 的原始字节）加上 `data/` 里的字段
定义；字段定义只提供「哪个地址是什么量、LSB 是多少、有没有符号」，模块自己
的校准常数从转储里读。换算前先按数据块声明的规则校验校验和：校验和不符的
转储说明字节已经不可信，此时算出来的任何数都不值得看。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import check_checksums
import units
import validate
from units import dbm, float32, offset, slope

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA = ROOT / "data"

for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="replace")


def load_formats(data_dir=DEFAULT_DATA, spec="sff-8472", revision="12.4"):
    """仅加载五种实时量所需的格式与地址表，TEC 电流不参与换算。"""
    table_dir = Path(data_dir) / spec / ("rev-" + revision) / "tables"
    schema, problems = validate.load_schema(validate.DEFAULT_SCHEMA / validate.TABLE_SCHEMA)
    if problems:
        fail(problems[0])
    formats = {}
    for number in ("9-1", "9-6", "9-7", "9-8", "9-9"):
        path = table_dir / f"table-{number}.json"
        try:
            table = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            fail(f"无法读取表 {number} 的编码元数据：{exc}")
        errors = validate.validate(table, schema) or validate.table_file_errors(table)
        if errors:
            fail(f"表 {number}：{errors[0]}")
        if (table["spec"], table["revision"], table["number"]) != (spec, revision, number):
            fail(f"表 {number} 的协议、版本或表号与路径不一致")
        key = "calibrationMap" if number == "9-6" else "format"
        if key not in table:
            fail(f"表 {number} 缺少 {key}")
        formats[number] = table[key]
    return formats


def read_bytes(values, start, length):
    """按地址取出连续若干字节；转储是 {地址: 值}，不能直接切片。"""
    return [values[start + index] for index in range(length)]


def rx_polynomial(raw, values, float_format, coefficient_addresses):
    """Rx_PWR(µW) = Σ Rx_PWR(n) × 读数^n，n 从 4 到 0。"""
    total = 0.0
    for power, start in enumerate(coefficient_addresses):
        exponent = 4 - power
        coefficient = float32(
            read_bytes(values, start, 4), float_format["byteOrder"]
        )
        total += coefficient * (raw**exponent)
    return total


def calibrated_scale(quantity, raw, encoding, divisor, values, formats=None):
    """斜率 × 读数 + 偏移，再除以 LSB；接收功率用多项式。"""
    ad = units.scaled(raw, encoding, 1)
    if formats is None:
        formats = load_formats()
    calibration_map = formats["9-6"]
    if quantity == "rx-power":
        return rx_polynomial(
            ad, values, formats["9-9"], calibration_map["rxPowerCoefficients"]
        ) / divisor
    if quantity == "temperature":
        divisor = 1.0 / formats["9-1"]["lsb"]
    field = next(
        (
            item
            for item in calibration_map["linear"]
            if item["quantity"] == quantity
        ),
        None,
    )
    if field is None:
        fail("表 9-6 未声明 %s 的校准地址" % quantity)
    s = slope(
        values[field["slope"]],
        values[field["slope"] + 1],
        formats["9-7"]["fractionBits"],
    )
    o = offset(
        values[field["offset"]],
        values[field["offset"] + 1],
        formats["9-8"]["widthBits"],
    )
    return (s * ad + o) / divisor


def fail(message):
    """说清哪里错了就退出：不把 traceback 丢给使用者（同 tools/build.py）。"""
    raise SystemExit("解码失败：" + message)


def missing_addresses(document, values):
    """转储里缺了哪些地址。缺字节就不该再往下算。

    覆盖规则保证 data/ 里每个地址都有归属，所以「size 内的地址都在」
    等价于「没有缺字节」。
    """
    return [address for address in range(document["size"]) if address not in values]


def checksum_problems(document, values):
    """按数据块自己声明的规则校验，返回问题列表。

    失败信息必须带地址：只说「CC_DMI 不符」，使用者还得自己回去数
    是哪两处字节对不上。
    """
    problems = []
    for rule in document.get("checksums", []):
        compute = check_checksums.ALGORITHMS.get(rule["algorithm"])
        target = rule["target"]
        if compute is None:
            problems.append(
                "规则 %r（地址 %d / 0x%02X）的算法 %r 未知"
                % (rule["id"], target, target, rule["algorithm"])
            )
            continue
        span = range(rule["start"], rule["end"] + 1)
        absent = [address for address in span if address not in values]
        if absent:
            problems.append(
                "%s（地址 %d / 0x%02X）无法校验，转储缺字节 %s"
                % (
                    rule["name"]["zh"],
                    target,
                    target,
                    "、".join("0x%02X" % (address,) for address in absent),
                )
            )
            continue
        expected = compute([values[address] for address in span])
        actual = values.get(target)
        if expected != actual:
            problems.append(
                "%s（地址 %d / 0x%02X）不符：期望 %d，转储中为 %r"
                % (rule["name"]["zh"], target, target, expected, actual)
            )
    return problems


def decode_block(document, values, formats=None):
    """逐条换算带 encoding 的字段，返回按地址排序的结果。"""
    items = []
    for byte in sorted(document["bytes"], key=lambda item: item["address"]):
        encoding = byte.get("encoding")
        if not encoding:
            continue
        address = byte["address"]
        if address not in values:
            raise SystemExit("转储缺地址 %d" % (address,))
        raw = (values[address] << 8) | values[address + 1]
        divisor = encoding["divisor"]
        value = calibrated_scale(
            encoding["quantity"], raw, encoding["raw"], divisor, values, formats
        )
        item = {
            "address": address,
            "quantity": encoding["quantity"],
            "unit": encoding["unit"],
            "raw": raw,
            "value": value,
        }
        if encoding.get("dbm"):
            item["dbm"] = dbm(value)
        items.append(item)
    return items


def decode(data_dir, dump_path):
    dump, values = check_checksums.load_dump(dump_path)
    spec = dump.get("spec", "sff-8472")
    revision = dump.get("revision", "12.4")
    block = dump.get("block", "a0")
    document = check_checksums.find_block(data_dir, spec, revision, block)
    absent = missing_addresses(document, values)
    if absent:
        fail(
            "转储缺 %d 个字节（%s…），无法换算"
            % (
                len(absent),
                "、".join(
                    "%d / 0x%02X" % (address, address) for address in absent[:8]
                ),
            )
        )
    problems = checksum_problems(document, values)
    formats = None
    if not problems and any(byte.get("encoding") for byte in document["bytes"]):
        formats = load_formats(data_dir, spec, revision)
    label = dump.get("label") or Path(dump_path).name
    return {
        "label": label,
        "block": block,
        "synthetic": bool(dump.get("synthetic", False)),
        "checksums": problems,
        "values": [] if problems else decode_block(document, values, formats),
    }


def render_text(payload):
    lines = [payload["label"]]
    if payload["synthetic"]:
        lines.append("注意：这是合成转储，不代表任何真实模块。")
    if payload["checksums"]:
        for problem in payload["checksums"]:
            lines.append("校验失败：" + problem)
        return "\n".join(lines)
    lines.append("%-8s %-14s %-10s %10s %14s" % ("地址", "量", "单位", "原始值", "换算值"))
    for item in payload["values"]:
        shown = "%g" % item["value"]
        if "dbm" in item:
            shown += " (%s dBm)" % (
                "−∞" if item["dbm"] is None else "%.2f" % item["dbm"]
            )
        lines.append(
            "0x%02X     %-14s %-10s %10d %14s"
            % (item["address"], item["quantity"], item["unit"], item["raw"], shown)
        )
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="把 A2h 实时诊断量换算成工程单位")
    parser.add_argument("--dump", required=True, help="转储 JSON 文件")
    parser.add_argument("--data", default=str(DEFAULT_DATA), help="数据目录，默认 data/")
    parser.add_argument("--json", action="store_true", help="输出 JSON 而不是表格")
    args = parser.parse_args(argv)

    payload = decode(args.data, args.dump)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(render_text(payload))
    return 1 if payload["checksums"] else 0


if __name__ == "__main__":
    sys.exit(main())
