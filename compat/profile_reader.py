"""旧路政端读取交付的横向剖面摘要。"""
import csv
import json
from pathlib import Path
import sys


with Path(sys.argv[1]).open(encoding='utf-8',newline='') as file:
    rows=list(csv.DictReader(file))
for row in rows:
    if int(row['low_mm'])>int(row['high_mm']) or int(row['nominal_width_cm'])<1:
        raise ValueError('输送的剖面范围不成立')
print(json.dumps(rows,ensure_ascii=False))
