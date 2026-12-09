"""Validate an offline training rule against a single vehicle's 1 Hz CSV log."""

import argparse
import csv
import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path


@dataclass
class Sample:
    time: datetime
    soc: float
    mode: str


@dataclass
class Event:
    start: datetime
    end: datetime
    min_soc: float

    @property
    def duration(self):
        return (self.end - self.start).total_seconds()


@dataclass
class Result:
    samples: int = 0
    ev_samples: int = 0
    gaps: int = 0
    unfinished_candidate: bool = False
    events: list[Event] = field(default_factory=list)

    @property
    def verdict(self):
        if self.events:
            return "FAIL"
        if not self.ev_samples or self.gaps or self.unfinished_candidate:
            return "INCONCLUSIVE"
        return "PASS"


def read_samples(path, time_column, soc_column, mode_column):
    columns = (time_column, soc_column, mode_column)
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source, strict=True)
        headers = reader.fieldnames or []
        if any(headers.count(column) != 1 for column in columns):
            raise ValueError(f"CSV 表头必须各包含一次：{'、'.join(columns)}")

        for row in reader:
            try:
                time_text, soc_text, mode = (row[column] for column in columns)
                if None in row or not all((time_text, soc_text, mode)):
                    raise ValueError
                timestamp = datetime.fromisoformat(time_text.strip())
                soc = float(soc_text)
                if not math.isfinite(soc) or not 0 <= soc <= 100 or not mode.strip():
                    raise ValueError
            except ValueError:
                raise ValueError(
                    f"CSV 第 {reader.line_num} 行无效。检查 ISO 时间、SOC 百分数和运行模式。"
                ) from None
            yield Sample(timestamp, soc, mode.strip())


def analyze(samples, soc_limit, min_duration, ev_mode):
    result = Result()
    previous_time = None
    candidate = None
    for sample in samples:
        result.samples += 1
        is_ev = sample.mode == ev_mode
        result.ev_samples += int(is_ev)
        if previous_time is not None:
            try:
                interval = sample.time - previous_time
            except TypeError:
                raise ValueError("时间戳必须统一使用时区偏移，或统一省略时区。") from None
            if interval <= timedelta(0):
                raise ValueError("时间戳必须严格递增。请检查重复、乱序和是否混入多辆车。")
            if interval != timedelta(seconds=1):
                result.gaps += 1
                candidate = None
        previous_time = sample.time

        if not is_ev or sample.soc >= soc_limit:
            candidate = None
            continue
        if candidate is None:
            candidate = Event(sample.time, sample.time, sample.soc)
        else:
            candidate.end = sample.time
            candidate.min_soc = min(candidate.min_soc, sample.soc)
        if candidate.duration == min_duration:
            result.events.append(candidate)

    result.unfinished_candidate = candidate is not None and candidate.duration < min_duration
    return result


def format_report(result, soc_limit, min_duration, ev_mode):
    lines = [
        "# 混动车辆电控日志检查",
        "",
        f"结论 **{result.verdict}**",
        "",
        f"- 练习规则：模式为 {ev_mode} 且 SOC < {soc_limit:g}%，持续至少 {min_duration} 秒。",
        f"- 样本 {result.samples} 条，其中目标模式 {result.ev_samples} 条。",
        f"- 非 1 秒的采样间隔 {result.gaps} 处。确认的异常 {len(result.events)} 段。",
    ]
    if not result.ev_samples:
        lines.append("- 本次日志没有覆盖目标模式。")
    if result.unfinished_candidate:
        lines.append("- 日志末尾的候选事件尚未达到判定时间，后续状态未知。")
    if result.events:
        lines.extend([
            "",
            "| 首次命中 | 最后一次命中 | 观测时长（秒） | 最低 SOC（%） |",
            "| --- | --- | ---: | ---: |",
        ])
        for event in result.events:
            lines.append(
                f"| {event.start.isoformat(sep=' ')} | {event.end.isoformat(sep=' ')} "
                f"| {event.duration:g} | {event.min_soc:g} |"
            )
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="检查单车 1 Hz 日志中的低 SOC 纯电运行事件。")
    parser.add_argument("csv_path", type=Path, help="UTF-8 CSV 文件")
    parser.add_argument("--soc-limit", type=float, default=20, help="SOC 严格低于此值时命中（默认 20）")
    parser.add_argument("--min-duration", type=int, default=3, help="持续时间阈值，整数秒（默认 3）")
    parser.add_argument("--ev-mode", default="EV", help="纯电模式在日志中的值（默认 EV）")
    parser.add_argument("--time-column", default="timestamp")
    parser.add_argument("--soc-column", default="soc_pct")
    parser.add_argument("--mode-column", default="mode")
    args = parser.parse_args()
    if not 0 < args.soc_limit <= 100 or args.min_duration < 1 or not args.ev_mode.strip():
        parser.error("SOC 阈值须大于 0 且不超过 100，持续时间须为正整数，目标模式须非空。")
    if len({args.time_column, args.soc_column, args.mode_column}) != 3:
        parser.error("时间、SOC 和模式必须使用不同的列。")

    try:
        samples = read_samples(args.csv_path, args.time_column, args.soc_column, args.mode_column)
        result = analyze(samples, args.soc_limit, args.min_duration, args.ev_mode.strip())
    except (OSError, ValueError, csv.Error) as error:
        parser.exit(2, f"输入错误：{error}\n")

    print(format_report(result, args.soc_limit, args.min_duration, args.ev_mode.strip()))
    return {"PASS": 0, "FAIL": 1, "INCONCLUSIVE": 3}[result.verdict]


if __name__ == "__main__":
    raise SystemExit(main())
