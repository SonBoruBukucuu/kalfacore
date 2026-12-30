"""Two-arm six-module checkout benchmark; distinct workload, MCP disabled in both.
--run explicitly spends up to two cloud turns. No fallback or approval bypass.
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
import project_dag
import compact_plan
import project_review as review
import server
from benchmarks import scale_fixture as f, three_way, run_pair

MODES=('baseline','dag')
COMMON=('Implement the six-module synthetic checkout project in this disposable directory.\n'
        +'\n'.join(f.RULES.values())+
        '\nUse pure integer arithmetic, preserve each signature and existing imports. No new functions, imports, attributes, loops, I/O or dynamic code. '
        'Do not change tests, execute candidate code, install dependencies, inspect other workspaces, or use internet/other models. '
        'The external evaluator independently checks the same trusted suite. Report briefly.')
PLAN_RULES=('Write only plan.json, do not edit any sources or tests. Do not generate code or call a secondary model. '
    'A local worker will implement the plan after this cloud turn. Schema: top-level sources, tests, support, tasks, final_min_tests, max_repairs. '
    'sources='+json.dumps(f.SOURCES)+', tests='+json.dumps(f.TESTS)+', support=[], final_min_tests='+str(f.TOTAL)+', max_repairs=1. '
    'Use 3–6 tasks with disjoint ownership of all six sources. Each task has id, depends_on (list of IDs), edits (owned file paths), reads (read-only dependency source paths), tests (matching test files for every owned source), min_tests (sum of these test counts: '+json.dumps(f.TEST_COUNTS)+'), task (complete implementation instructions <=1600 chars). '
    'For each imported helper owned by another task, require its owner as a direct dependency and include that helper file in reads. Dependencies: '+json.dumps({n:sorted(v) for n,v in f.DEPENDENCIES.items()})+'. '
    'No code in task descriptions, only requirements. Do not claim implementation complete.')


COMPACT_RULES = ('Write only plan.json with one field: groups (a list of 3 to 6 lists of existing source filenames). '
    'Each of the six source files must occur exactly once, at most four in a group. '
    'Do not repeat requirements, dependency lists, tests, code or explanations in the plan. '
    'The reviewed catalog already contains the requirements and test mappings. '
    'LocalCrew infers static import dependencies; keep dependent groups acyclic. '
    'Do not edit input files, generate code or call another model.')


def reviewed_catalog():
    return {'requirements':{n:f.RULES[n]+' Use integer arithmetic, no additional imports or effects.' for n in f.SOURCES},
            'tests':{n:{'path':'test_'+n,'min_tests':f.TEST_COUNTS[n]} for n in f.SOURCES},
            'support':[],'max_repairs':1}



def prepare(path, hidden=False):
    path.mkdir(parents=True,exist_ok=False)
    for n,v in f.FILES.items():
        (path/n).write_bytes(v.encode())
    if hidden:
        (path/'test_independent.py').write_bytes(f.HIDDEN.encode())


def safe(n, raw):
    return three_way.safe_source(n,raw,signatures=f.SIGNATURES,dependencies=f.DEPENDENCIES)


def fixture_review(prepared):
    """Explicit approval only for this known pure-arithmetic fixture, not a sandbox."""
    directory=Path(prepared['directory'])
    try:
        plan=json.loads((directory/'review.json').read_text(encoding='utf-8'))['plan']
        if review.fingerprint(plan)!=prepared['review_sha256']:
            return None
        trusted={n:f.FILES[n].encode() for n in f.TESTS}
        if 'test_independent.py' in plan['candidate']:
            trusted['test_independent.py']=f.HIDDEN.encode()
        review.check_integrity(directory,plan)
        for label in ('baseline','candidate'):
            if set(plan[label])!=set(f.SOURCES)|set(trusted):
                return None
            if any(review.read(directory/label,n)!=raw for n,raw in trusted.items()):
                return None
            for n in f.SOURCES:
                safe(n,review.read(directory/label,n))
    except (ValueError,OSError,SyntaxError,KeyError,TypeError):
        return None
    return prepared['review_sha256']


def validate_plan(work,plan):
    order,_=project_dag.validate(work,plan)
    if (set(plan['sources'])!=set(f.SOURCES) or set(plan['tests'])!=set(f.TESTS) or plan['support']
        or plan['final_min_tests']!=f.TOTAL or plan['max_repairs']!=1 or not 3<=len(order)<=6):
        raise ValueError('Invalid benchmark plan')
    owners={n:t['id'] for t in order for n in t['edits']}
    if set(owners)!=set(f.SOURCES):
        raise ValueError('Incomplete edit ownership')
    for t in order:
        if set(t['tests'])!={'test_'+n for n in t['edits']} or t['min_tests']!=sum(f.TEST_COUNTS[n] for n in t['edits']):
            raise ValueError('Missing owned tests')
        dependencies={h+'.py' for n in t['edits'] for h in f.DEPENDENCIES.get(n,set())}-set(t['edits'])
        if set(t['reads'])!=dependencies or not {owners[n] for n in dependencies}<=set(t['depends_on']):
            raise ValueError('Missing or extra read context')
    return plan


def evaluate(candidate, directory):
    original=directory/'original'
    prepare(original,hidden=True)
    try:
        if any(review.read(candidate,n)!=f.FILES[n].encode() for n in f.TESTS):
            return {'validation':'fail','reason':'Visible tests changed'}
        changes=[]
        for n in f.SOURCES:
            raw=review.read(candidate,n)
            if not f.DEPENDENCIES.get(n,set())<=safe(n,raw):
                return {'validation':'fail','reason':'Missing required helper calls'}
            changes.append({'path':n,'base_sha256':review.digest(f.FILES[n].encode()),
                            'candidate':raw.decode('utf-8'),'candidate_sha256':review.digest(raw)})
        manifest={'sources':f.SOURCES,'tests':f.TESTS+['test_independent.py'],'support':[],
                  'changes':changes,'min_tests':f.TOTAL+1}
        path=directory/'review'
        proposal=review.prepare(original,manifest,path,max_changes=16)
        approval=fixture_review(proposal)
        if not approval:
            return {'validation':'fail','reason':'Fixture review rejected'}
        result=review.verify(path,approval)
        return {'validation':'pass' if result['status']=='verified_candidate' else 'fail',
                'test_methods':result.get('candidate',{}).get('tests'),'randomized_cases':600,'additional_boundary_cases':4,
                'verification':result}
    except (ValueError,OSError,KeyError,TypeError,SyntaxError) as exc:
        return {'validation':'fail','reason':type(exc).__name__}


def fresh_local(work,plan,directory):
    validate_plan(work,plan)
    return project_dag.run(work,plan,directory,reviewer=fixture_review)


def local_check(root):
    work=root/'local'
    prepare(work)
    start=time.monotonic()
    result=fresh_local(work,f.PLAN,root/'local-execution')
    report={'dag':result,'cloud_calls':0,'validation':'not_run'}
    if result['status']=='verified_project_candidate':
        report.update(evaluate(Path(result['candidate']),root/'local-evaluation'))
    report['elapsed_seconds']=round(time.monotonic()-start,2)
    return report


def valid_usage(usage):
    return (isinstance(usage,dict) and all(type(usage.get(k)) is int and usage[k]>=0 for k in
        ('input_tokens','cached_input_tokens','output_tokens')) and usage['cached_input_tokens']<=usage['input_tokens'])


def case(codex,root,mode,model=None,effort=None,*,compact=False):
    work=root/mode
    prepare(work)
    prompt=COMMON+'\n'+((COMPACT_RULES if compact else PLAN_RULES) if mode=='dag' else 'Use only primary cloud model and ordinary workspace tools. Write the solution yourself. No LocalCrew or other model.')
    args=[codex,'exec','--json','--ephemeral','--no-subagents','--skip-git-repo-check','--sandbox','workspace-write',
          '--cd',str(work),'--color','never','-c','mcp_servers.localcrew.enabled=false']
    if model:
        args+=['--model',model]
    if effort:
        args+=['-c','model_reasoning_effort='+json.dumps(effort)]
    args.append(prompt)
    start=time.monotonic()
    events_path=root/(mode+'.jsonl')
    with events_path.open('wb') as out,(root/(mode+'.stderr.txt')).open('wb') as err:
        try:
            code=subprocess.run(args,stdout=out,stderr=err,cwd=work,timeout=300).returncode
        except subprocess.TimeoutExpired:
            code='timeout'
    events=run_pair.read_events(events_path)
    calls=[e for e in events if e.get('type')=='item.completed' and e.get('item',{}).get('type')=='mcp_tool_call']
    usage=run_pair.summarize_usage(events)
    report={'mode':mode,'exit_code':code,'cloud_usage':usage,'cloud_elapsed_seconds':round(time.monotonic()-start,2),
            'accepted':False,'validation':'not_run','local_jobs':[]}
    def finish(reason=None):
        report['elapsed_seconds']=round(time.monotonic()-start,2)
        if reason:
            report['reason']=reason
        return report
    if code!=0 or not valid_usage(usage) or calls or any(e.get('type') in ('error','turn.failed') for e in events):
        return finish('Cloud execution/usage or treatment incomplete; stop')
    candidate=work
    if mode=='dag':
        report['planning_mode']='compact_catalog' if compact else 'full_manifest'
        try:
            if any(review.read(work,n)!=v.encode() for n,v in f.FILES.items()):
                return finish('Planner changed protected inputs')
            p=work/'plan.json'
            review.regular(p)
            if p.stat().st_size>24000:
                return finish('Plan too large')
            plan=json.loads(p.read_text(encoding='utf-8-sig'),object_pairs_hook=server.unique_json_object)
            if compact:
                compiled=compact_plan.compile_plan(work,reviewed_catalog(),plan)
                template=compiled['template']
                compact_plan.revalidate(work,reviewed_catalog(),template)
                report['compact_brief_bytes']=len(json.dumps(plan,separators=(',',':')).encode())
                plan=compiled['manifest']
                report['expanded_plan_bytes']=len(json.dumps(plan,separators=(',',':')).encode())
                (root/'compiled-template.json').write_text(json.dumps(template,indent=2),encoding='utf-8')
            result=fresh_local(work,plan,root/'dag-execution')
            report['dag']=result
            report['local_jobs']=three_way.metric_jobs(root/'dag-execution'/'local-metrics.jsonl')
            if result['status']!='verified_project_candidate':
                return finish('DAG failed; no fallback')
            candidate=Path(result['candidate'])
        except (ValueError,OSError,KeyError,TypeError,SyntaxError) as exc:
            return finish('Plan rejected: '+type(exc).__name__)
    result=evaluate(candidate,root/(mode+'-evaluation'))
    report.update(result)
    report['accepted']=result['validation']=='pass'
    return finish()


def compare(reports):
    if set(reports)!=set(MODES) or not all(r.get('accepted') is True for r in reports.values()):
        return None
    result=run_pair.compare_usage({'baseline':reports['baseline'],'hybrid':reports['dag']})
    if result:
        result['counts']['dag']=result['counts'].pop('hybrid')
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--local-check',action='store_true')
    mode.add_argument('--run',action='store_true',help='Authorize up to TWO cloud Codex turns')
    p.add_argument('--order',choices=('dag,baseline','baseline,dag'),default='dag,baseline')
    p.add_argument('--compact-plan',action='store_true',help='Compare the reviewed-catalog compact planner instead of the full manifest')
    p.add_argument('--model')
    p.add_argument('--effort')
    args=p.parse_args()
    if args.compact_plan and not args.run:
        p.error('--compact-plan requires --run; use compact_demo for local-only check')
    server.BASE=os.getenv('LOCALCREW_BASE_URL','http://127.0.0.1:8484/v1').rstrip('/')
    server.MODEL=os.getenv('LOCALCREW_MODEL','qwen4-35b-a3b')
    server.REASONING_EFFORT=os.getenv('LOCALCREW_REASONING_EFFORT','none')
    # Health check before spending any cloud allowance.
    try:
        data=server.api('/models')
        if not any(row.get('id')==server.MODEL for row in data.get('data',[])):
            raise ValueError('Configured local model not advertised')
    except (ValueError,OSError,TypeError,KeyError):
        p.exit(1,'Local server/model unavailable. Start TriDrake; no cloud calls made.\n')
    root=ROOT/'.localcrew'/'scale_benchmarks'/uuid.uuid4().hex[:12]
    root.mkdir(parents=True)
    print('Results:',root,flush=True)
    if args.local_check:
        result=local_check(root)
        (root/'summary.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
        print(json.dumps(result,indent=2),flush=True)
        return 0 if result['validation']=='pass' else 1
    codex=shutil.which('codex')
    if not codex:
        p.error('codex not available')
    reports={}
    for mode in args.order.split(','):
        print('Running',mode,'(cloud allowance is used)...',flush=True)
        reports[mode]=case(codex,root,mode,args.model,args.effort,compact=args.compact_plan)
        print(json.dumps(reports[mode],indent=2),flush=True)
        if not reports[mode]['accepted']:
            print('Stopped before further cloud turns; no savings claim.',flush=True)
            break
    comparison=compare(reports)
    (root/'summary.json').write_text(json.dumps({'reports':reports,'comparison':comparison},indent=2),encoding='utf-8')
    print(json.dumps(comparison,indent=2),flush=True)
    print('Summary:',root/'summary.json',flush=True)
    return 0 if comparison else 1


if __name__=='__main__':
    raise SystemExit(main())
