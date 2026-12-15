#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
anonymize.py — 按映射表对语料做姓名与地点脱敏。

映射表格式（corpus/private/name_map.json）：
{
  "导师全名": "杜老师",
  "学生A姓名": "S1",
  "学生B姓名": "S2",
  "真实区县": "某区",
  "真实地名": "某地"
}

用法：
    python pipeline/anonymize.py --in corpus/meetings --out corpus/meetings_public \
        --map corpus/private/name_map.json

注意：程序只能替换字面匹配，无法识别"这句话一说大家就知道是谁"的隐指。
脱敏后必须人工通读一遍。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def load_map(path: Path) -> dict[str, str]:
    with path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError("映射表必须是 JSON 对象：{\"原名\": \"替换名\"}")
    return {str(key): str(value) for key, value in data.items()}


def anonymize_text(text: str, mapping: dict[str, str]) -> tuple[str, dict[str, int]]:
    counts: dict[str, int] = {}
    for original, replacement in mapping.items():
        occurrences = text.count(original)
        if occurrences:
            counts[original] = occurrences
            text = text.replace(original, replacement)
    return text, counts


def main() -> int:
    parser = argparse.ArgumentParser(description="语料脱敏")
    parser.add_argument("--in", dest="input_dir", type=Path, required=True)
    parser.add_argument("--out", dest="output_dir", type=Path, required=True)
    parser.add_argument("--map", dest="map_path", type=Path, required=True)
    args = parser.parse_args()

    if not args.map_path.exists():
        print(f"[错误] 找不到映射表：{args.map_path}", file=sys.stderr)
        return 1
    if not args.input_dir.is_dir():
        print(f"[错误] 输入目录不存在：{args.input_dir}", file=sys.stderr)
        return 1

    mapping = load_map(args.map_path)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    total_counts: dict[str, int] = {}
    files = sorted(args.input_dir.glob("*.md"))
    for path in files:
        text = path.read_text(encoding="utf-8")
        cleaned, counts = anonymize_text(text, mapping)
        target = args.output_dir / path.name
        target.write_text(cleaned, encoding="utf-8", newline="\n")
        for key, value in counts.items():
            total_counts[key] = total_counts.get(key, 0) + value
        print(f"{path.name}: 替换 {sum(counts.values())} 处")

    print("\n汇总：")
    for key, value in sorted(total_counts.items(), key=lambda item: -item[1]):
        print(f"  {key} -> {mapping[key]}：{value} 处")

    print("\n[必读] 程序无法处理隐指与上下文暴露，请人工通读脱敏结果后再公开。")
    if not files:
        print("[提示] 输入目录里没有 .md 文件。", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
