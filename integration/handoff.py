"""无线交接：一段窗口、一名外勤、两类工作不能并行。

窗口按整数毫秒切分，每时隙的帧量固定。旧盒末段取回与新探头首次同步
若并行，会破坏第一次同步，因此串行排程。外勤在窗口开始时按排程所在
第一点就位；换点计入走行时间。结果同时给出“只做一项”的两个单独方案
和串行方案，明确哪项排进本窗口、哪项顺延。
"""

from __future__ import annotations

from dataclasses import dataclass
import math


@dataclass(frozen=True)
class Task:
    name: str
    point: str
    slots: int


@dataclass(frozen=True)
class Planned:
    name: str
    point: str
    start_ms: int
    end_ms: int
    done: bool
    reason: str


class ScheduleError(ValueError):
    pass


def solo(*, window: tuple[int, int], slot_ms: int, task: Task) -> Planned:
    """只做这一项：外勤已在起点就位，不额外计走行。"""
    start = window[0]
    finish = start + task.slots * slot_ms
    done = finish <= window[1]
    return Planned(task.name, task.point, start, finish if done else window[1], done,
                   f'{task.slots} 个时隙' if done else '窗口不足')


def plan_handoff(*, window: tuple[int, int], slot_ms: int, tasks: list[Task],
                 walk_ms: dict[str, int], priority: list[str] | None = None) -> dict:
    """按优先级串行安排；换点计入走行，窗口内放不下的整体顺延。

    同一时隙只承载一项无线工作。若前一项结束时已过窗口，后续项一律
    顺延到下一窗口，不压缩时隙或并行。
    """
    if slot_ms <= 0 or window[1] <= window[0]:
        raise ScheduleError('无线窗口不成立')
    alternatives = [solo(window=window, slot_ms=slot_ms, task=task) for task in tasks]
    ordered = sorted(tasks, key=lambda task: (priority or []).index(task.name)
                     if priority and task.name in priority else len(priority or []))
    cursor = window[0]
    last = None
    plans: list[Planned] = []
    for task in ordered:
        if last is not None:
            cursor += walk_ms.get(task.point, 0)
        finish = cursor + task.slots * slot_ms
        done = cursor <= window[1] and finish <= window[1]
        plans.append(Planned(task.name, task.point, cursor, finish if done else window[1],
                             done, f'{task.slots} 个时隙串行' if done else '窗口不足，顺延'))
        if done:
            cursor = finish
            last = task.point
    return {'alternatives': alternatives, 'chosen_order': plans,
            'solo_feasible': [plan.name for plan in alternatives if plan.done]}


def fits(*, window: tuple[int, int], slot_ms: int, old_frames: int,
         frames_per_slot: int, backup_slots: int, workers: int) -> dict:
    """可行性摘要：单项能否独自完成，两项能否都塞进窗口。"""
    slots = (window[1] - window[0]) // slot_ms
    cache_slots = math.ceil(old_frames / frames_per_slot)
    return {'slots': slots, 'cache_slots': cache_slots,
            'one_at_a_time': max(cache_slots, backup_slots) <= slots,
            'both_serial': cache_slots + backup_slots <= slots,
            'workers': workers}
