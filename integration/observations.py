"""观测段：对时、标定和覆盖。

三种被否定的捷径：

* 旧探头重启后 cycle 归零，不能拿周期号当唯一身份；
* 新探头的厂家换算是另一台设备的标定，不能套到旧探头上；
* 点位调换后旧零位不自动成立，必须有上岗见证。

段只覆盖设备确实在岗的时段；同一帧被两个网关分别收到只算一次。
"""

from __future__ import annotations

from bisect import bisect_right


class ClockError(ValueError):
    pass


def to_common(local: int, bounds: tuple[int, int], label: str = '') -> tuple[int, int]:
    """把设备本地毫秒按固定偏差换算成共同时间的下、上界。

    没有对时区间时直接报错，而不是默认零偏差。
    """
    lo, hi = bounds
    if hi < lo:
        raise ClockError(f'{label} 的对时区间倒置')
    return local + lo, local + hi


def clock_at(local: int, anchors: list[dict], label: str = '',
             local_key: str = 'local') -> tuple[int, int]:
    """按对时锚点线性插值，给出设备时刻对应的共同时间区间。

    ``anchors`` 每项给出 ``common: [lo, hi]`` 和 ``local_key`` 指定的设备时刻。
    区间外按最近锚点的偏差平推，不用远处的趋势外推。
    """
    if not anchors:
        raise ClockError(f'{label} 没有对时锚点')
    ordered = sorted(anchors, key=lambda row: row[local_key])
    lower = [(row['common'][0] - row[local_key]) for row in ordered]
    upper = [(row['common'][1] - row[local_key]) for row in ordered]
    positions = [row[local_key] for row in ordered]
    index = bisect_right(positions, local) - 1
    if index < 0:
        return local + lower[0], local + upper[0]
    if index >= len(ordered) - 1:
        return local + lower[-1], local + upper[-1]
    left, right = positions[index], positions[index + 1]
    span = right - left
    if span <= 0:
        return local + lower[index], local + upper[index]
    fraction = (local - left) / span
    return (local + round(lower[index] + (lower[index + 1] - lower[index]) * fraction),
            local + round(upper[index] + (upper[index + 1] - upper[index]) * fraction))


def split_boots(frames) -> list[list]:
    """按接收顺序识别重启。

    同一次启动内周期号可以回卷；重启的标志是 ``tick`` 明显回落。
    按接收顺序（而非 tick 大小）分组，才能保留被打断的启动代。
    """
    groups: list[list] = []
    high = None
    for frame in frames:
        if high is not None and frame.tick < high - 1000:
            groups.append([])
            high = None
        if high is None:
            groups.append([])
            high = frame.tick
        groups[-1].append(frame)
        high = max(high, frame.tick)
    return [group for group in groups if group]


def _calibration_at(setup: list[dict], node, tick: int):
    chosen = None
    for entry in setup:
        if entry['node'] == node and entry['active_from'] <= tick:
            chosen = entry
    if chosen is None:
        return None
    return (chosen['scale_mm'][1], chosen['scale_mm'][0],
            chosen['zero_pulse'], chosen['error_mm'], chosen['version'])


def _window_at(assignment: list[dict], node, start: int, end: int):
    for entry in assignment:
        if entry['node'] == node and entry['from'] <= start and end <= entry['until']:
            return entry
    return None


def _depth(pulse: int, scale_hi: int, scale_lo: int, zero: int, error: int) -> tuple[int, int]:
    """脉冲差按“脉冲/毫米”的比例区间换算；上界用较小比例。"""
    difference = pulse - zero
    if difference <= 0:
        return 0, error
    return (max(0, round(difference / scale_hi) - error),
            round(difference / scale_lo) + error)


def legacy_series(frames, *, node: int, setup: list[dict], clock: list[dict],
                  labels: dict[int, str] | None = None, assignment: list[dict],
                  forced_calibration: str | None = None,
                  offset: tuple[int, int] | None = None) -> list[dict]:
    """逐帧输出已标定、已对时的样本，供连续低水判读。

    两种对时来源：
    * ``clock`` 给出按启动代标签的锚点（可插值）；
    * ``offset`` 给出固定偏差（现场标签与同步对话转录的一致结果）。

    ``forced_calibration`` 用于现场已确认的标定版本优先于按 tick 选择的
    版本；否则按 ``active_from`` 选当时有效的标定。
    """
    samples = []
    for boot_index, group in enumerate(split_boots(frames)):
        label = (labels or {}).get(boot_index, f'unknown-{boot_index}')
        anchors = [entry for entry in clock if entry['probe_boot_label'] == label]
        if anchors:
            resolve = lambda tick: clock_at(tick, anchors, label)
        elif offset is not None:
            resolve = lambda tick: to_common(tick, offset, label)
        else:
            continue
        for frame in group:
            calibration = _forced(setup, node, forced_calibration) if forced_calibration else _calibration_at(setup, node, frame.tick)
            if calibration is None:
                continue
            scale_hi, scale_lo, zero, error, version = calibration
            low, high = resolve(frame.tick)
            window = _window_at(assignment, node, low, high)
            if window is None:
                continue
            depth_low, depth_high = _depth(frame.pulse, scale_hi, scale_lo, zero, error)
            samples.append({'point': window['point'], 'at': low, 'at_high': high,
                            'depth_mm': depth_low, 'depth_high_mm': depth_high,
                            'error_mm': depth_high - depth_low, 'calibration': version})
    return samples


def _forced(setup: list[dict], node, version: str | None):
    for entry in setup:
        if entry['node'] == node and entry['version'] == version:
            return (entry['scale_mm'][1], entry['scale_mm'][0],
                    entry['zero_pulse'], entry['error_mm'], entry['version'])
    return None


def coverage(samples: list[dict], *, max_gap_ms: int) -> list[dict]:
    """把样本合成覆盖段：同一标定、间隔不超过容忍空窗才连续。"""
    runs: list[dict] = []
    for sample in sorted(samples, key=lambda row: row['at']):
        tail = runs[-1] if runs else None
        if (tail and tail['calibration'] == sample['calibration']
                and sample['at'] - tail['end_ms'] <= max_gap_ms):
            tail['end_ms'] = sample['at']
            tail['samples'] += 1
        else:
            runs.append({'point': sample['point'], 'calibration': sample['calibration'],
                         'start_ms': sample['at'], 'end_ms': sample['at'],
                         'samples': 1})
    return runs


def modern_series(rows: list[dict], clock: list[dict], assignment: list[dict]) -> list[dict]:
    """B 型样本逐行对时；``setup`` 必须与对时表记录一致。

    对时表给出的是设备到共同时间的偏差区间 ``offset``，不是锚点序列，
    所以这里按固定偏差换算，不假定设备时钟速率与网关一致。
    """
    samples = []
    for row in rows:
        anchors = [entry for entry in clock
                   if entry['node'] == row['node'] and entry['boot'] == row['boot']
                   and entry['setup'] == row['setup']]
        if not anchors:
            continue
        offset = tuple(anchors[0]['offset'])
        low, high = to_common(row['tick'], offset, f"{row['node']}/{row['boot']}")
        window = _window_at(assignment, row['node'], low, high)
        if window is None:
            continue
        samples.append({'point': window['point'], 'at': low, 'at_high': high,
                        'depth_mm': row['depth_mm'], 'depth_high_mm': row['depth_mm'],
                        'error_mm': 0, 'calibration': row['setup']})
    return samples


def walkable(samples: list[dict], assignments: list[dict], *,
             start_ms: int, end_ms: int, tolerance_ms: dict[str, int]) -> list[dict]:
    """人工水尺见证：值守时段、点位和读数都成立才进入证据。"""
    rows = []
    for sample in samples:
        if sample['at'] < start_ms or sample['at'] > end_ms:
            continue
        holder = next((row for row in assignments
                       if row['point'] == sample['point'] and row['witness'] == sample['witness']
                       and row['from'] <= sample['at'] <= row['until']), None)
        if holder is None:
            continue
        rows.append({'point': sample['point'], 'witness': sample['witness'],
                     'at': sample['at'], 'depth_mm': sample['depth_mm'],
                     'tolerance_ms': tolerance_ms.get(sample['point'])})
    return rows
