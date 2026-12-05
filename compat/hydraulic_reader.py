"""读取旧水利端接受的可观察边界。"""
import csv
import json
from pathlib import Path
import sys


with Path(sys.argv[1]).open(encoding='utf-8',newline='') as f:
    reports=list(csv.DictReader(f))
for row in reports:
    hi=row['upper_l']
    if not hi and row['covered_only']!='true':
        raise ValueError('未闭合量仅能作为部分证据')
    if hi and float(hi)<float(row['lower_l']):
        raise ValueError('收到的水量界倒置')
print(json.dumps(reports,ensure_ascii=False))
