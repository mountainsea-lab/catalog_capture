#!/usr/bin/env python3
"""Build the combined English and Chinese GitHub Pages artifact."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
SHELL = ROOT / "docs-site"


def run(*args: str) -> None:
    subprocess.run(args, cwd=ROOT, check=True)


def main() -> int:
    if SITE.exists():
        shutil.rmtree(SITE)
    SITE.mkdir()

    run(sys.executable, str(ROOT / "scripts" / "check-docs.py"))
    run(sys.executable, "-m", "mkdocs", "build", "--strict", "--config-file", "mkdocs.en.yml")
    run(sys.executable, "-m", "mkdocs", "build", "--strict", "--config-file", "mkdocs.zh-CN.yml")

    shutil.copy2(SHELL / "index.html", SITE / "index.html")
    shutil.copy2(SHELL / "404.html", SITE / "404.html")
    shutil.copytree(SHELL / "assets", SITE / "assets", dirs_exist_ok=True)
    (SITE / ".nojekyll").touch()

    required = (SITE / "index.html", SITE / "en" / "index.html", SITE / "zh-CN" / "index.html")
    missing = [str(path.relative_to(ROOT)) for path in required if not path.is_file()]
    if missing:
        raise RuntimeError(f"missing required site output: {missing}")

    forbidden_suffixes = {".md", ".txt", ".toml", ".pem", ".key", ".log"}
    forbidden = [path for path in SITE.rglob("*") if path.is_file() and path.suffix.lower() in forbidden_suffixes]
    if forbidden:
        relative = [str(path.relative_to(ROOT)) for path in forbidden]
        raise RuntimeError(f"forbidden source or sensitive files in site artifact: {relative}")

    print("Combined Pages artifact built at site/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
