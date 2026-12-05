"""两个独立现场柜的最小客户端。

柜体各自上电、各自重启，顺序号只在柜内有效。调度重开时按持久业务
标识比对实际触点，不把“没收到回包”当成尚未执行。
"""

from __future__ import annotations

import json
import socket


class PanelError(ValueError):
    pass


class Panel:
    def __init__(self, host: str, port: int, timeout: float = 5.0):
        self.address = (host, port)
        self.timeout = timeout

    def call(self, command: dict) -> dict | None:
        with socket.create_connection(self.address, timeout=self.timeout) as link:
            link.sendall(json.dumps(command).encode() + b'\n')
            reply = b''
            while not reply.endswith(b'\n'):
                chunk = link.recv(2048)
                if not chunk:
                    break
                reply += chunk
        if not reply:
            return None
        return json.loads(reply)

    def inspect(self) -> dict:
        reply = self.call({'kind': 'inspect'})
        if reply is None:
            raise PanelError('柜体没有应答')
        return reply

    def prepare(self, *, epoch: int, operation: str, action: str) -> dict:
        reply = self.call({'kind': 'prepare', 'epoch': epoch, 'operation': operation,
                           'action': action})
        if reply is None:
            raise PanelError('准备动作没有回包，须到柜体现场核对')
        if reply.get('kind') != 'prepared':
            raise PanelError(f'准备被拒: {reply}')
        return reply

    def apply(self, *, epoch: int, operation: str, action: str, ticket: str) -> dict | None:
        """现场采用。返回 None 表示连接已断，不代表动作没有执行。"""
        return self.call({'kind': 'apply', 'epoch': epoch, 'operation': operation,
                          'action': action, 'ticket': ticket})


def reconcile(panel_state: dict, expected: dict) -> list[dict]:
    """把业务标识逐个对到柜体的实际采用记录。

    ``expected`` 每项是 ``{operation, action}``。柜体记录按启动代比对，
    重启后同一顺序号并不代表同一动作。
    """
    applied = {row['operation']: row for row in panel_state.get('locally_applied', [])}
    results = []
    for item in expected:
        row = applied.get(item['operation'])
        if row is None:
            results.append({**item, 'state': 'missing', 'contact': panel_state.get('contact')})
        elif row['action'] != item['action']:
            results.append({**item, 'state': 'different-action', 'actual': row['action']})
        else:
            results.append({**item, 'state': 'applied', 'epoch': row['epoch']})
    return results
