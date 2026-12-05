"""Local synthetic pump and barrier electronics, each with independent custody."""

import argparse
from dataclasses import dataclass, field
import json
import secrets
from socketserver import StreamRequestHandler, TCPServer


@dataclass
class Panel:
    role: str
    epoch: int = 1
    armed: dict = field(default_factory=dict)
    applied: list = field(default_factory=list)
    sequence: int = 0
    first_drop: bool = True
    first_restart: bool = True
    mechanical: str = 'old-drain'

    def operate(self, command):
        kind = command.get('kind')
        if kind == 'inspect':
            return {'kind': 'status', 'panel': self.role, 'epoch': self.epoch,
                    'contact': self.mechanical, 'locally_applied': self.applied}
        if command.get('epoch') != self.epoch:
            return {'kind': 'outdated-epoch', 'epoch': self.epoch}
        if kind == 'prepare':
            action = command.get('action')
            expected = {'pump': {'detour-drain', 'isolated'},
                        'gate': {'return-spur-C', 'closed', 'new-S1'}}
            if action not in expected[self.role] or not command.get('operation'):
                return {'kind': 'invalid'}
            self.sequence += 1
            ticket = secrets.token_hex(8)
            self.armed[ticket] = (command['operation'], action)
            return {'kind': 'prepared', 'ticket': ticket, 'order': self.sequence,
                    'epoch': self.epoch}
        if kind != 'apply':
            return {'kind': 'invalid'}
        if self.role == 'gate' and self.first_restart:
            self.first_restart = False
            self.epoch += 1
            self.sequence = 0
            self.mechanical = 'closed'
            self.armed.clear()
            self.applied.clear()
            return None
        operation = self.armed.pop(command.get('ticket'), None)
        if operation is None or operation != (command.get('operation'), command.get('action')):
            return {'kind': 'unprepared', 'epoch': self.epoch}
        self.mechanical = operation[1]
        self.applied.append({'operation': operation[0], 'action': operation[1], 'epoch': self.epoch})
        if self.role == 'pump' and self.first_drop:
            self.first_drop = False
            return None
        return {'kind': 'contact', 'epoch': self.epoch, 'contact': self.mechanical, 'operation': operation[0]}


class Wire(StreamRequestHandler):
    def handle(self):
        line = self.rfile.readline(2048)
        try:
            command = json.loads(line)
            if not isinstance(command, dict):
                return
        except (UnicodeDecodeError, ValueError):
            return
        reply = self.server.panel.operate(command)
        if reply is not None:
            self.wfile.write(json.dumps(reply).encode() + b'\n')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('role', choices=('pump', 'gate'))
    parser.add_argument('port', type=int)
    options = parser.parse_args()
    default = 'old-drain' if options.role == 'pump' else 'return-spur-C'
    with TCPServer(('127.0.0.1', options.port), Wire) as server:
        server.panel = Panel(options.role, mechanical=default)
        print(server.server_address[1], flush=True)
        server.serve_forever()


if __name__ == '__main__':
    main()
