"""流量证据的时段代数。

两侧累计量各自带时钟误差；只有重叠的起止区间、同一实际管渠和同时
覆盖的流量界才能拼接。缺一端即当段没有双侧净流量证据。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Interval:
    meter: str
    port: str
    reach: str
    channel: str
    start: tuple[int, int]
    end: tuple[int, int]
    low_l_s: float
    high_l_s: float


def intervals(rows: list[dict]) -> list[Interval]:
    return [Interval(row['meter'], row['port'], row['reach'], row['channel'],
                     tuple(row['start']), tuple(row['end']),
                     row['flow_l_s'][0], row['flow_l_s'][1]) for row in rows]


def usable_window(left: Interval, right: Interval) -> tuple[int, int] | None:
    """保守交叠：只有两侧都确定覆盖的时段才算数。

    起点取两侧起点上界（都保证已开始），终点取两侧终点下界（都保证
    尚未结束），因此落在两个误差区间之内，不会把未观测时刻算进通行。
    """
    if left.reach != right.reach or left.channel != right.channel:
        return None
    start = max(left.start[1], right.start[1])
    end = min(left.end[0], right.end[0])
    if end <= start:
        return None
    return start, end


def net(left: Interval, right: Interval) -> tuple[float, float] | None:
    """只有接在同一管渠、同一实际区间的两个端口才给出净流量界。"""
    if left.port == right.port:
        return None
    window = usable_window(left, right)
    if window is None:
        return None
    lo = right.low_l_s - left.high_l_s
    hi = right.high_l_s - left.low_l_s
    if hi <= 0:
        return None
    return round(max(0.0, lo), 2), round(hi, 2)


def covered_pairs(rows: list[Interval]) -> list[dict]:
    """按测量轮次配对，再用重叠的起止边界确认两侧确实覆盖同一段。

    同一管渠上按起始时刻排列的进口段与出口段各成一轮；跨轮比对只
    用于确认时间上相接，不把两轮拼成一个界。
    """
    pairs = []
    for channel in {row.channel for row in rows}:
        inlet = sorted((row for row in rows if row.port == 'I2' and row.channel == channel),
                       key=lambda row: row.start)
        outlet = sorted((row for row in rows if row.port == 'O2' and row.channel == channel),
                        key=lambda row: row.start)
        for left, right in zip(inlet, outlet):
            if left.reach != right.reach:
                continue
            window = usable_window(left, right)
            if window:
                pairs.append({'meters': [left.meter, right.meter],
                              'window': window, 'net_l_s': net(left, right),
                              'inlet_bounds': [list(left.start), list(left.end)],
                              'outlet_bounds': [list(right.start), list(right.end)]})
    return pairs


def _touch(left: tuple[int, int], right: tuple[int, int]) -> bool:
    """两个边界区间有没有重叠：lower 与 upper 各自相交。"""
    return max(left[0], right[0]) <= min(left[1], right[1])


def bilateral_chain(rows: list[Interval]) -> list[dict]:
    """把逐段的双侧证据按“两端边界都重叠”的条件接起来。

    只有进口边界和出口边界同时相接，才允许把两段当成连续覆盖；
    缺任一端就在此处断开，不把两侧时间拼成一段。本资料中第二轮的
    进口早于出口起点，界限并不可靠，因此仍各自成段。
    """
    pairs = [pair for pair in covered_pairs(rows) if pair['net_l_s'] is not None]
    pairs.sort(key=lambda pair: pair['window'][0])
    chain: list[dict] = []
    for pair in pairs:
        tail = chain[-1] if chain else None
        if (tail and _touch(tail['inlet_bounds'][1], pair['inlet_bounds'][0])
                and _touch(tail['outlet_bounds'][1], pair['outlet_bounds'][0])):
            tail['end'] = max(tail['end'], pair['window'][1])
            tail['segments'] += 1
            tail['net_l_s'] = [min(tail['net_l_s'][0], pair['net_l_s'][0]),
                               max(tail['net_l_s'][1], pair['net_l_s'][1])]
            tail['inlet_bounds'][1] = pair['inlet_bounds'][1]
            tail['outlet_bounds'][1] = pair['outlet_bounds'][1]
        else:
            chain.append({'start': pair['window'][0], 'end': pair['window'][1],
                          'net_l_s': list(pair['net_l_s']), 'segments': 1,
                          'inlet_bounds': [pair['inlet_bounds'][0], pair['inlet_bounds'][1]],
                          'outlet_bounds': [pair['outlet_bounds'][0], pair['outlet_bounds'][1]]})
    return chain


def locked_bounds(offers: list[dict]) -> dict:
    """两只固有限流装置同时有效时，取最早失效的一端作为可用期。

    两端必须指向同一实际管渠；任一端的界都可能被独立触点推翻，
    所以只给出交集。两端界不相交时不发通行窗口。
    """
    if not offers:
        return {'ok': False, 'reason': '没有限流凭据'}
    reaches = {offer['reach'] for offer in offers}
    channels = {offer['channel'] for offer in offers}
    if len(reaches) != 1 or len(channels) != 1:
        return {'ok': False, 'reason': '限流凭据指向不同的管渠'}
    lo = max(offer['bound_l_s'][0] for offer in offers)
    hi = min(offer['bound_l_s'][1] for offer in offers)
    until = min(offer['valid_until'] for offer in offers)
    after = max(offer['received_at'] for offer in offers)
    return {'ok': lo <= hi, 'bound_l_s': [lo, hi],
            'usable': [after, until],
            'reason': None if lo <= hi else '两端界不相交'}
