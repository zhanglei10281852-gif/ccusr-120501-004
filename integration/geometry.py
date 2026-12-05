"""路段几何、轮带覆盖与剖面交付。

先确认观测确实覆盖车轮会经过的两条带，再谈能否通行。
只有一边读到水深、或镜头被旁车挡住，是“未测”，不能填成已测。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Band:
    low_cm: int
    high_cm: int

    def contains(self, value: int, radius: int = 0) -> bool:
        return self.low_cm - radius <= value <= self.high_cm + radius

    def fully_covered(self, offsets: list[int], radius: int) -> bool:
        """有效点的邻近区间并集必须盖满整条轮带，只碰到一处不算。"""
        spans = sorted((offset - radius, offset + radius) for offset in offsets)
        cursor = self.low_cm
        for low, high in spans:
            if high < cursor:
                continue
            if low > cursor:
                return False
            cursor = max(cursor, high)
            if cursor >= self.high_cm:
                return True
        return cursor >= self.high_cm


def bands_covered(samples: list[dict], bands: list[Band], *, radius_cm: int) -> dict:
    """有效点（quality=255）的邻近范围必须盖满每条轮带。"""
    valid = [sample for sample in samples if sample['quality'] == 255
             and sample['depth_mm'] >= 0]
    offsets = [sample['lateral_cm'] for sample in valid]
    blocks = []
    for band in bands:
        hits = [sample for sample in valid if band.contains(sample['lateral_cm'], radius_cm)]
        blocks.append({'band': [band.low_cm, band.high_cm],
                       'covered': band.fully_covered(offsets, radius_cm),
                       'hits': len(hits), 'depths': [sample['depth_mm'] for sample in hits]})
    return {'covered': all(block['covered'] for block in blocks), 'bands': blocks}


def gap_check(valid_offsets: list[int], *, max_gap_cm: int) -> list[tuple[int, int]]:
    ordered = sorted(valid_offsets)
    return [(left, right) for left, right in zip(ordered, ordered[1:])
            if right - left > max_gap_cm]


def usable_width(samples: list[dict], *, radius_cm: int) -> tuple[int, int] | None:
    """有效带的最外缘确定实际可通过的横向范围。"""
    valid = [sample for sample in samples if sample['quality'] == 255]
    if not valid:
        return None
    return (min(sample['lateral_cm'] for sample in valid) - radius_cm,
            max(sample['lateral_cm'] for sample in valid) + radius_cm)


def static_only(rows: list[dict]) -> list[dict]:
    """静止读头只有 ``stopped`` 为真时才给可用的轮带读数。"""
    return [row for row in rows if row['stopped']]


def profile_document(rows: list[dict]) -> str:
    """旧路政台接受的剖面：首行带量纲和现行物理宽度，附页给半开区间。"""
    header = 'profile,point_map,nominal_width_cm,low_mm,high_mm,defined_at'
    lines = [header]
    for row in rows:
        lines.append(','.join(str(row[key]) for key in
                              ('profile', 'point_map', 'nominal_width_cm',
                               'low_mm', 'high_mm', 'defined_at')))
    return '\n'.join(lines) + '\n'
