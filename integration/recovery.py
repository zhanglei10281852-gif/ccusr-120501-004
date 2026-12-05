"""现场柜的联调记录：调度重开时按业务标识对照实际触点。

不把“回包没到”当成“还没执行”，也不把柜体的本机顺序号当成跨启动身份。
"""

from __future__ import annotations

def reconcile_round(*, pump_state: dict, gate_state: dict,
                    old_operations: list[dict]) -> dict:
    """把上一批未确认的业务动作逐个对到两个柜的实际状态。

    每个 ``old_operations`` 项给出 ``panel``（pump/gate）、``operation``
    和期望的 ``action``；结果标明已执行、动作不同或要在当前启动代重新取票。
    """
    results = []
    for item in old_operations:
        state = pump_state if item['panel'] == 'pump' else gate_state
        applied = [row for row in state['locally_applied']
                   if row['operation'] == item['operation']]
        if not applied:
            results.append({**item, 'state': 'needs-new-ticket',
                            'epoch': state['epoch']})
        elif applied[-1]['action'] != item['action']:
            results.append({**item, 'state': 'different-action',
                            'actual': applied[-1]['action']})
        else:
            results.append({**item, 'state': 'already-applied',
                            'epoch': applied[-1]['epoch']})
    return {'pump_contact': pump_state['contact'], 'gate_contact': gate_state['contact'],
            'pump_epoch': pump_state['epoch'], 'gate_epoch': gate_state['epoch'],
            'operations': results}


def gate_open_requires(*, old_vehicle: dict, new_vehicle: dict,
                       hydraulics: dict, witness: dict) -> dict:
    """开新进场方向前，要同时有旧车过闸回执、新任务水位覆盖和现场见证。"""
    reasons = []
    if witness.get('at_return_gate') is None:
        reasons.append('缺少旧车到回撤口的现场见证')
    if witness.get('clears_barrier_at') is None:
        reasons.append('旧车还没通过回撤闸')
    if old_vehicle.get('partial_unload_at') is None:
        reasons.append('旧车没有已实卸记录，不能按回撤资格办理')
    if hydraulics['alternative_actual_clear_after'] > new_vehicle['request_at']:
        reasons.append('新任务水位在请求时刻尚未证明清出')
    if new_vehicle['berth_until'] > hydraulics['alternative_safe_until']:
        reasons.append('新任务收尾超过清水时段')
    if new_vehicle['earliest_arrival'] < witness.get('clears_barrier_at', 0):
        reasons.append('新任务到达早于旧车过闸')
    return {'ok': not reasons, 'reasons': reasons,
            'gate_from': 'return-spur-C' if reasons else 'new-S1'}


def recheck_after_clear(*, old_vehicle: dict, new_vehicle: dict, hydraulics: dict) -> dict:
    """在清水时段内重新受理同一新车。

    同一请求在清出时刻之后才成立；若它落位到靠位时效和水位时段之外，
    仍应转为候停或上报不可兑现，不因为稍后水位变好就改写原来那一笔。
    """
    at = max(new_vehicle['request_at'], hydraulics['alternative_actual_clear_after'])
    if at > new_vehicle['berth_until']:
        return {'ok': False, 'recheck_at': at, 'reason': '靠位时效已过，须上报候停'}
    attempt = dict(new_vehicle, request_at=at)
    return gate_open_requires(old_vehicle=old_vehicle, new_vehicle=attempt,
                              hydraulics=hydraulics, witness=old_vehicle)


def pump_local_stop(contact_rows: list[dict]) -> dict:
    """就地停泵只认本机触点；运行位与干转位分别看。"""
    latest = contact_rows[-1]
    return {'running': latest['running'], 'dry_run': latest['dry_run'],
            'locally_cut': latest['locally_cut'],
            'source': 'device-contact',
            'can_reopen': False if latest['locally_cut'] else latest['running']}
