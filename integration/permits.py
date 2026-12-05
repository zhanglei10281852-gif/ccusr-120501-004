"""路障、通行单和实际位置。

接续单只代表“可以尝试办理”，不能当作物料已到达；现场触点、
位置读回和设备时钟各自成证据。旧机认不出的代次保留给值守员，
不静默作废。
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Ticket:
    id: str
    vehicle: str
    route: str | None
    mode: int
    recognized: bool
    issued: tuple[int, int]
    expires: tuple[int, int]


def resolve_tickets(raw: list[dict], *, current_epoch: int, codes: list[dict],
                    offset: tuple[int, int]) -> list[Ticket]:
    """把旧接续单的本地时刻换算到共同时间，未知代次不猜测路线。"""
    names = {item['byte']: item['route'] for item in codes}
    rows = []
    for item in raw:
        recognized = item['epoch'] == current_epoch
        route = names.get(item['route_code']) if recognized else None
        issued = (item['issued_local'] + offset[0], item['issued_local'] + offset[1])
        expires = (item['expires_local'] + offset[0], item['expires_local'] + offset[1])
        rows.append(Ticket(str(item['ticket']), f"van-{item['vehicle']}", route,
                           item['mode'], recognized, issued, expires))
    return rows


@dataclass
class Entry:
    vehicle: str
    route: str | None
    ticket: str | None
    entered_at: tuple[int, int] | None
    partial_unload: bool = False
    standing_at: str | None = None
    retreat_only: bool = False
    evidence: list[str] = field(default_factory=list)


class PermitError(ValueError):
    pass


class Ledger:
    """按车辆保存“领到哪份单、实际进到哪、卸了多少”。"""

    def __init__(self):
        self.entries: dict[str, Entry] = {}

    def open_entry(self, vehicle: str, *, route: str, ticket: str,
                   entered_at: tuple[int, int]) -> Entry:
        entry = Entry(vehicle=vehicle, route=route, ticket=ticket, entered_at=entered_at,
                      evidence=[f'ticket:{ticket}'])
        self.entries[vehicle] = entry
        return entry

    def note_unload(self, vehicle: str, *, stop: str, crates: list[str]) -> Entry:
        entry = self.entries[vehicle]
        if entry.entered_at is None:
            raise PermitError(f'{vehicle} 尚未实际进场')
        entry.partial_unload = True
        entry.standing_at = stop
        entry.evidence.append(f'unload:{stop}:{",".join(crates)}')
        return entry

    def grant_retreat(self, vehicle: str, *, witness: str) -> Entry:
        entry = self.entries[vehicle]
        if not entry.partial_unload:
            raise PermitError('未落地货物不适用仅回撤资格')
        entry.retreat_only = True
        entry.evidence.append(f'retreat:{witness}')
        return entry

    def assign_berth(self, vehicle: str, *, stop: str) -> Entry:
        entry = self.entries[vehicle]
        if entry.retreat_only:
            raise PermitError('仅回撤资格不能受理新靠位')
        if entry.standing_at != stop:
            raise PermitError(f'{vehicle} 的实物仍在 {entry.standing_at}，不能同时算在 {stop}')
        entry.evidence.append(f'berth:{stop}')
        return entry
