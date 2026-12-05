"""现场报文解码。

每种格式的完整性检查都在这里完成；上层只接收已校验的记录，
损坏或半帧的数据不会进入观测或通行判断。
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import struct
import zlib


class WireError(ValueError):
    pass


@dataclass(frozen=True)
class LegacyFrame:
    node: int
    cycle: int
    tick: int
    pulse: int


def legacy_frames(chunks: list[bytes]) -> list[LegacyFrame]:
    """把同一网关按接收顺序拼接的字节流解成完整帧。

    字节流可能出现半帧、重复帧或失步；只返回 CRC 正确的完整帧，
    失步时向后寻找下一个 ``a5 5a`` 头。
    """
    stream = b''.join(chunks)
    frames: list[LegacyFrame] = []
    i = 0
    while i + 2 <= len(stream):
        start = stream.find(b'\xa5\x5a', i)
        if start < 0:
            break
        if start + 3 > len(stream):
            break
        length = stream[start + 2]
        end = start + 3 + length
        if end + 4 > len(stream):
            break
        payload = stream[start + 3:end]
        checksum = struct.unpack_from('<I', stream, end)[0]
        if zlib.crc32(payload) != checksum or length != 9:
            i = start + 1
            continue
        node, cycle, tick, pulse = struct.unpack('<BHIH', payload)
        frames.append(LegacyFrame(node, cycle, tick, pulse))
        i = end + 4
    return frames


def frames_by_receive(rows: list[dict]) -> list[tuple[int, str, LegacyFrame]]:
    """逐网关按接收顺序解析，帧记录由哪个网关、什么收时刻完成。

    同一帧可能被两个网关各收到一片，帧只在其中一个网关的缓冲里完整；
    返回三元组以便上层按共同接收时刻合并并去重。
    """
    buffered: dict[str, bytes] = {}
    result: list[tuple[int, str, LegacyFrame]] = []
    for row in rows:
        gateway = row['gateway']
        buffered[gateway] = buffered.get(gateway, b'') + bytes.fromhex(row['chunk_hex'])
        stream = buffered[gateway]
        consumed = 0
        while consumed + 2 <= len(stream):
            start = stream.find(b'\xa5\x5a', consumed)
            if start < 0:
                consumed = len(stream)
                break
            if start + 3 > len(stream):
                consumed = start
                break
            length = stream[start + 2]
            end = start + 3 + length
            if end + 4 > len(stream):
                consumed = start
                break
            payload = stream[start + 3:end]
            checksum = struct.unpack_from('<I', stream, end)[0]
            if zlib.crc32(payload) != checksum or length != 9:
                consumed = start + 1
                continue
            node, cycle, tick, pulse = struct.unpack('<BHIH', payload)
            result.append((row['receive_ms'], gateway, LegacyFrame(node, cycle, tick, pulse)))
            consumed = end + 4
        buffered[gateway] = stream[consumed:]
    return result


def modern_rows(text: str) -> list[dict]:
    """逐行读取 B 型探头的 JSON。字段缺失或代次缺失的行直接报错。"""
    rows = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as error:
            raise WireError(f'第 {number} 行不是 JSON') from error
        for key in ('node', 'boot', 'seq', 'tick', 'depth_mm', 'setup'):
            if key not in row:
                raise WireError(f'第 {number} 行缺少 {key}')
        rows.append(row)
    return rows


def legacy_tickets(data: bytes) -> list[dict]:
    """旧车端接续单：20 字节正文 + CRC32，mode 0/1/2 按位解释。"""
    if len(data) % 24:
        raise WireError('接续单长度不是 24 字节的整数倍')
    rows = []
    for offset in range(0, len(data), 24):
        magic, epoch, ticket, issued, expires, route, mode, vehicle = struct.unpack_from(
            '<HHIIIBBH', data, offset)
        checksum, = struct.unpack_from('<I', data, offset + 20)
        if magic != 0x1A7D or zlib.crc32(data[offset:offset + 20]) != checksum:
            raise WireError(f'偏移 {offset} 的接续单校验失败')
        if mode not in (0, 1, 2):
            raise WireError(f'接续单 {ticket} 的 mode={mode} 未知')
        rows.append({'ticket': ticket, 'epoch': epoch, 'route_code': route,
                     'mode': mode, 'vehicle': vehicle,
                     'issued_local': issued, 'expires_local': expires})
    return rows


def pump_contacts(data: bytes) -> list[dict]:
    """旧泵 10 字节触点 + CRC32。flags 位0 运行、位1 干转、位2 现场断开。"""
    if len(data) % 14:
        raise WireError('泵触点长度不是 14 字节的整数倍')
    rows = []
    for offset in range(0, len(data), 14):
        pump, boot, tick, flags, stage = struct.unpack_from('<HHIBB', data, offset)
        checksum, = struct.unpack_from('<I', data, offset + 10)
        if zlib.crc32(data[offset:offset + 10]) != checksum:
            raise WireError(f'偏移 {offset} 的泵触点校验失败')
        rows.append({'pump': pump, 'boot': boot, 'tick': tick, 'stage': stage,
                     'running': bool(flags & 1), 'dry_run': bool(flags & 2),
                     'locally_cut': bool(flags & 4)})
    return rows


def inflow_records(data: bytes) -> list[dict]:
    """累计量 10 字节 + CRC32；counter 为 0.1 L，16 位回卷。"""
    if len(data) % 14:
        raise WireError('累计量长度不是 14 字节的整数倍')
    rows = []
    for offset in range(0, len(data), 14):
        device, boot, tick, counter, range_id, flags = struct.unpack_from(
            '<BB I H B B', data, offset)
        checksum, = struct.unpack_from('<I', data, offset + 10)
        if zlib.crc32(data[offset:offset + 10]) != checksum:
            raise WireError(f'偏移 {offset} 的累计量校验失败')
        rows.append({'device': device, 'boot': boot, 'tick': tick,
                     'counter': counter, 'range_id': range_id,
                     'over_range': bool(flags & 1), 'declared_reverse': bool(flags & 2)})
    return rows


def survey_scans(data: bytes) -> list[dict]:
    """运动探头扫描帧：14 字节头、count 个 5 字节样本、CRC32。"""
    scans = []
    offset = 0
    while offset < len(data):
        if offset + 14 > len(data):
            raise WireError('扫描帧头被截断')
        magic, boot, scan, tick, heading, count = struct.unpack_from(
            '<HHH I h H', data, offset)
        end = offset + 14 + count * 5
        if magic != 0x552B or end + 4 > len(data):
            raise WireError(f'偏移 {offset} 的扫描帧头不成立')
        checksum, = struct.unpack_from('<I', data, end)
        if zlib.crc32(data[offset:end]) != checksum:
            raise WireError(f'扫描 {scan} 校验失败')
        samples = []
        for index in range(count):
            lateral, depth, quality = struct.unpack_from('<hhB', data, offset + 14 + index * 5)
            samples.append({'lateral_cm': lateral, 'depth_mm': depth,
                            'quality': quality})
        scans.append({'boot': boot, 'scan': scan, 'tick': tick,
                      'heading_deg': heading / 10, 'samples': samples})
        offset = end + 4
    return scans
