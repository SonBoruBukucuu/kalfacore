"""Controlled local-only requirement-aware repair probe, not an autonomous run.

The first candidate is a disclosed handwritten failure; only subsequent
bounded repairs use the configured loopback model. Restricted known-fixture
review, not a security sandbox or a retry of an earlier stopped chain.
"""
import argparse
import json
import os
import sys
import time
import uuid
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import project_review as review
import repair_loop
import server
from benchmarks import report_pilot

SEED = '''def basis_change(before, after):
    if type(before) is bool or type(after) is bool:
        raise ValueError
    if before < 0 or after < 0:
        raise ValueError
    if before == 0:
        return None
    return (before - after) * 10000 // before
'''


def seed_proposal(specs, task):
    fake = {'choices': [{'message': {'content': json.dumps({'files':{'basis_change.py':SEED}})},
                         'finish_reason':'stop'}]}
    with patch.object(server,'api',return_value=fake):
        return server.propose_package(specs,task)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run', action='store_true', required=True, help='Authorize at most two live local repair requests')
    args = p.parse_args()
    source = report_pilot.FIXTURE
    request = json.loads((source/'request.json').read_text(encoding='utf-8-sig'))
    catalog = request['catalog']
    trusted = {'test_basis_change.py':review.read(source,'test_basis_change.py')}
    hints = {k:v for k,v in catalog['repair_hints'].items() if k.startswith('test_basis_change.')}
    repair_loop.validate_hints(hints,list(trusted))
    server.BASE = os.getenv('LOCALCREW_BASE_URL','http://127.0.0.1:8484/v1').rstrip('/')
    server.MODEL = os.getenv('LOCALCREW_MODEL','qwen4-35b-a3b')
    server.REASONING_EFFORT = os.getenv('LOCALCREW_REASONING_EFFORT','none')
    if not any(row.get('id')==server.MODEL for row in server.api('/models').get('data',[])):
        p.error('Local model unavailable; no fallback')
    directory = ROOT/'.localcrew'/'smart_repair_probes'/uuid.uuid4().hex[:12]
    original = directory/'original'
    original.mkdir(parents=True)
    for n in report_pilot.SIGNATURES:
        (original/n).write_bytes(review.read(source,n))
    for n, raw in trusted.items():
        (original/n).write_bytes(raw)
    server.ROOT, server.METRICS, server.PACKAGES = str(original),directory/'metrics.jsonl',{}
    records=[]
    print('Results:',directory,flush=True)
    start=time.monotonic()
    result=repair_loop.run(original,[{'path':'basis_change.py','action':'edit'}],catalog['requirements']['basis_change.py'],
        list(trusted),[n for n in report_pilot.SIGNATURES if n!='basis_change.py'],5,directory/'execution',
        reviewer=report_pilot.make_reviewer(trusted,records),max_repairs=2,repair_hints=hints,initial_proposer=seed_proposal)
    report={'initial_candidate':'handwritten_seed_not_model_generated','result':result,'review':records,
            'live_local_calls_started':result['repairs_started'],'cloud_calls':0,'elapsed_seconds':round(time.monotonic()-start,2)}
    (directory/'summary.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2),flush=True)
    return 0 if result['status']=='verified_staged' else 1


if __name__=='__main__':
    raise SystemExit(main())
