"""Offline reader on the local road authority's position board."""
import hashlib
import json
from pathlib import Path
import sqlite3
import sys


receipt_path = Path(sys.argv[1]).resolve()
evidence = hashlib.sha256(Path(sys.argv[2]).read_bytes()).hexdigest()
with sqlite3.connect(receipt_path.as_uri() + '?mode=ro', uri=True) as db:
    db.row_factory = sqlite3.Row
    rows = [dict(row) for row in db.execute('SELECT * FROM import_receipts ORDER BY received_ms')]
by_ref = {row['ref']: row for row in rows}
for row in rows:
    if row['outcome'] == 'adopted':
        if row['incoming_map'] != row['installed_map'] or row['applied_ms'] is None:
            raise ValueError('adoption without matching installed map')
        if row['prior_ref']:
            prior = by_ref[row['prior_ref']]
            if prior['section'] != row['section'] or prior['outcome'] != 'mismatch':
                raise ValueError('correction does not refer to the local import refusal')
            if not row['pump_event'] or row['evidence_sha256'] != evidence:
                raise ValueError('reopen receipt lacks its own physical evidence')
print(json.dumps(rows, ensure_ascii=False))
