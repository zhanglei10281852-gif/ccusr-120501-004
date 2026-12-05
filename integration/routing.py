"""候选路线：按净宽、在途限制和实际靠位筛选。

不按里程挑一条“虚拟可走的路”。每条弧都要当下成立的路段条件、
车辆净宽和收尾靠位；在途再上升的时段不进入可兑现计划。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Arc:
    road: str
    source: str
    target: str
    length_m: float
    safe_width_cm: int
    requires: tuple[str, ...]


def arcs(rows: list[dict]) -> list[Arc]:
    return [Arc(row['road'], row['from'], row['to'], row['normal_length_m'],
                row['safe_width_cm'], tuple(row['requires'])) for row in rows]


def changes_on(road: str, changes: list[dict]) -> list[dict]:
    return [change for change in changes if change['arc'] == road]


def traverse(arc: Arc, *, van_width_cm: int, start: int, end: int,
             changes: list[dict], open_sections: set[str]) -> dict:
    """一段路程是否可用：路宽、在途限宽和关闭时刻一起判断。

    只要车身通过该弧的时段与限宽/关闭时段相交，就不能作为可兑现路线。
    """
    if not set(arc.requires) & open_sections:
        return {'ok': False, 'reason': '所需路段未开通'}
    if arc.safe_width_cm < van_width_cm:
        return {'ok': False,
                'reason': f'实际净宽 {arc.safe_width_cm} 小于车宽 {van_width_cm}'}
    for change in changes_on(arc.road, changes):
        low, high = change['at']
        overlaps = start <= high and end >= low
        if not overlaps:
            continue
        limit = change.get('max_vehicle_width_cm')
        if limit is not None and van_width_cm > limit:
            return {'ok': False,
                    'reason': f'通过时段 {low}..{high} 内限宽 {limit} cm'}
        if change.get('closure_due') is not None and end > change['closure_due']:
            return {'ok': False,
                    'reason': f'须在 {change["closure_due"]} 前通过，抵达 {end} 超出'}
    return {'ok': True, 'reason': '路段条件成立'}


def plan(*, arcs_list: list[Arc], source: str, target: str, van_width_cm: int,
         depart_at: int, speed_m_per_ms: float, changes: list[dict],
         open_sections: set[str], berth_free: bool, berth_until: int,
         work_ms: int) -> dict:
    """逐段展开，保留所有能到目标的路线；对每个候选给出到达和收尾时间。

    在途限宽按整段通过的时段核对，而不只看出发时刻。
    """
    paths = []

    def walk(node: str, path: list[Arc], now: int, seen: set[str]):
        if node == target:
            paths.append({'arcs': path, 'arrive_at': now})
            return
        for arc in arcs_list:
            if arc.source != node or arc.road in seen:
                continue
            arrive = now + round(arc.length_m / speed_m_per_ms)
            verdict = traverse(arc, van_width_cm=van_width_cm, start=now, end=arrive,
                               changes=changes, open_sections=open_sections)
            if not verdict['ok']:
                continue
            walk(arc.target, path + [arc], arrive, seen | {arc.road})

    walk(source, [], depart_at, set())
    results = []
    for candidate in paths:
        if not candidate['arcs']:
            continue
        done = candidate['arrive_at'] + work_ms
        if not berth_free:
            results.append({'roads': [arc.road for arc in candidate['arcs']],
                            'arrive_at': candidate['arrive_at'],
                            'ok': False, 'reason': '靠位没有空闲位'})
        elif done > berth_until:
            results.append({'roads': [arc.road for arc in candidate['arcs']],
                            'arrive_at': candidate['arrive_at'],
                            'ok': False,
                            'reason': f'收尾 {done} 超过靠位时效 {berth_until}'})
        else:
            results.append({'roads': [arc.road for arc in candidate['arcs']],
                            'arrive_at': candidate['arrive_at'],
                            'ok': True, 'done_at': done})
    return {'routes': sorted(results, key=lambda item: item['arrive_at'])}
