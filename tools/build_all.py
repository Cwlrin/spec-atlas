"""串联数据、校验、站点和链接检查；可选在隔离副本中跑全量测试。"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


def run(*args, cwd=ROOT):
    print("==> python", *args, flush=True)
    subprocess.run([sys.executable, *args], cwd=cwd, check=True)


def build_site(dist):
    run("tools/build.py", "--dist", dist)
    run("tools/check_links.py", dist)


def test_suite():
    # 旧测试会清空固定的 dist/ 和探测目录。只复制测试输入，不带入已有产物或 specs/。
    with TemporaryDirectory(prefix="spec-atlas-tests-") as temp:
        root = Path(temp)
        for name in ("data-src", "data", "schema", "site", "tools", "tests", "docs/adr"):
            shutil.copytree(ROOT / name, root / name, ignore=shutil.ignore_patterns("__pycache__"))
        for name in ("README.md", "GLOSSARY.md", "DECISIONS.md"):
            shutil.copyfile(ROOT / name, root / name)
        run("-m", "unittest", "discover", "-s", "tests", cwd=root)


def main(argv=None):
    parser = argparse.ArgumentParser(description="生成数据、校验、构建站点并检查链接")
    parser.add_argument("--check", action="store_true", help="只比较数据，在临时目录构建和查链")
    parser.add_argument("--test", action="store_true", help="最后在临时副本中运行全部测试（需要 Node.js）")
    args = parser.parse_args(argv)
    try:
        run("tools/build_data.py", *(["--check"] if args.check else []))
        run("tools/validate.py")
        if args.check:
            with TemporaryDirectory(prefix="spec-atlas-check-") as temp:
                build_site(Path(temp) / "dist")
        else:
            build_site(ROOT / "dist")
        if args.test:
            test_suite()
    except subprocess.CalledProcessError as error:
        print("步骤失败（退出码 %d）：" % error.returncode, *error.cmd[1:], file=sys.stderr)
        return error.returncode
    except OSError as error:
        print("构建或准备测试副本失败：", error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
