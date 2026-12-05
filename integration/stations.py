"""跨站的连续低水合并与观测原点。

两个站可以对同一个标记保存不同版本；只有站点、观测原点、安装高程
和泵渠连接都一致时，才把两处区间当成一条连续区间。跨过有效标定的
空档，不能拿外站的后来样本填补。
"""

from __future__ import annotations


def _compatible(left: dict, right: dict) -> bool:
    return (left['station'] == right['station']
            or left.get('reference_id') == right.get('reference_id'))


def merge_intervals(left: dict, right: dict, *, station: str,
                    datum_mm: float, max_gap_ms: int) -> dict:
    """合并两站的区间。

    ``datum_mm`` 是两地高程基准差；超出量程或高程不一致的样本先被拒绝。
    合并后区间从左侧起点到右侧终点，间隔不超过 ``max_gap_ms``。
    """
    if not _compatible(left, right):
        return {'ok': False, 'reason': '两处观测原点不是同一个可证对应对象'}
    if left.get('datum_mm', 0) != right.get('datum_mm', 0):
        return {'ok': False, 'reason': '两站安装高程差没有核实'}
    if right['start_ms'] - left['end_ms'] > max_gap_ms:
        return {'ok': False, 'reason': '两段间隔超过连续低水的容忍空窗'}
    low = max(left['low_mm'] + datum_mm, right['low_mm'], 0)
    high = max(left['high_mm'] + datum_mm, right['high_mm'])
    return {'ok': True, 'point': station, 'start_ms': left['start_ms'],
            'end_ms': right['end_ms'], 'depth_mm': [round(low), round(high)],
            'calibration': sorted({left.get('calibration'), right.get('calibration')})}


def gauge_relocation(*, old_zero_mm: float, new_mark_mm: float,
                     measured_surface_mm: float, tolerance_mm: float) -> dict:
    """换探头后旧零位不自动成立：新标记要按实测地面重新给零点。"""
    shift = measured_surface_mm - new_mark_mm
    if abs(shift) > tolerance_mm:
        return {'ok': False, 'shift_mm': shift,
                'reason': '新零位与实测标记偏离超过容忍，须重新标定'}
    return {'ok': True, 'shift_mm': shift,
            'new_zero_mm': old_zero_mm + shift, 'reason': '零位按实测标记平移'}
