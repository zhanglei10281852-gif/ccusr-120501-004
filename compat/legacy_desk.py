"""配送手持端现用的本地回单读取。"""
import json
from pathlib import Path
import sys


data=json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
raw=data['time_basis']
start=raw['local_to_common_lo_ms']
end=raw['local_to_common_hi_ms']
print(json.dumps([{'van':r['van'],'kind':r['kind'],'route':r['route'],'time_bounds':[r['local_ms']+start,r['local_ms']+end]}
                  for r in data['records']],ensure_ascii=False))
