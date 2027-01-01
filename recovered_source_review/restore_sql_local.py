#!/usr/bin/env python3
"""Restore exactly one original local-only SQL from its preserved literal blocks. No SQL execution."""
import argparse,hashlib,json,pathlib
ap=argparse.ArgumentParser();ap.add_argument('bundle');ap.add_argument('output');ap.add_argument('--sha256',required=True);a=ap.parse_args()
p=pathlib.Path(a.bundle);q=pathlib.Path(a.output)
raw=(p/'TEMPLATE.sql').read_bytes().decode('utf-8')
for block in json.loads((p/'LOCAL_BINDINGS.json').read_text(encoding='utf-8')):
 if raw.count(block['marker'])!=1:raise SystemExit('Unexpected marker count')
 raw=raw.replace(block['marker'],block['original'],1)
b=raw.encode('utf-8')
if hashlib.sha256(b).hexdigest()!=a.sha256:raise SystemExit('SHA256 mismatch; no output written')
with q.open('xb') as f:f.write(b)
print('EXACT_ORIGINAL_RESTORED='+str(q))
