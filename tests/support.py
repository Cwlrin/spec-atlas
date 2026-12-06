"""测试用的公共外壳：跑仓库脚本、构建到固定产物目录。

三个测试模块原本各抄一份 run()/build()，改动一处要同步三处，因此收在这里。
"""

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(*args, cwd=ROOT):
    """在仓库根跑一个脚本，返回 CompletedProcess（文本模式，UTF-8）。"""
    return subprocess.run(
        [sys.executable] + [str(arg) for arg in args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def build(*extra):
    """跑 tools/build.py；失败就把 stdout/stderr 一起抛出来，别让断言空转。"""
    result = run("tools/build.py", *extra)
    if result.returncode != 0:
        raise AssertionError(
            "build failed (%s)\nstdout:\n%s\nstderr:\n%s"
            % (result.returncode, result.stdout, result.stderr)
        )
    return result


STYLE_CSS = ROOT / "site" / "style.css"


def read(path):
    return Path(path).read_text(encoding="utf-8")


def clean(css):
    """去掉注释、保留空白。padding 这类简写靠空白分词，压掉就分不开了。"""
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def rules(css):
    """产出最外层的 (选择器, 规则体)。

    @media 里的规则不算：那是窄屏覆盖，布局契约要的是桌面宽度的基线。
    用大括号计数而不是正则找最近的一对，才不会把媒体查询的内层规则
    当成顶层规则读出来。"""
    source = clean(css)
    depth = 0
    selector = ""
    body_start = 0
    out = []
    for index, char in enumerate(source):
        if char == "{":
            if depth == 0:
                body_start = index + 1
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                out.append((selector.strip(), source[body_start:index]))
                selector = ""
        elif depth == 0:
            selector += char
    return out


def declared(css, wanted):
    """某个选择器在顶层声明的全部属性；后写的覆盖先写的，CSS 本来就这规矩。"""
    merged = {}
    for selector, body in rules(css):
        if wanted not in [name.strip() for name in selector.split(",")]:
            continue
        for name, value in re.findall(r"([a-zA-Z-]+)\s*:\s*([^;]+);", body):
            merged[name.strip().lower()] = value.strip()
    return merged


def sides(value):
    """padding/margin 简写 → (上, 右, 下, 左)。"""
    parts = value.split()
    if len(parts) == 1:
        return (parts[0],) * 4
    if len(parts) == 2:
        return (parts[0], parts[1], parts[0], parts[1])
    if len(parts) == 3:
        return (parts[0], parts[1], parts[2], parts[1])
    return tuple(parts[:4])


def px(value, rem=16.0):
    """样式表里只该出现 px / rem / 0：遇到别的长度单位，就说明写了个这里算不出的值。"""
    value = value.strip()
    if value == "0":
        return 0.0
    if value.endswith("rem"):
        return float(value[:-3]) * rem
    if value.endswith("px"):
        return float(value[:-2])
    raise AssertionError("样式表里出现了非 px/rem 的长度：%r" % (value,))


def length(value, tokens):
    """单个长度值的 (来源, 像素值)；写 var(--x) 就回到 token 去取。"""
    if value is None:
        return None, None
    match = re.fullmatch(r"var\((--[a-z-]+)\)", value.strip())
    if not match:
        return None, px(value)
    token = match.group(1)
    if token not in tokens:
        raise AssertionError("用了没定义的 %s" % (token,))
    return token, px(tokens[token])


def resolve(rule, name, tokens):
    """一条规则里某个属性的 (来源, 像素值)。

    来源是 token 名，或者 None——测试要靠它区分「取自同一处真相」和
    「碰巧数值相等」，后者才是这两条竖线会漂的真正原因。"""
    return length(rule.get(name), tokens)


def paddings(rule, tokens):
    """四边内边距，每边一个 (来源, 像素值)；简写与单边声明都认。

    来源是 token 名或 None，测试要靠它区分「取自同一处真相」与「碰巧相等」。"""
    if "padding-left" in rule or "padding-right" in rule:
        return {
            "top": resolve(rule, "padding-top", tokens),
            "right": resolve(rule, "padding-right", tokens),
            "bottom": resolve(rule, "padding-bottom", tokens),
            "left": resolve(rule, "padding-left", tokens),
        }
    if "padding" not in rule:
        zero = (None, 0.0)
        return {side: zero for side in ("top", "right", "bottom", "left")}
    top, right, bottom, left = sides(rule["padding"])
    return {
        "top": length(top, tokens),
        "right": length(right, tokens),
        "bottom": length(bottom, tokens),
        "left": length(left, tokens),
    }


def load_block(path):
    """读一份生成后的寄存器块数据。"""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def address_coverage(document):
    """覆盖率判据：每个地址恰好一条定义。

    返回 (缺失地址列表, 重叠列表)；两个寄存器块共用同一条判据——覆盖是硬约束，
    缺口和重叠都要报出来，不能只查其中一半。
    """
    seen = {}
    overlaps = []
    for index, byte in enumerate(document["bytes"]):
        for offset in range(byte.get("length", 1)):
            address = byte["address"] + offset
            if address in seen:
                overlaps.append((address, seen[address], index))
            else:
                seen[address] = index
    missing = [address for address in range(document["size"]) if address not in seen]
    return missing, overlaps


def bilingual_entries(document):
    """逐条产出 (标签, 双语对象)，覆盖字节与位节点——缺任一语言都该在这里暴露。"""
    for byte in document["bytes"]:
        for field in ("name", "description"):
            yield "%d.%s" % (byte["address"], field), byte[field]
        for bit in byte.get("bits", []):
            for field in ("name", "description"):
                yield "%d.bit%d.%s" % (byte["address"], bit["bit"], field), bit[field]
