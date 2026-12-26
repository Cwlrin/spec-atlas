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


def slope(high, low, fraction_bits=8):
    """按表 9-7 的机器可读元数据解码无符号定点斜率。"""
    return (high << 8 | low) / float(1 << fraction_bits)


def offset(high, low, width_bits=16):
    """按表 9-8 的机器可读元数据解码二进制补码偏移。"""
    raw = high << 8 | low
    sign = 1 << (width_bits - 1)
    return raw - (1 << width_bits) if raw & sign else raw


def float32(raw, byte_order="big"):
    """按表 9-9 的机器可读元数据解码 binary32 系数。"""
    prefix = ">" if byte_order == "big" else "<"
    return struct.unpack(prefix + "f", bytes(raw))[0]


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
