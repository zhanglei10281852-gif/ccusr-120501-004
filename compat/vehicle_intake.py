"""旧车载终端的接续单读取入口。"""
from pathlib import Path
import json
import struct
import sys
import zlib


path=Path(sys.argv[1]); spec=json.loads(path.with_suffix('.json').read_text(encoding='utf-8'))
names={item['byte']:item['route'] for item in spec['codes']}
stream=path.read_bytes()
rows=[]
while stream:
    magic,epoch,ticket,issued,expires,route,mode,vehicle=struct.unpack_from('<HHIIIBBH',stream)
    checksum,=struct.unpack_from('<I',stream,20)
    if magic!=0x1a7d or zlib.crc32(stream[:20])!=checksum:
        raise ValueError('路单签入的介质数据损坏')
    rows.append({'id':ticket,'vehicle':vehicle,'recognized':epoch==spec['epoch'],'mode':mode,
                 'route':names.get(route),'issued':issued,'expires':expires})
    stream=stream[24:]
print(json.dumps(rows,ensure_ascii=False))
