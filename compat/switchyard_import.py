"""路政端离线读取本机路牌回单。"""
import hashlib
import json
from pathlib import Path
import sqlite3
import sys


receipt_path = Path(sys.argv[1]).resolve()
evidence = hashlib.sha256(Path(sys.argv[2]).read_bytes()).hexdigest()
actual_evidence = hashlib.sha256(Path(sys.argv[3]).read_bytes()).hexdigest()
with sqlite3.connect(receipt_path.as_uri() + '?mode=ro', uri=True) as db:
    db.row_factory = sqlite3.Row
    rows = [dict(row) for row in db.execute('SELECT * FROM import_receipts ORDER BY received_ms')]
by_ref = {row['ref']: row for row in rows}
for row in rows:
    if row['outcome'] == 'adopted':
        if row['incoming_map'] != row['installed_map'] or row['applied_ms'] is None:
            raise ValueError('已采用的来件必须匹配本机底图')
        if row['prior_ref']:
            prior = by_ref[row['prior_ref']]
            if prior['section'] != row['section'] or prior['outcome'] != 'mismatch':
                raise ValueError('修正单未引用本机相同路段的拒收回单')
            if not row['pump_event'] or row['evidence_sha256'] != evidence:
                raise ValueError('重开回单缺少相符的物理凭据')
    if row['outcome'] == 'actual-trip':
        prior = by_ref[row['prior_ref']]
        if prior['outcome'] != 'adopted' or prior['section'] != row['section']:
            raise ValueError('事后实测指向了其他路段或其他采用记录')
        if row['received_ms'] <= prior['applied_ms'] or row['evidence_sha256'] != actual_evidence:
            raise ValueError('后验实测须由当地台另行收到')
print(json.dumps(rows, ensure_ascii=False))
