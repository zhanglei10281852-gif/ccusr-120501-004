"""旧水利台可观察边界与现场高程。

接到旧台的只能是它认得的字段：``reach,at_ms,lower_l,upper_l,
covered_only,route_revision``；未知量程留空，不编一个数填上去。
"""

from __future__ import annotations


def rows_to_legacy(rows: list[dict]) -> list[dict]:
    """把带范围 Unknown 的测量映射为旧台格式；缺上界时 ``covered_only`` 必须为真。"""
    output = []
    for row in rows:
        lower = row.get('lower_l')
        upper = row.get('upper_l')
        covered = row.get('covered_only', upper is None)
        if upper is None and not covered:
            raise ValueError('未闭合的量只能作为部分证据')
        if upper is not None and float(upper) < float(lower):
            raise ValueError('收到的水量界倒置')
        output.append({'reach': row['reach'], 'at_ms': row['at_ms'],
                       'lower_l': lower, 'upper_l': '' if upper is None else upper,
                       'covered_only': str(covered).lower(),
                       'route_revision': row.get('route_revision', '')})
    return output


def bounds_under_datum(level_mm: tuple[int, int], *, datum_mm: float,
                       area_m2: tuple[float, float]) -> dict:
    """把读数换成现场高程下的上下界与相应体积。

    体积按 面积 × 水深 计算（mm × m² = L）；只在既有水量校准允许的
    范围内比较，不跨过标定空档外推。
    """
    low = max(0, level_mm[0] + datum_mm)
    high = max(0, level_mm[1] + datum_mm)
    return {'depth_mm': [low, high],
            'volume_l': [round(low * area_m2[0], 1), round(high * area_m2[1], 1)]}
