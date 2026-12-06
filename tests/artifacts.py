"""测试共用的接缝与产物小工具。

两个测试模块都要跑构建、解析产物里的标签与双语节点，这些不重复写：
改一处就该处处生效，否则两份副本迟早说法不一致。
"""

import html.parser
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"


def run(args):
    return subprocess.run(
        [sys.executable] + args,
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def build(*extra):
    result = run(["tools/build.py"] + list(extra))
    if result.returncode != 0:
        raise AssertionError(
            "build failed (%s)\nstdout:\n%s\nstderr:\n%s"
            % (result.returncode, result.stdout, result.stderr)
        )
    return result


def node(probe, scenario):
    """跑 node 侧的行为桩：真实浏览器行为由它代替，桩自己声明用哪个文件。"""
    result = subprocess.run(
        ["node", str(probe), scenario],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode != 0:
        raise AssertionError(
            "node 场景 %s 失败（%s）\nstdout:\n%s\nstderr:\n%s"
            % (scenario, result.returncode, result.stdout, result.stderr)
        )
    return json.loads(result.stdout)


# 图 4-1 的容器标记：首页、A0h 页都不许出现其中任何一个。
# 刻意用开始标签而不是裸字符串 bus-map：入口链接的锚名含这串字符，
# 那是链接不是容器，拿裸字符串判会把正确的链接判成残留。
FIGURE_CONTAINERS = (
    ('<details class="bus-map-fold"', "折叠块"),
    ("<figure", "figure 容器"),
    ('class="bus-map"', "图本体"),
)


def figure_containers(source):
    """返回该页面里出现的图容器标记（空列表 = 没有图）。"""
    return [
        problem for marker, problem in FIGURE_CONTAINERS if marker in source
    ]


class TagCollector(html.parser.HTMLParser):
    """只收开始标签及其属性；不看文本内容。"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tags = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


def tags(source):
    collector = TagCollector()
    collector.feed(source)
    return [attrs for _, attrs in collector.tags]


def bilingual_nodes(source):
    """每一对 {中文, 英文}：data-zh / data-en 成对出现的一个节点。"""
    return [
        (attrs.get("data-zh"), attrs.get("data-en"))
        for attrs in tags(source)
        if "data-zh" in attrs or "data-en" in attrs
    ]


def pages():
    """dist/ 下所有页面：以后新增页面自动纳入全站断言。"""
    return sorted(DIST.rglob("*.html"))


# 页脚正则：test_footer_layout.py 与 test_footer_attribution.py 共用一份，
# 页脚标记的形状一改只动这里。
FOOTER = re.compile(r"<footer\b[^>]*>(.*?)</footer>", re.S)


def footer(source):
    """页面源码 → 页脚内部 HTML；没有 footer 时给 None，由调用方判失败。

    收在这里是为了让「先判存在、再取内容」只有一种写法：直接 .group(1) 的
    版本在缺页脚时抛 AttributeError，报错说的是 NoneType 而不是「缺 footer」。"""
    found = FOOTER.search(source)
    return found.group(1) if found else None


# 图 4-1 相关的产物路径与正则：test_figure.py 与 test_a2h_figure.py 共用一份，
# 路径或标记形状一改只动这里。
A2_INDEX = DIST / "sff-8472" / "12.4" / "a2" / "index.html"
A0_INDEX = DIST / "sff-8472" / "12.4" / "a0" / "index.html"
HOME = DIST / "index.html"
FIGURE = re.compile(r'<figure\b[^>]*class="bus-map"[^>]*>.*?</figure>', re.S)
FOLD = re.compile(r'<details\b[^>]*class="bus-map-fold"[^>]*>(.*?)</details>', re.S)
CAPTION = re.compile(r'<figcaption class="figure-caption"[^>]*>(.*?)</figcaption>', re.S)


def normalized(text):
    """data-zh 里的连接号与空白与界面语言无关，比对前一律归一。

    PDF 与表格里同一个区间可能写成 en dash，逐字比对会把正确的写法判成错的。
    """
    for dash in ("\u2013", "\u2014", "\u2011", "\u2012"):
        text = text.replace(dash, "-")
    return re.sub(r"\s+", " ", text)
