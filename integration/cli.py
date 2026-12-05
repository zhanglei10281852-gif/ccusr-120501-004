"""联调命令行入口。

    python -m integration observe
    python -m integration handoff
    python -m integration permits
    python -m integration flow
    python -m integration survey
    python -m integration yard
    python -m integration routes

只读取 ``fixtures/`` 的合成资料，不连接外部服务。
"""

from __future__ import annotations

import argparse
import json

from . import demo


COMMANDS = {
    'observe': demo.observe,
    'handoff': demo.handoff_plan,
    'permits': demo.permit_rows,
    'flow': demo.flow_rows,
    'survey': demo.survey,
    'yard': demo.yard,
    'routes': demo.routes,
}


def main() -> None:
    parser = argparse.ArgumentParser(prog='python -m integration')
    parser.add_argument('command', choices=sorted(COMMANDS))
    options = parser.parse_args()
    print(json.dumps(COMMANDS[options.command](), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
