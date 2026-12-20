"""在小型仓库里运行真实入口；测试副本中只有一条探针，不会递归运行本套件。"""

import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


class BuildAllTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "mini repo"
        for name in ("tools", "tests", "site", "data", "schema", "docs/adr", "dist"):
            (self.root / name).mkdir(parents=True)
        for name in ("README.md", "DECISIONS.md", "GLOSSARY.md"):
            (self.root / name).touch()
        for name in ("build_all.py", "build_data.py"):
            shutil.copyfile(ROOT / "tools" / name, self.root / "tools" / name)
        relative = "example/rev-1/a0.json"
        source = self.root / "data-src" / relative
        self.data = self.root / "data" / relative
        for path in (source, self.data):
            path.parent.mkdir(parents=True)
            path.write_text("{}\n", encoding="utf-8")
        self.page = self.root / "dist" / "index.html"
        self.page.write_text("preview", encoding="utf-8")
        self.script("tools/validate.py", "assert Path('data/example/rev-1/a0.json').read_text().strip() == '{}'")
        self.script("tools/build.py", """
dist = Path(sys.argv[2])
dist.mkdir(exist_ok=True)
(dist / 'index.html').write_text('built')
""")
        self.script("tools/check_links.py", "assert (Path(sys.argv[1]) / 'index.html').read_text() == 'built'")
        self.script("tests/test_probe.py", """
import unittest
class Probe(unittest.TestCase):
    def test_isolated(self):
        self.assertFalse(Path('dist').exists())
        Path('dist').mkdir()
        Path('dist/index.html').write_text('test')
        Path('data/example/rev-1/a0.json').write_text('test')
        print('ran probe')
""")

    def script(self, name, body):
        (self.root / name).write_text("import sys\nfrom pathlib import Path\n" + body + "\n", encoding="utf-8")

    def invoke(self, *args):
        return subprocess.run(
            [sys.executable, self.root / "tools/build_all.py", *args], cwd=self.root.parent,
            capture_output=True, text=True, encoding="utf-8",
        )

    def test_default_regenerates_and_builds_without_tests(self):
        self.data.unlink()
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.page.read_text(), "built")
        self.assertNotIn("ran probe", result.stdout)
        steps = [line.split()[2] for line in result.stdout.splitlines() if line.startswith("==>")]
        self.assertEqual(steps, ["tools/build_data.py", "tools/validate.py", "tools/build.py", "tools/check_links.py"])

    def test_check_rejects_drift_before_validation(self):
        self.data.write_text("stale")
        result = self.invoke("--check", "--test")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("build_data.py --check", result.stderr)
        self.assertNotIn("validate.py", result.stdout)
        self.assertEqual(self.data.read_text(), "stale")
        self.assertEqual(self.page.read_text(), "preview")

    def test_validation_failure_stops_pipeline_with_original_status(self):
        self.script("tools/validate.py", "sys.exit(7)")
        result = self.invoke("--test")
        self.assertEqual(result.returncode, 7)
        self.assertIn("validate.py", result.stderr)
        self.assertNotIn("tools/build.py", result.stdout)
        self.assertNotIn("ran probe", result.stdout)
        self.assertEqual(self.page.read_text(), "preview")

    def test_tests_cannot_replace_preview_or_data(self):
        for args, expected in [(("--check", "--test"), "preview"), (("--test",), "built")]:
            with self.subTest(args=args):
                result = self.invoke(*args)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("ran probe", result.stdout)
                self.assertEqual(self.page.read_text(), expected)
                self.assertEqual(self.data.read_text(), "{}\n")


if __name__ == "__main__":
    unittest.main()
