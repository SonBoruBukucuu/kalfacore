"""Compact plan experiment: same six-module fixture, reviewed catalog once.
Offline compilation and template reuse; optionally authorize one local-only run.
"""
import argparse
import json
import os
import sys
import time
import uuid
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import compact_plan
import project_review
import server
from benchmarks import scale_fixture as f, scale_pair


def catalog():
    return scale_pair.reviewed_catalog()


def brief():
    # Known reviewed grouping; no expensive model-generated boilerplate.
    return {'groups':[[n] for n in f.SOURCES]}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run',action='store_true',help='Authorize experimental local-only execution of the known fixture')
    args=p.parse_args()
    directory=ROOT/'.localcrew'/'compact_demos'/uuid.uuid4().hex[:12]
    directory.mkdir(parents=True)
    original=directory/'original'
    scale_pair.prepare(original)
    start=time.monotonic()
    cat=catalog()
    compact=compact_plan.compile_plan(original,cat,brief())
    reused=compact_plan.revalidate(original,cat,compact['template'])
    assert reused['manifest']==compact['manifest']
    raw=lambda x:len(json.dumps(x,separators=(',',':'),ensure_ascii=False).encode())
    report={'status':'compiled_for_review','compiler_seconds':round(time.monotonic()-start,4),
            'full_plan_bytes':raw(compact['manifest']),'compact_brief_bytes':raw(brief()),
            'catalog_bytes':raw(cat),'template_revalidated':True,
            'order':compact['order'],'dependencies':compact['dependencies'],'cloud_calls':0}
    # Existing known fixture's independent validator checks scope and test counts.
    scale_pair.validate_plan(original,compact['manifest'])
    (directory/'catalog.json').write_text(json.dumps(cat,indent=2),encoding='utf-8')
    (directory/'template.json').write_text(json.dumps(compact['template'],indent=2),encoding='utf-8')
    if args.run:
        server.BASE=os.getenv('LOCALCREW_BASE_URL','http://127.0.0.1:8484/v1').rstrip('/')
        server.MODEL=os.getenv('LOCALCREW_MODEL','qwen4-35b-a3b')
        server.REASONING_EFFORT=os.getenv('LOCALCREW_REASONING_EFFORT','none')
        try:
            data=server.api('/models')
            available=any(row.get('id')==server.MODEL for row in data.get('data',[]))
        except (ValueError,OSError,TypeError,KeyError):
            available=False
        if available:
            result=scale_pair.fresh_local(original,reused['manifest'],directory/'execution')
            report['execution']=result
            if result['status']=='verified_project_candidate':
                report['evaluation']=scale_pair.evaluate(Path(result['candidate']),directory/'evaluation')
            report['status']='pass' if report.get('evaluation',{}).get('validation')=='pass' else 'stopped'
        else:
            report.update(status='local_unavailable')
    (directory/'summary.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print('Results:',directory,flush=True)
    print(json.dumps(report,indent=2),flush=True)
    return 0 if report['status'] in ('compiled_for_review','pass') else 1


if __name__=='__main__':
    raise SystemExit(main())
