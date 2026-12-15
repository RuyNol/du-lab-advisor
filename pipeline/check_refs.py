#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
check_refs.py — 校验规则文件里的证据标记是否都能在语料中找到。

标记格式：`[M03 09:21]` 或 `[M05 02:07–15:28]`
检查内容：
1. 语料文件是否存在。按文件头 `meeting: M03` 解析，兼容两种命名：
   `meeting-03.md`（序号式）与 `2024-03-06.md`（日期式，增量更新后使用）
2. 是否存在 `## 09:21` 这样的段落标题
3. 范围的结束时间是否也存在（若可解析）

用法：
    python pipeline/check_refs.py
    python pipeline/check_refs.py --allow-missing-corpus   # 语料未随仓库发布时
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

MARK_RE = re.compile(
    r"\[(M\d{2})\s+(\d{1,2}:\d{2}(?::\d{2})?)(?:\s*[–-]\s*(\d{1,2}:\d{2}(?::\d{2})?))?\]"
)
HEADING_RE = re.compile(r"^##\s+(\d{1,2}:\d{2}(?::\d{2})?)\s+")
FRONT_MEETING_RE = re.compile(r"^meeting:\s*(M\d{2})\s*$", re.MULTILINE)


def normalize(ts: str) -> str:
    """把 mm:ss 或 hh:mm:ss 统一折算成秒，避免两种写法互不匹配。"""
    parts = [int(p) for p in ts.split(":")]
    while len(parts) < 3:
        parts.insert(0, 0)
    return str(parts[0] * 3600 + parts[1] * 60 + parts[2])


def load_headings(meeting_path: Path) -> set[str]:
    headings = set()
    for line in meeting_path.read_text(encoding="utf-8").splitlines():
        match = HEADING_RE.match(line)
        if match:
            headings.add(normalize(match.group(1)))
    return headings


def build_meeting_index(meetings_dir: Path) -> dict[str, Path]:
    """按文件头 `meeting: Mxx` 建立 id → 路径映射；兼容 meeting-NN.md 命名。"""
    index: dict[str, Path] = {}
    if not meetings_dir.is_dir():
        return index
    for path in sorted(meetings_dir.glob("*.md")):
        text = path.read_text(encoding="utf-8", errors="replace")
        match = FRONT_MEETING_RE.search(text)
        if match:
            index.setdefault(match.group(1), path)
            continue
        name_match = re.fullmatch(r"meeting-(\d{2})\.md", path.name)
        if name_match:
            index.setdefault(f"M{name_match.group(1)}", path)
    return index


def main() -> int:
    parser = argparse.ArgumentParser(description="校验规则证据引用")
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--allow-missing-corpus", action="store_true")
    args = parser.parse_args()

    references_dir = args.root / "references"
    meetings_dir = args.root / "corpus" / "meetings"

    if not references_dir.is_dir():
        print("[错误] 找不到 references/ 目录", file=sys.stderr)
        return 1

    cache: dict[str, set[str]] = {}
    meeting_index = build_meeting_index(meetings_dir)
    errors: list[str] = []
    checked = 0

    for path in sorted(references_dir.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        for line_number, line in enumerate(text.splitlines(), start=1):
            for match in MARK_RE.finditer(line):
                meeting, start, end = match.group(1), match.group(2), match.group(3)
                checked += 1
                meeting_path = meeting_index.get(meeting)

                if meeting_path is None:
                    if not args.allow_missing_corpus:
                        errors.append(f"{path.name}:{line_number} 语料缺失 {meeting}")
                    continue

                if meeting not in cache:
                    cache[meeting] = load_headings(meeting_path)
                headings = cache[meeting]

                if normalize(start) not in headings:
                    errors.append(
                        f"{path.name}:{line_number} {meeting} 找不到时间戳 {start}"
                    )
                if end and normalize(end) not in headings:
                    errors.append(
                        f"{path.name}:{line_number} {meeting} 找不到范围结束时间戳 {end}"
                    )

    print(f"检查引用：{checked} 条")
    if errors:
        print(f"\n发现 {len(errors)} 处问题：")
        for error in errors:
            print(f"  - {error}")
        return 1

    print("全部引用均可回溯。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
