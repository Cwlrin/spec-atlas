"""对 dist/ 做一次全站死链检查：本地 href/src 必须指向存在的文件。

构建期已经把「不给死链」当作规则（待补的表不生成链接），但规则是否处处成立，
只有扫一遍产物才知道。默认站内绝对/相对引用都查，外部链接跳过。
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

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if name in ("href", "src") and value:
                self.refs.append(value)


def main(root):
    root = Path(root)
    pages = sorted(root.rglob("*.html"))
    checked = 0
    broken = []
    for page in pages:
        parser = Links()
        parser.feed(page.read_text(encoding="utf-8"))
        for ref in parser.refs:
            split = urlsplit(ref)
            if split.scheme or split.netloc or ref.startswith("#") or ref.startswith("mailto:"):
                continue
            target = (page.parent / unquote(split.path)).resolve()
            checked += 1
            if not target.is_file():
                broken.append("%s -> %s" % (page.relative_to(root).as_posix(), ref))
    for line in broken:
        print("死链：" + line, file=sys.stderr)
    print("检查 %d 个页面、%d 条站内引用，死链 %d 条" % (len(pages), checked, len(broken)))
    return 1 if broken else 0


if __name__ == "__main__":
    # 中文报错在 Windows 控制台默认代码页下会变成乱码，先钉死编码。
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "dist"))
