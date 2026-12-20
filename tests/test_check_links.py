"""从命令行验证静态站点检查器，测试产物不覆盖开发用的 dist/。"""

import shutil
import sys
import unittest
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parent))

from support import ROOT, build, run  # noqa: E402

CHECK = ROOT / "tools" / "check_links.py"
PROBE = ROOT / "tests" / "fixtures" / "probe-data"


class CheckLinksTest(unittest.TestCase):
    def setUp(self):
        # Windows 沙箱不能写入 TemporaryDirectory 创建的私有目录。
        self.work = ROOT / ("dist-probe-links-" + uuid4().hex)
        self.work.mkdir()
        self.addCleanup(shutil.rmtree, self.work)
        self.dist = self.work / "dist"

    def write(self, name, text):
        path = self.dist / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def check(self, *args, ok=True):
        result = run(CHECK, *args, cwd=self.work)
        self.assertNotIn("Traceback", result.stderr)
        if ok:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0, result.stdout)
        return result

    def test_full_build_default_dist(self):
        build("--dist", self.dist)
        self.check()

    def test_a0_only_build_explicit_directory(self):
        output = self.work / "a0-only"
        build("--data", PROBE, "--dist", output)
        self.check(output)

    def test_local_paths_queries_and_fragments(self):
        self.write("index.html", '<a href="sub/a.html#same"></a><div id="home"></div>')
        self.write("sub/a.html", '''
            <a href="#same"></a><a href="?lang=en#same"></a><a href="?v=2"></a>
            <a href="../index.html?lang=en#home"></a><a href="/index.html#home"></a>
            <a href="z%20b.html?q=%23x#%E8%A1%A8%201"></a>
            <img src="/img%23a.svg?v=1#icon"/><div id="same"></div>
        ''')
        self.write("sub/z b.html", '<div id="same"></div><p id="表 1"></p>')
        self.write("img#a.svg", "<svg/>")
        self.check()

    def test_external_references_and_placeholder_are_skipped(self):
        self.write("index.html", '''
            <a href="#"></a><a href="https://example.invalid/x#y"></a>
            <img src="//example.invalid/x"><a href="mailto:a@example.invalid"></a>
            <img src="data:image/png;base64,AA=="><a href="tel:123"></a>
        ''')
        self.assertIn("0 条站内引用", self.check().stdout)

    def test_diagnostics_identify_each_source_and_target(self):
        refs = ["#only-there", "?q=1#missing", "../b.html#only-here",
                "/b.html?v=2#bad%20id", "lost.html#x", "img.png?rev=3"]
        self.write("sub/a.html", '<div id="only-here"></div>' + ''.join(
            f'<a href="{ref}"></a>' for ref in refs[:-1]
        ) + f'<img src="{refs[-1]}">')
        self.write("b.html", '<div id="only-there"></div>')
        errors = self.check(ok=False).stderr.splitlines()
        for ref in refs:
            with self.subTest(ref=ref):
                self.assertTrue(any("sub/a.html" in line and ref in line for line in errors), errors)

    def test_duplicate_id_fails_even_without_incoming_links(self):
        self.write("sub/page.html", '<p id="x&amp;y"></p><i id="x&y"></i>')
        error = self.check(ok=False).stderr
        self.assertIn("sub/page.html", error)
        self.assertIn("x&y", error)
        self.assertIn("重复", error)

    def test_missing_empty_or_non_directory_output_fails(self):
        for name in ("absent", "empty", "assets-only", "not-a-dir"):
            with self.subTest(name=name):
                path = self.work / name
                if name == "not-a-dir":
                    path.write_text("file", encoding="utf-8")
                elif name != "absent":
                    path.mkdir()
                    if name == "assets-only":
                        (path / "style.css").touch()
                self.assertIn(name, self.check(path, ok=False).stderr)

    def test_existing_files_outside_output_are_rejected(self):
        (self.work / "outside.txt").write_text("outside", encoding="utf-8")
        for ref in ("../outside.txt", "/../outside.txt", "%2e%2e%2Foutside.txt"):
            with self.subTest(ref=ref):
                self.write("index.html", f'<a href="{ref}"></a>')
                error = self.check(ok=False).stderr
                self.assertIn("index.html", error)
                self.assertIn(ref, error)
                self.assertIn("越界", error)


if __name__ == "__main__":
    unittest.main()
