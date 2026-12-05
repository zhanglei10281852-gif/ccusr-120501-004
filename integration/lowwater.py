"""连续低水规程：误差、间隔和独立值守见证三者必须同时成立。

这里不做“平均水位看起来平稳”的判断；先把每点位的观测流切成满足
自身规则的极大区间，再核验时长与见证。统计上总体平稳不能替代一个
独立入口的连续证据。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Verdict:
    point: str
    ok: bool
    start_ms: int
    end_ms: int
    gaps: list[tuple[int, int]]
    reasons: list[str]
    witness: str | None = None

    def as_dict(self) -> dict:
        return {'point': self.point, 'ok': self.ok,
                'start_ms': self.start_ms, 'end_ms': self.end_ms,
                'duration_ms': max(0, self.end_ms - self.start_ms),
                'gaps': self.gaps, 'reasons': self.reasons,
                'witness': self.witness}


def _passes(sample: dict, rule: dict) -> bool:
    return sample['depth_mm'] + sample.get('error_mm', 0) <= rule['low_mm']


def running_windows(samples: list[dict], rule: dict) -> list[list[dict]]:
    """切成满足深度上界与间隔上界的极大样本组。

    低于阈值只代表读数低；``error_mm`` 已并入上界，避免把误差
    跨在门槛上的读数当成合规。
    """
    ordered = sorted(samples, key=lambda item: item['at'])
    windows: list[list[dict]] = []
    current: list[dict] = []
    for sample in ordered:
        if not _passes(sample, rule):
            if current:
                windows.append(current)
            current = []
            continue
        if current and sample['at'] - current[-1]['at'] > rule['max_gap_ms']:
            windows.append(current)
            current = []
        current.append(sample)
    if current:
        windows.append(current)
    return windows


def _judge_window(point: str, rows: list[dict], rule: dict,
                  witness_at: list[dict], required_duration_ms: int | None) -> Verdict:
    start, end = rows[0]['at'], rows[-1]['at']
    reasons: list[str] = []
    gaps = []
    for left, right in zip(rows, rows[1:]):
        gap = right['at'] - left['at']
        if gap > rule['max_gap_ms']:
            gaps.append((left['at'], right['at']))
    if gaps:
        reasons.append(f'{len(gaps)} 处间隔超过 {rule["max_gap_ms"]} ms')
    duration = end - start
    needed = rule['duration_ms'] if required_duration_ms is None else required_duration_ms
    if duration < needed:
        reasons.append(f'持续 {duration} ms 不足 {needed} ms')
    witness = None
    if not witness_at:
        reasons.append('缺少独立值守见证')
    else:
        inside = [row for row in witness_at if start <= row.get('at', -1) <= end]
        if not inside:
            reasons.append('见证不在本区间内')
        elif any('depth_mm' not in row for row in inside):
            reasons.append('见证没有读数')
        else:
            witness = inside[0].get('witness')
    return Verdict(point, not reasons, start, end, gaps, reasons, witness)


def judge(samples: list[dict], rule: dict, *, witness_at: list[dict] | None = None,
          required_duration_ms: int | None = None) -> Verdict:
    """取最长的合规区间判读；没有合规区间时说明被拒的原因。

    同一时段若有多段合规区间，取能同时满足时长且有见证的那一段；
    见证不落在任何合规段内，就不能靠这段读数成立。
    """
    point = rule['point']
    if not samples:
        return Verdict(point, False, 0, 0, [], ['没有观测'])
    windows = running_windows(samples, rule)
    if not windows:
        low = min(sample['depth_mm'] + sample.get('error_mm', 0) for sample in samples)
        return Verdict(point, False, 0, 0, [],
                       [f'所有样本的误差上界均超过 {rule["low_mm"]} mm（最小 {low} mm）'])
    seen = witness_at or []
    eligible = [rows for rows in windows
                if (rows[-1]['at'] - rows[0]['at'])
                >= (rule['duration_ms'] if required_duration_ms is None else required_duration_ms)]
    if eligible:
        with_witness = [rows for rows in eligible
                        if any(rows[0]['at'] <= row.get('at', -1) <= rows[-1]['at']
                               and 'depth_mm' in row for row in seen)]
        best = max(with_witness or eligible, key=lambda rows: (rows[-1]['at'] - rows[0]['at'], len(rows)))
    else:
        best = max(windows, key=lambda rows: (rows[-1]['at'] - rows[0]['at'], len(rows)))
    return _judge_window(point, best, rule, seen, required_duration_ms)


def continuous(sample_rows: list[dict], rules: list[dict], witnesses: list[dict],
               required_duration_ms: dict[str, int] | None = None) -> list[Verdict]:
    """按点位分组判读，同一时段重叠的独立见证各自核验。"""
    outputs = []
    for rule in rules:
        rows = [row for row in sample_rows if row['point'] == rule['point']]
        local = [row for row in witnesses if row['point'] == rule['point']]
        outputs.append(judge(rows, rule, witness_at=local,
                             required_duration_ms=(required_duration_ms or {}).get(rule['point'])))
    return outputs
