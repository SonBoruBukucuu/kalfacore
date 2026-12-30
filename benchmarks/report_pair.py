"""Paired cloud vs compact-DAG benchmark on the new usage-report utility.

Two isolated fresh workspaces; equal reviewed requirements/tests and independent
evaluation, no MCP transport, no automatic fallback. --run consumes at most two
cloud Codex turns. --local-check consumes local inference only.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import project_pilot
import project_review as review
import server
from benchmarks import report_pilot as fixture, run_pair, scale_pair, three_way

MODES=('baseline','dag')
# Historical, sanitized observation from the compact checkout benchmark.
SAMPLE=[75049,69795,648,59939,55145,233,True,True,True]
COMMON=('Develop the six-module Python raw cloud-usage report library in this disposable directory. '
        'Read catalog.json for reviewed requirements and test coverage; the .py files are incomplete stubs and trusted tests. '
        'Only inspect files in this directory; do not access other runs, external services, or other models. '
        'All six source files must retain the specified signatures and imports, use simple pure Python, '
        'no attributes, loops, generators, comprehensions, all(), any(), annotations, subscript, new imports or effects. '
        'Do NOT execute candidate code or tests: an independent verifier runs them later. '
        'Do not modify any existing file. Produce only the requested new JSON artifact. Do not include unrelated files.')
BASELINE='Write solution.json, a JSON object with exactly one key files, mapping each of the six source filenames to its full corrected Python code. Implement the solution yourself.'
DAG='Write plan.json, a JSON object with exactly one key groups, a list of 3 to 6 lists of existing source filenames, covering every source exactly once, at most four files in a group. Keep direction.py and usage_report.py together in a group of exactly two files: their dependency context otherwise risks exceeding the approved local prompt budget. Do not generate any code; a separate local runner executes this plan.'


def prepare(work):
    """Copy only known fixture input bytes, deliberately omit the fixed grouping."""
    work.mkdir(parents=True,exist_ok=False)
    request=json.loads((fixture.FIXTURE/'request.json').read_text(encoding='utf-8-sig'))
    tests=[r['path'] for r in request['catalog']['tests'].values()]
    protected={n:review.read(fixture.FIXTURE,n) for n in list(fixture.SIGNATURES)+tests}
    protected['catalog.json']=json.dumps(request['catalog'],indent=2).encode()
    for n,raw in protected.items():
        (work/n).write_bytes(raw)
    return request,protected


def check_inputs(work,protected,artifact):
    review.regular(work)
    if {p.name for p in work.iterdir()} != set(protected)|({artifact} if artifact else set()):
        raise ValueError('Unexpected workspace contents')
    for n,raw in protected.items():
        path=work/n
        review.regular(path)
        if path.stat().st_size!=len(raw) or path.read_bytes()!=raw:
            raise ValueError('Protected inputs changed')


def check_fixture(request,protected):
    if json.loads((fixture.FIXTURE/'request.json').read_text(encoding='utf-8-sig'))!=request:
        raise ValueError('Fixture request changed')
    if any(review.read(fixture.FIXTURE,n)!=raw for n,raw in protected.items() if n!='catalog.json'):
        raise ValueError('Fixture input changed')


def input_fingerprints(request,protected,sample):
    return {'fixture_sha256':review.fingerprint({'request':request,'files':{n:review.digest(raw) for n,raw in protected.items()}}),
            'sample_sha256':review.fingerprint(sample)}


def compare(reports):
    if set(reports)!=set(MODES):
        return None
    for field in ('fixture_sha256','sample_sha256'):
        left,right=(reports[m].get(field) for m in MODES)
        if not left or left!=right:
            return None
    return scale_pair.compare(reports)


def artifact_json(work,name,limit):
    p=work/name
    review.regular(p)
    if not p.is_file() or p.stat().st_size>limit:
        raise ValueError('Artifact missing or oversized')
    return json.loads(p.read_text(encoding='utf-8-sig'),object_pairs_hook=server.unique_json_object)


def baseline_candidate(work,directory,solution,protected,request):
    if not isinstance(solution,dict) or set(solution)!={'files'} or not isinstance(solution['files'],dict) or set(solution['files'])!=set(fixture.SIGNATURES):
        raise ValueError('Missing or extra candidate files')
    checked={}
    for n,code in solution['files'].items():
        if not isinstance(code,str) or not code.strip() or '\0' in code:
            raise ValueError('Invalid source text')
        raw=code.encode('utf-8')
        if not fixture.DEPENDENCIES.get(n,set()) <= fixture.safe_source(n,raw,signatures=fixture.SIGNATURES,dependencies=fixture.DEPENDENCIES):
            raise ValueError('Required helper not called')
        checked[n]=raw
    if sum(map(len,checked.values()))>24000:
        raise ValueError('Candidate exceeds total byte budget')
    directory.mkdir(exist_ok=False)
    for n,raw in checked.items():
        (directory/n).write_bytes(raw)
    for t in request['catalog']['tests'].values():
        n=t['path']; (directory/n).write_bytes(protected[n])
    return directory


def expected_sample(args):
    b,c,x,h,d,y,bo,ho,eq=args
    pairs=[(c,d),(b-c,h-d),(x,y)]
    plus=any(a>z for a,z in pairs); minus=any(a<z for a,z in pairs)
    trend='mixed' if plus and minus else 'lower' if plus else 'higher' if minus else 'equal'
    pct=lambda a,z: ((a-z)*10000)//a if a else None
    qualified=bo and ho and eq
    return {'baseline_total':b+x,'hybrid_total':h+y,'baseline_uncached':b-c,'hybrid_uncached':h-d,
            'raw_savings_bp':pct(b+x,h+y),'cached_savings_bp':pct(c,d),'uncached_savings_bp':pct(b-c,h-d),
            'output_savings_bp':pct(x,y),'verified':qualified,'direction':trend if qualified else 'unverified'}


def evaluate(candidate,directory,request,protected,sample):
    records=[]
    trusted={v['path']:protected[v['path']] for v in request['catalog']['tests'].values()}
    try:
        if any(review.read(candidate,n)!=raw for n,raw in trusted.items()):
            raise ValueError('Visible tests changed')
        directory.mkdir(exist_ok=False)
        start=time.monotonic()
        result,checked=fixture.independent_verify(candidate,directory,trusted,records,
                          sum(v['min_tests'] for v in request['catalog']['tests'].values()))
        report={'validation':'fail','verification':result,'test_methods':result.get('candidate',{}).get('tests'),
                'randomized_cases':300,'review':records}
        if result['status']=='verified_candidate':
            # Both arms execute the same reviewed actual summary with scalar arguments only.
            plan=json.loads((checked.parent/'review.json').read_text(encoding='utf-8'))['plan']
            review.check_integrity(checked.parent,plan)
            code='import sys,json;sys.path.insert(0,".");from usage_report import usage_report;print(json.dumps(usage_report(*json.load(sys.stdin))))'
            proc=subprocess.run([sys.executable,'-I','-B','-c',code],cwd=checked,input=json.dumps(sample),
                                text=True,capture_output=True,timeout=10,check=True)
            review.check_integrity(checked.parent,plan)
            output=json.loads(proc.stdout)
            if json.dumps(output,sort_keys=True)==json.dumps(expected_sample(sample),sort_keys=True):
                report.update(validation='pass',actual_sample=output)
        report['evaluation_seconds']=round(time.monotonic()-start,3)
        return report
    except (ValueError,OSError,TypeError,KeyError,SyntaxError,subprocess.SubprocessError) as exc:
        return {'validation':'fail','reason':type(exc).__name__,'review':records}


def local_run(work,request,brief,protected,directory):
    if not isinstance(brief,dict) or set(brief)!={'groups'} or not isinstance(brief['groups'],list):
        raise ValueError('Invalid grouping')
    if not any(isinstance(g,list) and len(g)==2 and 'direction.py' in g and 'usage_report.py' in g for g in brief['groups']):
        raise ValueError('Report and direction must be grouped within the context budget policy')
    request={**request,'brief':brief}
    plan=project_pilot.assess(work,request)
    if plan['status']!='review_required':
        raise ValueError('Local route not eligible')
    trusted={v['path']:protected[v['path']] for v in request['catalog']['tests'].values()}
    records=[]
    outcome=project_pilot.run(work,request,directory,plan['plan_sha256'],reviewer=fixture.make_reviewer(trusted,records))
    return outcome,records


def case(codex,root,mode,sample,model=None,effort=None):
    work=root/mode
    request,protected=prepare(work)
    start=time.monotonic()
    args=[codex,'exec','--json','--ephemeral','--no-subagents','--skip-git-repo-check','--sandbox','workspace-write',
          '--cd',str(work),'--color','never','-c','mcp_servers.localcrew.enabled=false']
    if model:
        args+=['--model',model]
    if effort:
        args+=['-c','model_reasoning_effort='+json.dumps(effort)]
    args.append(COMMON+'\n'+(BASELINE if mode=='baseline' else DAG))
    events_path=root/(mode+'.jsonl')
    with events_path.open('wb') as out,(root/(mode+'.stderr.txt')).open('wb') as err:
        try:
            code=subprocess.run(args,stdout=out,stderr=err,cwd=work,timeout=300).returncode
        except subprocess.TimeoutExpired:
            code='timeout'
    events=run_pair.read_events(events_path)
    calls=[e for e in events if e.get('type','').startswith('item.') and e.get('item',{}).get('type')=='mcp_tool_call']
    usage=run_pair.summarize_usage(events)
    report={'mode':mode,'exit_code':code,'cloud_usage':usage,'cloud_elapsed_seconds':round(time.monotonic()-start,2),
            'accepted':False,'validation':'not_run','local_jobs':[],**input_fingerprints(request,protected,sample)}
    def finish(reason=None):
        if reason: report['reason']=reason
        report['elapsed_seconds']=round(time.monotonic()-start,2)
        return report
    if code!=0 or not scale_pair.valid_usage(usage) or calls or any(e.get('type') in ('error','turn.failed') for e in events):
        return finish('Cloud execution, usage or treatment isolation incomplete')
    try:
        artifact='solution.json' if mode=='baseline' else 'plan.json'
        check_inputs(work,protected,artifact)
        check_fixture(request,protected)
        data=artifact_json(work,artifact,96000 if mode=='baseline' else 24000)
        if mode=='baseline':
            candidate=baseline_candidate(work,root/'baseline-candidate',data,protected,request)
        else:
            report['compact_brief_bytes']=len(json.dumps(data,separators=(',',':')).encode())
            outcome,records=local_run(work,request,data,protected,root/'dag-execution')
            report['dag']=outcome
            report['local_review']=records
            report['local_jobs']=three_way.metric_jobs(root/'dag-execution'/'local-metrics.jsonl')
            if outcome['status']!='verified_project_candidate':
                return finish('Local DAG did not verify; no fallback')
            candidate=Path(outcome['execution']['candidate'])
        check_inputs(work,protected,artifact)
        check_fixture(request,protected)
        report.update(evaluate(candidate,root/(mode+'-evaluation'),request,protected,sample))
        check_inputs(work,protected,artifact)
        check_fixture(request,protected)
        report['accepted']=report['validation']=='pass'
        return finish()
    except (ValueError,OSError,TypeError,KeyError,SyntaxError) as exc:
        return finish('Artifact or plan rejected: '+type(exc).__name__)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    group=p.add_mutually_exclusive_group(required=True)
    group.add_argument('--local-check',action='store_true')
    group.add_argument('--run',action='store_true',help='Explicitly authorize up to TWO cloud Codex turns')
    p.add_argument('--order',choices=('dag,baseline','baseline,dag'),default='dag,baseline')
    p.add_argument('--model'); p.add_argument('--effort')
    p.add_argument('--sample',type=Path,help='Optional actual scale-pair summary, explicitly reviewed as equivalent')
    p.add_argument('--equivalent-tests',action='store_true',help='Caller has independently reviewed sample test equivalence')
    a=p.parse_args()
    sample=fixture.sample_arguments(a.sample,a.equivalent_tests) if a.sample else SAMPLE[:]
    server.BASE=os.getenv('LOCALCREW_BASE_URL','http://127.0.0.1:8484/v1').rstrip('/')
    server.MODEL=os.getenv('LOCALCREW_MODEL','qwen4-35b-a3b')
    server.REASONING_EFFORT=os.getenv('LOCALCREW_REASONING_EFFORT','none')
    try:
        if not any(row.get('id')==server.MODEL for row in server.api('/models').get('data',[])):
            raise ValueError('Local model unavailable')
    except (ValueError,OSError,TypeError,KeyError):
        p.exit(1,'Local server/model unavailable. Start TriDrake; no cloud calls made.\n')
    root=ROOT/'.localcrew'/'report_benchmarks'/uuid.uuid4().hex[:12]
    root.mkdir(parents=True)
    print('Results:',root,flush=True)
    if a.local_check:
        work=root/'local'
        request,protected=prepare(work)
        start=time.monotonic()
        brief=request['brief']
        outcome,records=local_run(work,request,brief,protected,root/'local-execution')
        report={'dag':outcome,'local_review':records,'cloud_calls':0,'validation':'not_run','local_grouping':brief,**input_fingerprints(request,protected,sample)}
        if outcome['status']=='verified_project_candidate':
            check_inputs(work,protected,None)
            check_fixture(request,protected)
            report.update(evaluate(Path(outcome['execution']['candidate']),root/'evaluation',request,protected,sample))
            check_inputs(work,protected,None)
            check_fixture(request,protected)
        report['elapsed_seconds']=round(time.monotonic()-start,2)
        (root/'summary.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
        print(json.dumps(report,indent=2),flush=True)
        return 0 if report['validation']=='pass' else 1
    codex=shutil.which('codex')
    if not codex: p.error('codex not available')
    reports={}
    for mode in a.order.split(','):
        print('Running',mode,'(cloud allowance is used)...',flush=True)
        reports[mode]=case(codex,root,mode,sample,a.model,a.effort)
        print(json.dumps(reports[mode],indent=2),flush=True)
        if not reports[mode]['accepted']:
            print('Stopped before further cloud turns; no savings claim.',flush=True)
            break
    comparison=compare(reports)
    (root/'summary.json').write_text(json.dumps({'reports':reports,'comparison':comparison,
          'settings':{'cloud_model':a.model,'cloud_effort':a.effort,'local_model':server.MODEL,'order':a.order}},indent=2),encoding='utf-8')
    print(json.dumps(comparison,indent=2),flush=True)
    print('Summary:',root/'summary.json',flush=True)
    return 0 if comparison else 1


if __name__=='__main__':
    raise SystemExit(main())
