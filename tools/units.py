"""读数的数值换算：纯算术，不碰文件、不碰命令行。

页面要写出「读数 X 换算为 Y」，命令行要把整份转储解出来，两处必须给出同一个
数——否则页面上那个示例就是一句没人核对过的说法。所以算术只在这里写一遍，
两边都从这里取。
"""

from __future__ import annotations

import math
import struct


def signed(raw):
    """16 位有符号二进制补码（表 9-2 / 9-3 / 9-8）。"""
    return raw - 0x10000 if raw >= 0x8000 else raw


def unsigned(raw):
    return raw & 0xFFFF


def slope(high, low):
    """8.8 无符号定点：二进制小数点在两字节之间（表 9-7）。"""
    return (high << 8 | low) / 256.0


def offset(high, low):
    """16 位有符号偏移，单位与对应的 LSB 相同（表 9-8）。"""
    return signed(high << 8 | low)


def float32(raw):
    """IEEE-754 单精度，高字节在前（表 9-9 / 9-10）。"""
    return struct.unpack(">f", bytes(raw))[0]


def scaled(raw, encoding, divisor):
    """按 encoding 取符号后除以 LSB：内部校准（斜率 1、偏移 0）的换算。"""
    value = signed(raw) if encoding == "signed" else unsigned(raw)
    return value / divisor


def dbm(milliwatt):
    """光功率的 dBm 表示。0 mW 没有对数值，返回 None 而不是负无穷。"""
    if milliwatt <= 0:
        return None
    return 10.0 * math.log10(milliwatt)


def format_value(value):
    """页面上写数字：去掉多余的尾零，但不把 25 写成 25.0000。"""
    text = "%.4f" % (value,)
    text = text.rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text
