"""Local-only pilot for a useful raw-cloud-usage report library.

The fixed new source/test fixture has a narrow syntax allowing no arbitrary
imports, attributes, loops or external effects. This review is NOT a sandbox.
For arbitrary projects use the separate human-reviewed project_pilot CLI.
"""
import argparse
import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import project_pilot
import project_review as review
import server
from benchmarks.three_way import safe_source

FIXTURE = ROOT / 'pilots' / 'usage_report'
SIGNATURES = {
    'uncached.py': ('uncached', ['input_count', 'cached_count'], []),
    'raw_total.py': ('raw_total', ['input_count', 'output_count'], []),
    'basis_change.py': ('basis_change', ['before', 'after'], []),
    'verified_pair.py': ('verified_pair', ['baseline_ok', 'hybrid_ok', 'equivalent'], []),
    'direction.py': ('direction', ['cached_delta', 'uncached_delta', 'output_delta', 'verified'], []),
    'usage_report.py': ('usage_report', ['b_input', 'b_cached', 'b_output', 'h_input', 'h_cached', 'h_output',
                                        'baseline_ok', 'hybrid_ok', 'equivalent'], [])
}
DEPENDENCIES = {'usage_report.py': {'uncached', 'raw_total', 'basis_change', 'verified_pair', 'direction'}}
INDEPENDENT = '''import random
import unittest
from usage_report import usage_report

class Independent(unittest.TestCase):
    def test_randomized(self):
        rng = random.Random(8183)
        for i in range(300):
            b, h = rng.randrange(10**20), rng.randrange(10**20)
            c, d = rng.randrange(b+1), rng.randrange(h+1)
            x, y = rng.randrange(10000), rng.randrange(10000)
            flags = (i % 3 != 0, i % 5 != 0, i % 7 != 0)
            pairs = [(c,d),(b-c,h-d),(x,y)]
            plus = any(a > z for a,z in pairs)
            minus = any(a < z for a,z in pairs)
            verified = all(flags)
            trend = 'mixed' if plus and minus else 'lower' if plus else 'higher' if minus else 'equal'
            percent = lambda a,z: (10000*(a-z)) // a if a else None
            expected = dict(baseline_total=b+x, hybrid_total=h+y, baseline_uncached=b-c, hybrid_uncached=h-d,
                raw_savings_bp=percent(b+x,h+y), cached_savings_bp=percent(c,d), uncached_savings_bp=percent(b-c,h-d),
                output_savings_bp=percent(x,y), verified=verified, direction=trend if verified else 'unverified')
            with self.subTest(i=i):
                self.assertEqual(usage_report(b,c,x,h,d,y,*flags), expected)
'''


def make_reviewer(trusted, records):
    """Independent restricted fixture review, never a human-approval substitute for arbitrary projects."""
    def reviewer(prepared):
        start = time.monotonic()
        path = Path(prepared['directory'])
        ok = False
        try:
            p = json.loads((path/'review.json').read_text(encoding='utf-8'))['plan']
            if review.fingerprint(p) != prepared['review_sha256']:
                raise ValueError('Review fingerprint mismatch')
            review.check_integrity(path,p)
            for label in ('baseline','candidate'):
                if set(p[label]) != set(SIGNATURES) | set(trusted):
                    raise ValueError('Unexpected snapshot files')
                if any(review.read(path/label,n) != raw for n,raw in trusted.items()):
                    raise ValueError('Test bytes changed')
                for n in SIGNATURES:
                    safe_source(n, review.read(path/label,n), signatures=SIGNATURES, dependencies=DEPENDENCIES)
            ok = True
        except (ValueError,OSError,SyntaxError,KeyError,TypeError) as exc:
            print('Fixture review rejected:', type(exc).__name__, str(exc), flush=True)
        records.append({'accepted':ok, 'seconds':round(time.monotonic()-start,4)})
        return prepared['review_sha256'] if ok else None
    return reviewer


def sample_arguments(path, equivalent):
    # Only explicitly selected small benchmark JSON, not model output or a command.
    with Path(path).open('rb') as handle:
        raw = handle.read(512001)
    # Full paired reports can exceed this cap; refuse rather than silently truncate.
    if len(raw) > 512000:
        raise ValueError('Sample too large')
    reports = json.loads(raw)['reports']
    b, h = reports['baseline'], reports['dag']
    args = []
    for r in (b,h):
        u = r['cloud_usage']
        values = [u[k] for k in ('input_tokens','cached_input_tokens','output_tokens')]
        if any(type(v) is not int or v < 0 for v in values) or values[1] > values[0]:
            raise ValueError('Invalid usage counts')
        args.extend(values)
    args.extend([r.get('accepted') is True and r.get('validation') == 'pass' for r in (b,h)])
    args.append(equivalent)
    return args


def independent_verify(candidate, run, trusted, records, minimum):
    original = run/'external-original'
    original.mkdir()
    for n in SIGNATURES:
        (original/n).write_bytes(review.read(FIXTURE,n))
    tests = {**trusted, 'test_independent.py':INDEPENDENT.encode()}
    for n,raw in tests.items():
        (original/n).write_bytes(raw)
    changes = []
    for n in SIGNATURES:
        raw = review.read(candidate,n)
        if not DEPENDENCIES.get(n,set()) <= safe_source(n,raw,signatures=SIGNATURES,dependencies=DEPENDENCIES):
            raise ValueError('Required helper not called')
        changes.append({'path':n,'base_sha256':review.digest(review.read(original,n)),
                        'candidate':raw.decode('utf-8'),'candidate_sha256':review.digest(raw)})
    p = run/'external-review'
    manifest = {'sources':list(SIGNATURES),'tests':list(tests),'support':[],
                'changes':changes,'min_tests':minimum+1}
    prepared = review.prepare(original,manifest,p,max_changes=16)
    approval = make_reviewer(tests,records)(prepared)
    if not approval:
        raise ValueError('External review rejected')
    result = review.verify(p,approval)
    return result, p/'candidate'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run', action='store_true', help='Authorize this fixed, restricted local-only pilot')
    p.add_argument('--approve', help='Explicitly reviewed dry-run plan SHA-256')
    p.add_argument('--sample', type=Path, help='Optional actual scale benchmark summary JSON')
    p.add_argument('--equivalent-tests', action='store_true', help='Caller has independently reviewed test equivalence')
    a = p.parse_args()
    request = json.loads((FIXTURE/'request.json').read_text(encoding='utf-8-sig'))
    plan = project_pilot.assess(FIXTURE,request)
    if not a.run:
        print(json.dumps(plan,indent=2)); return 0
    if a.approve != plan['plan_sha256']:
        p.error('Review the dry-run plan first and provide its exact hash')
    sample = sample_arguments(a.sample,a.equivalent_tests) if a.sample else None
    trusted = {n:review.read(FIXTURE,n) for n in plan['template']['manifest']['tests']}
    server.BASE = os.getenv('LOCALCREW_BASE_URL','http://127.0.0.1:8484/v1').rstrip('/')
    server.MODEL = os.getenv('LOCALCREW_MODEL','qwen4-35b-a3b')
    server.REASONING_EFFORT = os.getenv('LOCALCREW_REASONING_EFFORT','none')
    if not any(row.get('id') == server.MODEL for row in server.api('/models').get('data',[])):
        p.error('Local model unavailable, no cloud fallback')
    directory = ROOT/'.localcrew'/'report_pilots'/uuid.uuid4().hex[:12]
    directory.mkdir(parents=True)
    print('Results:',directory,flush=True)
    records = []
    start = time.monotonic()
    run = project_pilot.run(FIXTURE,request,directory/'execution',a.approve,reviewer=make_reviewer(trusted,records))
    report = {'pilot':run,'validation':'not_run','cloud_calls':0,'review':records}
    if run['status'] == 'verified_project_candidate':
        try:
            result, candidate = independent_verify(Path(run['execution']['candidate']),directory,trusted,records,
                                                   plan['template']['manifest']['final_min_tests'])
            report['external_verification'] = result
            report['validation'] = 'pass' if result['status']=='verified_candidate' else 'fail'
            report['randomized_cases'] = 300
            if report['validation']=='pass' and sample is not None:
                # Execute only the exact already-reviewed final snapshot, with known scalar data.
                check = json.loads((candidate.parent/'review.json').read_text(encoding='utf-8'))['plan']
                review.check_integrity(candidate.parent, check)
                code = 'import sys,json;sys.path.insert(0,".");from usage_report import usage_report;print(json.dumps(usage_report(*json.load(sys.stdin))))'
                proc = subprocess.run([sys.executable,'-I','-B','-c',code],cwd=candidate,input=json.dumps(sample),
                                      text=True,capture_output=True,timeout=10,check=True)
                review.check_integrity(candidate.parent, check)
                report['actual_sample'] = json.loads(proc.stdout)
        except (ValueError,OSError,KeyError,TypeError,SyntaxError,subprocess.SubprocessError) as exc:
            report.update(validation='fail',external_error=type(exc).__name__)
    report['elapsed_seconds'] = round(time.monotonic()-start,2)
    (directory/'summary.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2),flush=True)
    return 0 if report['validation']=='pass' else 1


if __name__ == '__main__':
    raise SystemExit(main())
