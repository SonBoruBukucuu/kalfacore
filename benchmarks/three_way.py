"""Three-arm local delegation benchmark. --run spends up to three cloud turns.

Cloud planner produces only a dependency plan; local DAG execution follows after
the cloud turn. Known synthetic fixture, same external behavioral suite for all.
No arbitrary test execution: narrow fixture grammar + trusted test hashes.
This is NOT a general-purpose code sandbox.
"""
import argparse
import ast
import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import project_dag
import project_review as review
from benchmarks import dag_demo, run_pair

FILES = dag_demo.FILES
SOURCES = dag_demo.MANIFEST['sources']
TESTS = dag_demo.MANIFEST['tests']
MODES = ('baseline', 'mcp', 'dag')
TEST_COUNTS = {'tax.py': 5, 'shipping.py': 5, 'invoice.py': 6}
COMMON = """Implement the three-module Python invoice project in this directory.
tax(amount, rate): exact nonnegative int amount and exact int 0..100 rate (reject bool and int subclasses with ValueError); return amount*rate//100.
shipping(amount, express=False): exact nonnegative int amount and exact bool express, otherwise ValueError. 500 cents for amount < 5000, otherwise 0; add 900 for express.
invoice(amount, rate, express=False): preserve signature and imports, call both tax(amount, rate) and shipping(amount, express), return exactly amount, tax, shipping, total keys. Shipping uses pre-tax amount; total is their sum. Integer arithmetic only, even for huge numbers.
Keep only existing function declarations/imports; no new imports, attributes, loops, dynamic code or I/O. Use simple Python arithmetic, comparisons and conditionals. Existing tests must remain unchanged. Do not execute candidate code, run tests, install packages, inspect other workspaces, or use the internet. An external trusted fixture validator will run all tests. Report brief completion."""
PLAN_RULES = """Produce only plan.json with top-level keys sources, tests, support, tasks, final_min_tests, max_repairs.
sources must be exactly tax.py, shipping.py, invoice.py; tests exactly test_tax.py, test_shipping.py, test_invoice.py; support []; final_min_tests 16; max_repairs 1.
Use two or three tasks with disjoint edit ownership covering all three sources. Each task has exactly id, depends_on (list of IDs), edits (list of source paths), reads (explicit read-only dependency paths), tests (matching test files for owned sources), min_tests (sum of 5 for tax, 5 shipping, 6 invoice), task (complete local instructions <= 1600 chars).
Invoice ownership must depend on all external owners of the tax/shipping functions AND include their source paths in reads. Tax and shipping can be done independently. Do not change code or tests, do not call any model/tool to generate code. Write plan.json; the local orchestrator will run after this cloud turn. Do not claim the implementation is complete."""
HIDDEN = '''import random
import unittest
from tax import tax
from shipping import shipping
from invoice import invoice
class IndependentCases(unittest.TestCase):
    def test_randomized_integrated(self):
        rng = random.Random(73821)
        for i in range(250):
            a = rng.choice([0, 4999, 5000, 5001, 10**32+3, rng.randrange(12000)])
            r = rng.randrange(101)
            e = bool(rng.randrange(2))
            t = a*r//100
            s = (500 if a<5000 else 0)+(900 if e else 0)
            with self.subTest(i=i):
                self.assertEqual(tax(a,r),t)
                self.assertEqual(shipping(a,e),s)
                result=invoice(a,r,e)
                self.assertEqual(result,{"amount":a,"tax":t,"shipping":s,"total":a+t+s})
                self.assertTrue(all(type(v) is int for v in result.values()))
'''
ALLOWED = set('Module FunctionDef arguments arg Return If Raise Assign AnnAssign AugAssign Expr Constant Name Load Store Dict List Tuple BinOp Add Sub Mult FloorDiv Mod Compare Lt LtE Gt GtE Eq NotEq Is IsNot In NotIn BoolOp And Or UnaryOp Not USub UAdd Call keyword IfExp ImportFrom alias Pass'.split())
SIGNATURES = {'tax.py': ('tax', ['amount','rate'], []), 'shipping.py': ('shipping',['amount','express'],[False]),
              'invoice.py': ('invoice',['amount','rate','express'],[False])}


def safe_source(name, raw, *, signatures=None, dependencies=None):
    """Narrow syntax gate for this exact pure-integer fixture; not a security sandbox."""
    if len(raw) > 6000:
        raise ValueError('Fixture source exceeds limit')
    tree = ast.parse(raw.decode('utf-8-sig'))
    nodes = list(ast.walk(tree))
    if len(nodes) > 400 or any(type(n).__name__ not in ALLOWED for n in nodes):
        raise ValueError('Unsupported fixture syntax')
    signatures = SIGNATURES if signatures is None else signatures
    dependencies = {'invoice.py': {'tax', 'shipping'}} if dependencies is None else dependencies
    func_name, args, defaults = signatures[name]
    functions = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
    imports = [n for n in tree.body if isinstance(n, ast.ImportFrom)]
    if len(functions) != 1 or functions[0].name != func_name:
        raise ValueError('Unexpected function')
    fn = functions[0]
    if (fn.decorator_list or fn.args.posonlyargs or fn.args.kwonlyargs or fn.args.vararg or fn.args.kwarg
            or [a.arg for a in fn.args.args] != args or len(fn.args.defaults) != len(defaults)
            or any(not isinstance(n, ast.Constant) or type(n.value) is not type(v) or n.value != v
                   for n,v in zip(fn.args.defaults,defaults))):
        raise ValueError('Unexpected signature')
    expected = {(helper, helper) for helper in dependencies.get(name, set())}
    actual = [(n.module,a.name) for n in imports for a in n.names]
    if set(actual) != expected or len(actual) != len(expected) or any(n.level or any(a.asname for a in n.names) for n in imports):
        raise ValueError('Unexpected import')
    if any(not (n in functions or n in imports or isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)
                and isinstance(n.value.value,str)) for n in tree.body):
        raise ValueError('Unexpected top-level code')
    calls = {'type','isinstance','ValueError','TypeError','int','bool','min','max','abs'}
    calls |= set(dependencies.get(name, set()))
    for n in nodes:
        if isinstance(n, ast.FunctionDef) and n is not fn or isinstance(n, ast.ImportFrom) and n not in imports:
            raise ValueError('Nested code forbidden')
        if isinstance(n, ast.Name) and n.id.startswith('_') or isinstance(n, ast.arg) and n.arg.startswith('_'):
            raise ValueError('Private names forbidden')
        if isinstance(n, ast.Call) and (not isinstance(n.func,ast.Name) or n.func.id not in calls):
            raise ValueError('Unexpected call')
    if dependencies.get(name):
        called = {n.func.id for n in nodes if isinstance(n,ast.Call) and isinstance(n.func,ast.Name)}
        # Baseline stub permitted by the reviewer; final candidate separately checked for helper use.
        return called
    return set()


def fixture_reviewer(prepared):
    """Explicitly authorized only by this synthetic benchmark; verifies trusted bytes."""
    directory = Path(prepared['directory'])
    plan = json.loads((directory/'review.json').read_text(encoding='utf-8'))['plan']
    if review.fingerprint(plan) != prepared['review_sha256']:
        return None
    trusted = {n:v.encode('utf-8') for n,v in FILES.items() if n in TESTS}
    if 'test_independent.py' in plan['candidate']:
        trusted['test_independent.py'] = HIDDEN.encode()
    try:
        review.check_integrity(directory, plan)
        for label in ('baseline','candidate'):
            if set(plan[label]) != set(SOURCES)|set(trusted):
                return None
            for n,v in trusted.items():
                if review.read(directory/label,n) != v:
                    return None
            for n in SOURCES:
                safe_source(n,review.read(directory/label,n))
    except (ValueError,OSError,SyntaxError):
        return None
    return prepared['review_sha256']


def prepare(work, hidden=False):
    work.mkdir(parents=True, exist_ok=False)
    for n,v in FILES.items():
        (work/n).write_bytes(v.encode())
    if hidden:
        (work/'test_independent.py').write_bytes(HIDDEN.encode())


def valid_plan(work, plan):
    order,_ = project_dag.validate(work,plan)
    if (set(plan['sources'])!=set(SOURCES) or set(plan['tests'])!=set(TESTS) or plan['support']
            or plan['final_min_tests']!=16 or plan['max_repairs']!=1 or not 2<=len(order)<=3):
        raise ValueError('Plan does not meet benchmark contract')
    owners={n:t['id'] for t in order for n in t['edits']}
    if set(owners)!=set(SOURCES):
        raise ValueError('Task plan must cover every source')
    for t in order:
        if set(t['tests'])!={'test_'+n for n in t['edits']} or t['min_tests']!=sum(TEST_COUNTS[n] for n in t['edits']):
            raise ValueError('Wrong task test coverage')
        if 'invoice.py' in t['edits']:
            external={n for n in ('tax.py','shipping.py') if n not in t['edits']}
            if not external<=set(t['reads']) or not {owners[n] for n in external}<=set(t['depends_on']):
                raise ValueError('Missing explicit invoice dependencies')
    return plan


def evaluate(candidate, directory):
    """Every arm uses identical visible tests and independent seeded 250-case oracle."""
    original=directory/'original'
    prepare(original, hidden=True)
    try:
        if any(review.read(candidate,n)!=FILES[n].encode() for n in TESTS):
            return {'validation':'fail','reason':'Visible tests changed'}
        changes=[]
        for n in SOURCES:
            raw=review.read(candidate,n)
            calls=safe_source(n,raw)
            if n=='invoice.py' and not {'tax','shipping'}<=calls:
                return {'validation':'fail','reason':'Invoice does not call both helpers'}
            changes.append({'path':n,'base_sha256':review.digest(FILES[n].encode()),'candidate':raw.decode('utf-8'),
                            'candidate_sha256':review.digest(raw)})
        manifest={'sources':SOURCES,'tests':TESTS+['test_independent.py'],'support':[],'changes':changes,'min_tests':17}
        path=directory/'review'
        proposal=review.prepare(original,manifest,path)
        approval=fixture_reviewer(proposal)
        if not approval:
            return {'validation':'fail','reason':'Fixture code or test review rejected'}
        result=review.verify(path,approval)
        return {'validation':'pass' if result['status']=='verified_candidate' else 'fail',
                'test_methods':result.get('candidate',{}).get('tests'), 'randomized_cases':250,
                'verification':result}
    except (ValueError,OSError,SyntaxError,KeyError,TypeError) as exc:
        return {'validation':'fail','reason':type(exc).__name__}


def metric_jobs(path):
    if not path.exists():
        return []
    return [e for e in run_pair.read_events(path) if e.get('type')=='job']


def counts(reports):
    if set(reports)!=set(MODES) or any(r.get('accepted') is not True for r in reports.values()):
        return None
    results={}
    for mode,r in reports.items():
        u=r.get('cloud_usage') or {}
        a,b,c=(u.get(k) for k in ('input_tokens','cached_input_tokens','output_tokens'))
        if not all(type(x) is int and x>=0 for x in (a,b,c)) or b>a:
            return None
        results[mode]={'total_tokens':a+c,'cached_input':b,'uncached_input':a-b,'output':c}
    return {'counts':results,'note':'Raw counts, not allowance or cost; cache conditions differ. One synthetic workload, not general savings.'}


def cloud_case(codex, root, mode, model, effort):
    work=root/mode
    prepare(work)
    prompt=COMMON
    if mode=='baseline':
        prompt+='\nUse only ordinary tools and the primary model. Complete the code yourself.'
    elif mode=='mcp':
        prompt+='\nUse at least one and at most three registered LocalCrew MCP generation calls (delegate or propose_package/propose_edit). Review and integrate yourself. No other model, no staging/report tools or alternate local client. If a call or permission is denied, stop; do not retry or bypass.'
    else:
        prompt+='\n'+PLAN_RULES
    args=[codex,'exec','--json','--ephemeral','--no-subagents','--skip-git-repo-check','--sandbox','workspace-write','--cd',str(work),'--color','never',
          '-c','mcp_servers.localcrew.enabled='+('true' if mode=='mcp' else 'false')]
    if mode=='mcp':
        for k,v in {'LOCALCREW_ROOT':str(work),'LOCALCREW_ISOLATED_METRICS':'1',
                    'LOCALCREW_BASE_URL':os.getenv('LOCALCREW_BASE_URL','http://127.0.0.1:8484/v1'),
                    'LOCALCREW_MODEL':os.getenv('LOCALCREW_MODEL','qwen4-35b-a3b'),
                    'LOCALCREW_REASONING_EFFORT':os.getenv('LOCALCREW_REASONING_EFFORT','none')}.items():
            args+=['-c','mcp_servers.localcrew.env.'+k+'='+json.dumps(v)]
    if model:
        args+=['--model',model]
    if effort:
        args+=['-c','model_reasoning_effort='+json.dumps(effort)]
    args.append(prompt)
    start=time.monotonic()
    path=root/(mode+'.jsonl')
    with path.open('wb') as out,(root/(mode+'.stderr.txt')).open('wb') as err:
        try:
            code=subprocess.run(args,stdout=out,stderr=err,cwd=work,timeout=300).returncode
        except subprocess.TimeoutExpired:
            code='timeout'
    events=run_pair.read_events(path)
    calls=[e['item'] for e in events if e.get('type')=='item.completed' and e.get('item',{}).get('type')=='mcp_tool_call']
    jobs=metric_jobs(work/'.localcrew'/'metrics.jsonl')
    usage=run_pair.summarize_usage(events)
    report={'mode':mode,'exit_code':code,'cloud_usage':usage,'cloud_elapsed_seconds':round(time.monotonic()-start,2),
            'mcp_tools':[{'server':i.get('server'),'tool':i.get('tool'),'status':i.get('status')} for i in calls],
            'local_jobs':jobs,'accepted':False,'validation':'not_run'}
    def done(reason=None):
        report['elapsed_seconds']=round(time.monotonic()-start,2)
        if reason:
            report['reason']=reason
        return report
    if (code!=0 or not usage or not all(type(usage.get(k)) is int and usage[k]>=0
            for k in ('input_tokens','cached_input_tokens','output_tokens'))
            or usage['cached_input_tokens']>usage['input_tokens']
            or any(e.get('type') in ('error','turn.failed') for e in events)):
        return done('Cloud execution/usage incomplete')
    if mode=='mcp':
        if not 1<=len(jobs)<=3 or len(calls)!=len(jobs) or any(j.get('status')!='completed' for j in jobs) or any(
            c.get('server')!='localcrew' or c.get('status')!='completed' or c.get('tool') not in ('delegate','propose_package','propose_edit') for c in calls):
            return done('MCP treatment missing, denied or not isolated')
    elif calls or jobs:
        return done('Unexpected model tools in baseline/planner')
    candidate=work
    if mode=='dag':
        try:
            if any(review.read(work,n)!=v.encode() for n,v in FILES.items()):
                return done('Planner changed input files')
            plan_path=work/'plan.json'
            review.regular(plan_path)
            if plan_path.stat().st_size>24000:
                return done('Plan exceeds size limit')
            plan=json.loads(plan_path.read_text(encoding='utf-8-sig'),object_pairs_hook=__import__('server').unique_json_object)
            valid_plan(work,plan)
            local=project_dag.run(work,plan,root/'dag-execution',reviewer=fixture_reviewer)
            report['dag']=local
            report['local_jobs']=metric_jobs(root/'dag-execution'/'local-metrics.jsonl')
            if local['status']!='verified_project_candidate':
                return done('DAG stopped; no fallback')
            candidate=Path(local['candidate'])
        except (OSError,ValueError,TypeError,KeyError,SyntaxError) as exc:
            return done('Plan rejected: '+type(exc).__name__)
    result=evaluate(candidate,root/(mode+'-evaluation'))
    report.update(result)
    report['accepted']=result['validation']=='pass'
    return done()


def local_check(root):
    work=root/'local'
    prepare(work)
    # Fixed reviewed plan for plumbing check ONLY; cloud arm must create its own plan.
    plan=json.loads(json.dumps(dag_demo.MANIFEST))
    plan['max_repairs']=1
    valid_plan(work,plan)
    local=project_dag.run(work,plan,root/'local-execution',reviewer=fixture_reviewer)
    result={'dag':local,'cloud_calls':0}
    if local['status']=='verified_project_candidate':
        result.update(evaluate(Path(local['candidate']),root/'local-evaluation'))
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    m=p.add_mutually_exclusive_group(required=True)
    m.add_argument('--local-check',action='store_true')
    m.add_argument('--run',action='store_true',help='Explicitly authorize up to THREE cloud Codex turns')
    p.add_argument('--order',default='dag,mcp,baseline')
    p.add_argument('--model')
    p.add_argument('--effort')
    a=p.parse_args()
    order=a.order.split(',')
    if len(order)!=3 or set(order)!=set(MODES):
        p.error('--order must contain baseline,mcp,dag exactly once')
    os.environ.setdefault('LOCALCREW_BASE_URL','http://127.0.0.1:8484/v1')
    os.environ.setdefault('LOCALCREW_MODEL','qwen4-35b-a3b')
    os.environ.setdefault('LOCALCREW_REASONING_EFFORT','none')
    # server is imported before main, so explicitly synchronize worker configuration.
    import server
    server.BASE=os.environ['LOCALCREW_BASE_URL'].rstrip('/')
    server.MODEL=os.environ['LOCALCREW_MODEL']
    server.REASONING_EFFORT=os.environ['LOCALCREW_REASONING_EFFORT']
    root=ROOT/'.localcrew'/'three_way_benchmarks'/uuid.uuid4().hex[:12]
    root.mkdir(parents=True)
    print('Results:',root,flush=True)
    if a.local_check:
        result=local_check(root)
        (root/'summary.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
        print(json.dumps(result,indent=2))
        return 0 if result.get('validation')=='pass' else 1
    codex=shutil.which('codex')
    if not codex:
        p.error('codex not available')
    reports={}
    for mode in order:
        print('Running',mode,'(cloud allowance is used)...',flush=True)
        reports[mode]=cloud_case(codex,root,mode,a.model,a.effort)
        print(json.dumps(reports[mode],indent=2),flush=True)
        if not reports[mode]['accepted']:
            print('Stopped before further cloud turns; no savings claim.',flush=True)
            break
    comparison=counts(reports)
    (root/'summary.json').write_text(json.dumps({'reports':reports,'comparison':comparison,'order':order},indent=2),encoding='utf-8')
    print(json.dumps(comparison,indent=2),flush=True)
    print('Summary:',root/'summary.json',flush=True)
    return 0 if comparison else 1


if __name__=='__main__':
    raise SystemExit(main())
