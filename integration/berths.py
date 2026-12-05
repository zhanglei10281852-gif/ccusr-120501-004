"""靠位、实卸与转运。

同一实物不能同时算在两个站点；退到备用靠位要看装卸台的实际反馈。
未检货物从旁门接到暂存位，必须有一次安全转运记录才算到达。
"""

from __future__ import annotations

from dataclasses import dataclass


class BerthError(ValueError):
    pass


@dataclass
class Cargo:
    ids: list[str]
    station: str
    counted: bool = True
    record_kept: bool = True


@dataclass
class Stop:
    id: str
    section: str
    valid_until: int
    berths: int
    occupied: int = 0


class Yard:
    """一条实物的去向账。"""

    def __init__(self):
        self.cargo: dict[str, Cargo] = {}

    def unload(self, *, station: str, stop: str, ids: list[str], at: int) -> Cargo:
        for crate in ids:
            if crate in self.cargo:
                raise BerthError(f'{crate} 已在 {self.cargo[crate].station} 落位')
        cargo = Cargo(ids=list(ids), station=station)
        for crate in ids:
            self.cargo[crate] = cargo
        return cargo

    def transfer(self, *, ids: list[str], from_station: str, to_station: str,
                 received_at: int, by: str) -> Cargo:
        """一次安全转运：搬出端登记，接收端按实际到货反馈确认。

        转运后货物只在目的站，接收反馈到达前不计入可用库存。
        """
        moving = list(ids)
        for crate in moving:
            cargo = self.cargo.get(crate)
            if cargo is None or cargo.station != from_station:
                raise BerthError(f'{crate} 不在 {from_station}')
            if not cargo.counted:
                raise BerthError(f'{crate} 仍处在转运中')
        for crate in moving:
            self.cargo[crate] = Cargo([crate], to_station, counted=False)
        return self.cargo[moving[0]]

    def receive(self, *, ids: list[str], station: str, at: int) -> Cargo:
        for crate in ids:
            cargo = self.cargo.get(crate)
            if cargo is None or cargo.station != station:
                raise BerthError(f'{crate} 没有到场记录')
            cargo.counted = True
        return Cargo(ids, station, counted=True)

    def locations(self, ids: list[str]) -> list[dict]:
        return [{'crate': crate, 'station': self.cargo[crate].station,
                 'counted': self.cargo[crate].counted}
                for crate in ids]


def admit(stops: dict[str, Stop], *, stop: str, at: int, width_cm: int,
          required_cm: int) -> dict:
    """按实际空闲位与净宽受理；已满或净宽不足时应候停而不是硬塞。"""
    target = stops[stop]
    if at > target.valid_until:
        return {'stop': stop, 'ok': False, 'reason': '靠位时效已过', 'queue': True}
    free = target.berths - target.occupied
    if free <= 0:
        return {'stop': stop, 'ok': False, 'reason': '靠位已满', 'queue': True}
    if width_cm < required_cm:
        return {'stop': stop, 'ok': False, 'reason': f'净宽 {width_cm} 小于 {required_cm}',
                'queue': True}
    target.occupied += 1
    return {'stop': stop, 'ok': True, 'free_after': target.berths - target.occupied}
