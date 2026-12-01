#!/usr/bin/env python3
"""Validate the bilingual documentation source before building the Pages site."""

from __future__ import annotations

import re
import sys
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

import yaml

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
ZH_DOCS = DOCS / "中文文档"
CONFIGS = (ROOT / "mkdocs.en.yml", ROOT / "mkdocs.zh-CN.yml")
EN_MAINTENANCE = {"中英文文档在线部署执行方案.md"}
OLD_VERSIONS = ("Rust 1.100.0", "NautilusTrader 0.68.0", "NautilusTrader 0.69.0")
LINK_RE = re.compile(r"(?<!!)\[[^\]]*\]\(([^)]+)\)")
HEADING_RE = re.compile(r"^(#{1,6})\s+", re.MULTILINE)
FENCE_RE = re.compile(r"^\s*(```|~~~)", re.MULTILINE)
PRIVATE_KEY_MARKERS = ("-----BEGIN PRIVATE KEY-----", "-----BEGIN RSA PRIVATE KEY-----", "-----BEGIN OPENSSH PRIVATE KEY-----")


def public_markdown(root: Path, *, english: bool = False) -> dict[str, Path]:
    files: dict[str, Path] = {}
    for path in root.rglob("*.md"):
        relative = path.relative_to(root).as_posix()
        if english and (path.is_relative_to(ZH_DOCS) or relative in EN_MAINTENANCE):
            continue
        files[relative] = path
    return files


def nav_paths(value: object) -> set[str]:
    paths: set[str] = set()
    if isinstance(value, str) and value.endswith(".md"):
        paths.add(PurePosixPath(value).as_posix())
    elif isinstance(value, list):
        for item in value:
            paths.update(nav_paths(item))
    elif isinstance(value, dict):
        for item in value.values():
            paths.update(nav_paths(item))
    return paths


def local_link_target(raw: str) -> str | None:
    raw = raw.strip()
    if raw.startswith("<") and raw.endswith(">"):
        raw = raw[1:-1]
    raw = raw.split(maxsplit=1)[0]
    parsed = urlsplit(raw)
    if parsed.scheme or parsed.netloc or raw.startswith(("#", "/", "mailto:")):
        return None
    return unquote(parsed.path) or None


def validate_links(path: Path, docs_root: Path, errors: list[str]) -> None:
    text = path.read_text(encoding="utf-8")
    root_resolved = docs_root.resolve()
    for match in LINK_RE.finditer(text):
        target_text = local_link_target(match.group(1))
        if not target_text:
            continue
        target = (path.parent / target_text).resolve()
        try:
            target.relative_to(root_resolved)
        except ValueError:
            errors.append(f"{path.relative_to(ROOT)}: relative link escapes docs_dir: {match.group(1)}")
            continue
        if not target.exists():
            errors.append(f"{path.relative_to(ROOT)}: missing local link target: {match.group(1)}")


def main() -> int:
    errors: list[str] = []
    english = public_markdown(DOCS, english=True)
    chinese = public_markdown(ZH_DOCS)

    if set(english) != set(chinese):
        only_en = sorted(set(english) - set(chinese))
        only_zh = sorted(set(chinese) - set(english))
        errors.append(f"bilingual file sets differ; English only={only_en}, Chinese only={only_zh}")
    if len(english) != 33 or len(chinese) != 33:
        errors.append(f"expected 33 public files per language, found English={len(english)}, Chinese={len(chinese)}")

    for relative in sorted(set(english) & set(chinese)):
        en_text = english[relative].read_text(encoding="utf-8")
        zh_text = chinese[relative].read_text(encoding="utf-8")
        en_headings = [len(item) for item in HEADING_RE.findall(en_text)]
        zh_headings = [len(item) for item in HEADING_RE.findall(zh_text)]
        if en_headings != zh_headings:
            errors.append(f"{relative}: heading level sequence differs")
        en_fences = FENCE_RE.findall(en_text)
        zh_fences = FENCE_RE.findall(zh_text)
        if len(en_fences) % 2 or len(zh_fences) % 2 or len(en_fences) != len(zh_fences):
            errors.append(f"{relative}: code fence count is unbalanced or differs between languages")

    for path in chinese.values():
        text = path.read_text(encoding="utf-8")
        for version in OLD_VERSIONS:
            if version in text:
                errors.append(f"{path.relative_to(ROOT)}: obsolete version found: {version}")

    for path in english.values():
        validate_links(path, DOCS, errors)
    for path in chinese.values():
        validate_links(path, ZH_DOCS, errors)

    expected_by_config = {
        CONFIGS[0]: set(english),
        CONFIGS[1]: set(chinese),
    }
    for config_path, expected in expected_by_config.items():
        config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
        configured = nav_paths(config.get("nav", []))
        missing = sorted(expected - configured)
        unknown = sorted(configured - expected)
        if missing or unknown:
            errors.append(f"{config_path.name}: nav mismatch; missing={missing}, unknown={unknown}")

    for path in DOCS.rglob("*"):
        if not path.is_file():
            continue
        lowered = path.name.lower()
        if lowered in {".env", "id_rsa", "id_ed25519"} or path.suffix.lower() in {".pem", ".p12", ".pfx", ".key"}:
            errors.append(f"forbidden sensitive filename under docs/: {path.relative_to(ROOT)}")
        if path.suffix.lower() in {".md", ".txt"}:
            text = path.read_text(encoding="utf-8", errors="replace")
            if any(marker in text for marker in PRIVATE_KEY_MARKERS):
                errors.append(f"private key marker under docs/: {path.relative_to(ROOT)}")

    if errors:
        print("Documentation validation failed:", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        return 1

    print(f"Documentation validation passed: English={len(english)}, Chinese={len(chinese)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
