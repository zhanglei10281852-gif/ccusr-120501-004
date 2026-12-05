"""泵档、工况和排放去向。

新泵可以下发几段依次检查的低流量工况，旧泵只有现场值守开的当前档。
响应“已开始”必须核对输出管和实际流量；旧档流量不能替新投放点作证。
"""

from __future__ import annotations

from dataclasses import dataclass


class StageError(ValueError):
    pass


@dataclass
class StageReport:
    plan: str
    stage: int
    action: str
    pipe: str | None
    litres_per_min: float
    at_ms: int | None


def check_scenario(scenario: dict, pipes: list[dict], reports: list[dict]) -> dict:
    """把设备回报逐条对到计划目标。

    ``plan_received`` 不代表已经进入任何工况；只有 ``started`` 且
    流量落在目标区间、输出管与目标一致，才算真正进入该工况。
    """
    targets = {item['pipe']: item for item in scenario.get('targets', [])}
    actual = [row for row in reports if row.get('plan') == scenario['id']]
    problems = []
    entered = []
    for row in actual:
        pipe = row.get('pipe')
        if row['action'] == 'plan_received':
            continue
        if row['action'] == 'started':
            target = targets.get(pipe)
            if target is None:
                problems.append(f'工况 {row["stage"]} 报了计划外输出管 {pipe}')
                continue
            if not target['min'] <= row['litres_per_min'] <= target['max']:
                problems.append(f'工况 {row["stage"]} 流量 {row["litres_per_min"]} 不在 '
                                f'{target["min"]}..{target["max"]}')
                continue
            entered.append({'stage': row['stage'], 'pipe': pipe,
                            'litres_per_min': row['litres_per_min']})
        elif row['action'] == 'local_cut':
            entered.append({'stage': row['stage'], 'pipe': pipe, 'litres_per_min': 0,
                            'cut': True})
    return {'plan': scenario['id'], 'entered': entered, 'problems': problems,
            'complete': bool(entered) and not problems}


def check_bypass(old_stage: dict, actual_outlet: str, pipes: list[dict]) -> dict:
    """旁通换过排放点后，旧档流量不再代表新投放点。"""
    pipe = next((item for item in pipes if item['id'] == actual_outlet), None)
    if pipe is None:
        return {'ok': False, 'reason': f'没有 {actual_outlet} 的输出管记录'}
    if old_stage.get('pipe') != actual_outlet:
        return {'ok': False, 'reason': '旧档的流量属于旧输出管，须在新投放点重新测定',
                'pipe': pipe['id']}
    return {'ok': True, 'pipe': pipe['id']}


def local_stop(state: dict, *, pump_running: bool) -> dict:
    """就地停止只认本机触点；已接收的停泵安排不是恢复可通行的证据。"""
    if not pump_running:
        return {'now_running': False, 'source': 'contact'}
    return {'now_running': True, 'source': 'contact', 'can_stop': True,
            'note': '现场值守员可按原位置停止，撤出通道保留'}
