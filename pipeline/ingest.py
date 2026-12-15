#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ingest.py — 把组会录音转写稿清洗成可按场次引用的 Markdown。

支持两种输入格式，自动识别：

格式 A（说话人单独一行）：
    说话人 00:21
    正文……

格式 B（腾讯会议/Teams 逐字稿导出，说话人与时间戳内联）：
    杜晓丽(00:00:20): 正文……
    .docx 可直接传入，脚本会用 python-docx 读取段落。

用法：
    python pipeline/ingest.py corpus/inbox/2026-12-20.txt --mentor 杜 --date 2026-12-20
    python pipeline/ingest.py corpus/inbox/2026-12-20.docx --mentor 杜 --date 2026-12-20
    python pipeline/ingest.py raw.txt --mentor 杜 --min-student 30

输出：
    corpus/meetings/meeting-11.md   或   corpus/meetings/2026-12-20.md
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

SPEAKER_RE = re.compile(r"^\s*([^\s\d]{1,12})\s+(\d{1,2}:\d{2}(?::\d{2})?)\s*$")
INLINE_RE = re.compile(
    r"^\s*([^\s\d(（]{1,20})\s*[(（]\s*(\d{1,2}:\d{2}(?::\d{2})?)\s*[)）]\s*[:：]\s*(.*)$"
)
RESET_GAP_SECONDS = 30   # 时间戳回退超过 30 秒视为新场次
MIN_SEGMENT_INDEX = 3    # 前 3 段不参与切分，避免开头误判
DEFAULT_MIN_STUDENT = 30 # 学生发言短于此长度视为应答，丢弃


@dataclass
class Segment:
    speaker: str
    time: str
    text: str = ""


def to_seconds(ts: str) -> int:
    parts = [int(p) for p in ts.split(":")]
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    return parts[0] * 3600 + parts[1] * 60 + parts[2]


def read_lines(path: Path) -> list[str]:
    if path.suffix.lower() == ".docx":
        try:
            import docx  # type: ignore
        except ImportError as exc:  # pragma: no cover
            raise SystemExit("[错误] 读取 .docx 需要 python-docx：pip install python-docx") from exc
        document = docx.Document(str(path))
        return [p.text for p in document.paragraphs]
    return path.read_text(encoding="utf-8").splitlines()


def parse_transcript(path: Path) -> list[Segment]:
    lines = read_lines(path)
    segments: list[Segment] = []

    # 格式 B：整行内联，优先尝试
    inline_hits = sum(1 for line in lines if INLINE_RE.match(line))
    if inline_hits >= max(5, len([l for l in lines if l.strip()]) // 2):
        for line in lines:
            match = INLINE_RE.match(line)
            if match:
                segments.append(
                    Segment(speaker=match.group(1), time=match.group(2), text=match.group(3).strip())
                )
        return segments

    # 格式 A：说话人独占一行
    current: Segment | None = None
    for raw in lines:
        match = SPEAKER_RE.match(raw)
        if match:
            if current is not None:
                segments.append(current)
            current = Segment(speaker=match.group(1), time=match.group(2))
        elif current is not None:
            text = raw.strip()
            if text:
                current.text = (current.text + " " + text).strip()
    if current is not None:
        segments.append(current)
    return segments


def split_meetings(segments: list[Segment]) -> list[list[Segment]]:
    bounds = [0]
    previous = 0
    for index, seg in enumerate(segments):
        seconds = to_seconds(seg.time)
        if seconds < previous - RESET_GAP_SECONDS and index > MIN_SEGMENT_INDEX:
            bounds.append(index)
        previous = seconds
    groups = []
    for pos, start in enumerate(bounds):
        end = bounds[pos + 1] - 1 if pos + 1 < len(bounds) else len(segments) - 1
        groups.append(segments[start:end + 1])
    return groups


def merge_same_speaker(segments: list[Segment]) -> list[Segment]:
    merged: list[Segment] = []
    for seg in segments:
        if merged and merged[-1].speaker == seg.speaker:
            merged[-1].text = (merged[-1].text + " " + seg.text).strip()
        else:
            merged.append(Segment(speaker=seg.speaker, time=seg.time, text=seg.text))
    return merged


def next_meeting_number(outdir: Path) -> int:
    """按已入库文件数（meeting-NN.md 与 YYYY-MM-DD.md 都算）推算下一个编号。"""
    used = 0
    for path in outdir.glob("*.md"):
        if re.match(r"meeting-\d+\.md$", path.name) or re.match(r"\d{4}-\d{2}-\d{2}\.md$", path.name):
            used += 1
    return used + 1


def speakers_of(segments: list[Segment]) -> list[str]:
    seen: list[str] = []
    for seg in segments:
        if seg.speaker not in seen:
            seen.append(seg.speaker)
    return seen


def render(meeting_id: str, date: str | None, source: str,
           segments: list[Segment], mentor_prefix: str, min_student: int) -> str:
    merged = merge_same_speaker(segments)
    kept = [s for s in merged if s.speaker.startswith(mentor_prefix) or len(s.text) >= min_student]
    speakers = "、".join(speakers_of(merged))
    time_range = f"{segments[0].time} – {segments[-1].time}"

    header = [
        "---",
        f"meeting: {meeting_id}",
        f"date: {date or 'unknown'}",
        f"source: {source}",
        f"range: {time_range}",
        f"speakers: {speakers}",
        "generated_by: pipeline/ingest.py",
        "---",
        "",
        f"# {meeting_id}" + (f"（{date}）" if date else ""),
        "",
        f"> 原始时间范围：{time_range}。转写自 `{source}`，保留原始时间戳，未改动词句。",
        "",
    ]

    body = []
    for seg in kept:
        body.append(f"## {seg.time} {seg.speaker}")
        body.append("")
        body.append(seg.text)
        body.append("")

    return "\n".join(header + body)


def main() -> int:
    parser = argparse.ArgumentParser(description="组会转写稿清洗入库")
    parser.add_argument("input", type=Path, help="原始转写稿路径 (.txt)")
    parser.add_argument("--mentor", default="杜", help="导师姓名前缀，默认 杜")
    parser.add_argument("--min-student", type=int, default=DEFAULT_MIN_STUDENT,
                        help="学生发言保留的最小字数，默认 30")
    parser.add_argument("--outdir", type=Path, default=Path("corpus/meetings"),
                        help="输出目录，默认 corpus/meetings")
    parser.add_argument("--date", default=None, help="会议日期 YYYY-MM-DD，可选")
    args = parser.parse_args()

    if not args.input.exists():
        print(f"[错误] 找不到文件：{args.input}", file=sys.stderr)
        return 1

    segments = parse_transcript(args.input)
    if not segments:
        print("[错误] 没有解析到任何发言段，请检查格式是否为「说话人 00:21」单独一行。", file=sys.stderr)
        return 1

    args.outdir.mkdir(parents=True, exist_ok=True)
    groups = split_meetings(segments)

    written = []
    base_number = next_meeting_number(args.outdir)
    for offset, group in enumerate(groups):
        number = base_number + offset
        meeting_id = f"M{number:02d}"
        if args.date and len(groups) == 1:
            filename = f"{args.date}.md"
        else:
            filename = f"meeting-{number:02d}.md"
        target = args.outdir / filename
        content = render(meeting_id, args.date, args.input.name, group,
                         args.mentor, args.min_student)
        target.write_text(content, encoding="utf-8", newline="\n")
        written.append((target, meeting_id, group, content))

    print(f"解析发言段：{len(segments)}")
    print(f"切分场次：{len(groups)}")
    for target, meeting_id, group, content in written:
        mentor_chars = sum(len(s.text) for s in group if s.speaker.startswith(args.mentor))
        print(f"  {meeting_id} -> {target} | {group[0].time}–{group[-1].time} | 导师 {mentor_chars} 字")
    print("\n下一步：")
    print("  1. 打开生成的文件，确认说话人与切分正确")
    print("  2. 按 pipeline/DISTILL.md 的 Step 2–4 蒸馏")
    print("  3. 更新 corpus/index.md 与 CHANGELOG.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
