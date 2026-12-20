"""离线检查静态站点的 href/src、HTML 片段和页内重复 ID。

用法：py -3 tools/check_links.py [目录]，默认检查 dist/。
"""
from __future__ import annotations

import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs = []
        self.ids = set()
        self.duplicates = set()

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if name == "id" and value:
                if value in self.ids:
                    self.duplicates.add(value)
                self.ids.add(value)
            elif name in ("href", "src") and value:
                self.refs.append(value.strip())


def inside(root, path):
    # 同时约束扫描到的页面和引用目标，防止符号链接指到产物外。
    resolved = path.resolve()
    if not resolved.is_relative_to(root):
        raise ValueError("路径越界，超出产物目录")
    return resolved


def resolve_target(root, page, url_path):
    if not url_path:  # #id、?query 和 ?query#id 都指向当前文档。
        return inside(root, page)
    path = unquote(url_path).replace("\\", "/")
    base = root if path.startswith("/") else page.parent
    # 站点根不是系统根；不让解码后的盘符或 UNC 路径替换 base。
    relative = Path(path.lstrip("/"))
    if relative.anchor:
        raise ValueError("路径越界，不能使用系统绝对路径")
    if path.endswith("/"):
        relative /= "index.html"
    return inside(root, base / relative)


def main(root):
    root = Path(root).resolve()
    if not root.is_dir():
        print(f"产物目录不存在或不是目录：{root}", file=sys.stderr)
        return 1

    # 每页只解析一次。先建全站 ID 索引，再检查引用，允许链接指向后面的页面。
    ids = {}
    references = {}
    errors = []
    for page in sorted(root.rglob("*")):
        if page.suffix.lower() not in (".html", ".htm") or page.is_dir():
            continue
        source = page.relative_to(root).as_posix()
        try:
            target = inside(root, page)
            html = target.read_text(encoding="utf-8")
            if not html.strip():
                raise ValueError("HTML 页面为空")
        except (OSError, ValueError, RuntimeError) as exc:
            errors.append(f"无法检查页面：{source}（{exc}）")
            continue
        parser = Links()
        parser.feed(html)
        parser.close()
        ids[target] = parser.ids
        references[page] = parser.refs
        for duplicate in sorted(parser.duplicates):
            errors.append(f"重复 ID：{source} -> #{duplicate}")

    if not references:
        errors.append(f"产物目录中没有可检查的 HTML 页面：{root}")

    checked = 0
    for page, refs in references.items():
        source = page.relative_to(root).as_posix()
        for ref in refs:
            if not ref or ref == "#":
                continue
            try:
                split = urlsplit(ref)
                if split.scheme or split.netloc:
                    continue
                checked += 1
                target = resolve_target(root, page, split.path)
                name = target.relative_to(root).as_posix()
                if not target.is_file():
                    raise ValueError(f"目标文件不存在：{name}")
                fragment = unquote(split.fragment)
                if fragment and target in ids and fragment not in ids[target]:
                    raise ValueError(f"找不到 ID：{name}#{fragment}")
            except (OSError, ValueError, RuntimeError) as exc:
                errors.append(f"死链：{source} -> {ref}（{exc}）")

    for line in errors:
        print(line, file=sys.stderr)
    print(f"检查 {len(references)} 个页面、{checked} 条站内引用，错误 {len(errors)} 条")
    return 1 if errors else 0


if __name__ == "__main__":
    # 中文报错在 Windows 控制台默认代码页下会变成乱码，先钉死编码。
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "dist"))
