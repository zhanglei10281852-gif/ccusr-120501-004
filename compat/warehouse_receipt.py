"""旧仓库按实感应和手持收件分别查看转运单。"""
import json
from pathlib import Path
import sys


doc=json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
departures={row['move']:set(row['ids']) for row in doc['unloading_handheld'] if row['type']=='depart-pallet'}
audits=[]
for received in doc['unloading_handheld']:
    if received['type']=='receive-pallet':
        if not set(received['ids'])<=departures.get(received['move'],set()):
            raise ValueError('实收件未出现在本次转运')
        audits.append({'at':received['at'],'stop':received['station'],'move':received['move'],'ids':received['ids']})
print(json.dumps({'rulebook':doc['rulebook'],'observations':audits},ensure_ascii=False))
