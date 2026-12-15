#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
lint.py — 扫描稿件里的空话、口语与疑似废话，输出可定位的报告。

用法：
    python pipeline/lint.py 稿件.md
    python pipeline/lint.py drafts/ --recursive

词表可在 pipeline/lexicon.json 里扩展：
{
  "空话": ["随着", "近年来", "具有重要意义"],
  "口语": ["怎么着", "啥", "呗"]
}
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

DEFAULT_LEXICON = {
    "空话": [
        "随着", "近年来", "在.*背景下", "具有重要意义", "具有重要的理论意义",
        "受到广泛关注", "引起高度重视", "亟需", "亟待", "势在必行",
        "污染大", "种类多", "冲击负荷高", "形势严峻", "效果良好",
        "具有显著优势", "综上所述", "众所周知",
    ],
    "口语": [
        "怎么着", "啥", "呗", "我天", "咋", "弄", "搞", "这块儿", "那啥",
    ],
    "模糊": [
        "比较好", "差不多", "一定程度", "一定的", "相关", "一些", "某些",
    ],
}


def load_lexicon(path: Path | None) -> dict[str, list[str]]:
    if path is None:
        return DEFAULT_LEXICON
    with path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    lexicon = dict(DEFAULT_LEXICON)
    for key, values in data.items():
        if isinstance(values, list):
            lexicon[key] = [str(item) for item in values]
    return lexicon


def scan_file(path: Path, lexicon: dict[str, list[str]]) -> tuple[int, dict[str, int]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    hits: list[tuple[int, str, str, str]] = []
    counts: dict[str, int] = {}

    for number, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith(">"):
            continue
        line_hits: dict[str, list[str]] = {}
        for category, words in lexicon.items():
            matched = [word for word in words if re.search(word, stripped)]
            if matched:
                line_hits[category] = matched
        for category, matched in line_hits.items():
            hits.append((number, category, "、".join(matched), stripped))
            counts[category] = counts.get(category, 0) + 1

    print(f"\n=== {path} ===")
    if not hits:
        print("未命中词表。注意：词表只能抓表面特征，逻辑问题仍需人工审查。")
        return 0, counts

    for number, category, word, line in hits:
        excerpt = line if len(line) <= 80 else line[:80] + "…"
        print(f"行 {number:>4}｜[{category}] {word}｜{excerpt}")

    print("\n统计：" + "，".join(f"{key} {value} 处" for key, value in counts.items()))
    print("提示：命中不等于判死，需结合上下文判断是否为「放之四海而皆准」或「删了不影响论证」。")
    return len(hits), counts


def iter_files(target: Path, recursive: bool) -> list[Path]:
    if target.is_file():
        return [target]
    pattern = "**/*.md" if recursive else "*.md"
    return sorted(target.glob(pattern))


def main() -> int:
    parser = argparse.ArgumentParser(description="稿件空话/口语扫描")
    parser.add_argument("target", type=Path)
    parser.add_argument("--recursive", action="store_true")
    parser.add_argument("--lexicon", type=Path, default=None)
    args = parser.parse_args()

    if not args.target.exists():
        print(f"[错误] 找不到目标：{args.target}", file=sys.stderr)
        return 1

    lexicon = load_lexicon(args.lexicon)
    files = iter_files(args.target, args.recursive)
    if not files:
        print("[提示] 没有找到 .md 文件。", file=sys.stderr)
        return 1

    total = 0
    totals: dict[str, int] = {}
    for path in files:
        file_total, counts = scan_file(path, lexicon)
        total += file_total
        for key, value in counts.items():
            totals[key] = totals.get(key, 0) + value

    print(f"\n合计 {len(files)} 个文件，命中 {total} 处：" +
          "，".join(f"{key} {value}" for key, value in totals.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
