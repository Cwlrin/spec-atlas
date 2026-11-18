"""测试用的公共外壳：跑仓库脚本、构建到固定产物目录。

三个测试模块原本各抄一份 run()/build()，改动一处要同步三处，因此收在这里。
"""

import json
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
