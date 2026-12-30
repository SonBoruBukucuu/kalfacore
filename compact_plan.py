"""Offline compiler for reviewed flat Python projects.

A parent supplies requirements + trusted test coverage once; a compact brief
only groups already approved files. No model calls, execution or file writes.
Static imports are a conservative subset, NOT complete dependency discovery.
"""
import ast
import json
import re
from pathlib import Path

import project_dag
import project_review as review
import repair_loop


def module(name):
    if not isinstance(name,str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*\.py',name):
        raise ValueError('Only flat named Python modules are supported')
    return name[:-3]


def imports(raw, known):
    tree=ast.parse(raw.decode('utf-8-sig'))
    top=[n for n in tree.body if isinstance(n,(ast.Import,ast.ImportFrom))]
    result=set()
    for n in ast.walk(tree):
        if isinstance(n,(ast.Import,ast.ImportFrom)) and n not in top:
            raise ValueError('Conditional or nested imports require parent review')
        if isinstance(n,ast.Name) and n.id in {'__import__','eval','exec','compile','importlib','globals','locals','getattr','setattr'}:
            raise ValueError('Dynamic dependency or reflection requires parent review')
    for n in top:
        if isinstance(n,ast.ImportFrom):
            if n.level or n.module not in known or any(a.name=='*' for a in n.names):
                raise ValueError('Unknown, relative or wildcard imports require parent review')
            result.add(known[n.module])
        else:
            for alias in n.names:
                if alias.name not in known:
                    raise ValueError('External or unresolved import requires parent review')
                result.add(known[alias.name])
    return result


def compile_plan(root,catalog,brief=None):
    """Validate the complete approved catalog before compiling mechanical metadata.

    Catalog contains requirements and test mapping independently provided by
    the reviewer. No inference of task intent, semantic dependencies or test coverage.
    """
    root=Path(root).resolve(strict=True)
    required={'requirements','tests','support','max_repairs'}
    if not isinstance(catalog,dict) or not required <= set(catalog) <= required | {'repair_hints'}:
        raise ValueError('Invalid reviewed catalog')
    req=catalog['requirements']
    tests=catalog['tests']
    support=catalog['support']
    if (not isinstance(req,dict) or not 1<=len(req)<=16 or not isinstance(tests,dict)
            or set(tests)!=set(req) or not isinstance(support,list)
            or not all(isinstance(n,str) for n in support)):
        raise ValueError('Explicit requirements and test map required')
    sources=list(req)
    test_names=[]
    for name in sources:
        module(name)
        if review.is_test(name) or not isinstance(req[name],str) or not req[name].strip() or len(req[name])>1600:
            raise ValueError('Invalid source or requirement')
        t=tests[name]
        if not isinstance(t,dict) or set(t)!={'path','min_tests'} or not isinstance(t['path'],str):
            raise ValueError('Explicit trusted test path/count required')
        module(t['path'])
        if not review.is_test(t['path']) or type(t['min_tests']) is not int or not 1<=t['min_tests']<=10000:
            raise ValueError('Invalid trusted test declaration')
        test_names.append(t['path'])
    for name in support:
        module(name)
        if review.is_test(name):
            raise ValueError('Test support not supported by this flat compiler')
    hints=repair_loop.validate_hints(catalog.get('repair_hints'),test_names)
    names=sources+support+test_names
    if len(names)>review.MAX_FILES or len({n.casefold() for n in names})!=len(names):
        raise ValueError('Overlapping paths or tests; explicit review required')
    if type(catalog['max_repairs']) is not int or not 0<=catalog['max_repairs']<=2:
        raise ValueError('Invalid repair budget')
    raw={n:review.read(root,n) for n in names}
    known={module(n):n for n in sources+support}
    graph={n:imports(raw[n],known) for n in sources+support}
    # Reject even cycles inside a proposed group: a static import cycle can
    # hide an initialization dependency that this limited compiler cannot resolve.
    visiting,done=set(),set()
    def visit(n):
        if n in visiting:
            raise ValueError('Source import cycle requires review')
        if n not in done:
            visiting.add(n)
            for dep in graph[n]:
                visit(dep)
            visiting.remove(n)
            done.add(n)
    for n in graph:
        visit(n)
    if brief is None:
        brief={'groups':[[n] for n in sources]}
    if not isinstance(brief,dict) or set(brief)!={'groups'}:
        raise ValueError('Compact brief must only contain groups')
    groups=brief['groups']
    if not isinstance(groups,list) or not 1<=len(groups)<=8:
        raise ValueError('One to eight groups required')
    flat=[]
    for group in groups:
        if not isinstance(group,list) or not 1<=len(group)<=4 or not all(isinstance(n,str) for n in group):
            raise ValueError('Invalid group')
        flat+=group
    if len(set(flat))!=len(flat) or set(flat)!=set(sources):
        raise ValueError('Groups must cover each approved source exactly once')
    owner={n:f'g{i}' for i,group in enumerate(groups,1) for n in group}
    tasks=[]
    for i,group in enumerate(groups,1):
        ident=f'g{i}'
        reads=set()
        def add_read(n):
            if n in group or n in reads:
                return
            reads.add(n)
            # A read-only support module may import an edited module, so
            # follow it until the next owned source to preserve scheduling.
            if n in support:
                for dep in graph[n]:
                    add_read(dep)
        for n in group:
            for dep in graph[n]:
                add_read(dep)
        deps=sorted({owner[n] for n in reads if n in owner})
        text='\n'.join(f'{n}: {req[n]}' for n in group)
        if len(text)>1600:
            raise ValueError('Grouped requirements exceed prompt budget')
        tasks.append({'id':ident,'depends_on':deps,'edits':group[:],'reads':sorted(reads),
                      'tests':[tests[n]['path'] for n in group],
                      'min_tests':sum(tests[n]['min_tests'] for n in group),'task':text})
    manifest={'sources':sources,'tests':test_names,'support':support[:],
              'final_min_tests':sum(t['min_tests'] for t in tests.values()),
              'max_repairs':catalog['max_repairs'],'tasks':tasks}
    order,_=project_dag.validate(root,manifest)
    # Bind template to exact inputs, catalog and brief; no silent stale reuse.
    template={'version':1,'catalog_sha256':review.fingerprint(catalog),'brief':json.loads(json.dumps(brief)),
              'inputs':{n:review.digest(raw[n]) for n in names},'manifest':manifest}
    if hints:
        template['repair_hints']=hints
    template['sha256']=review.fingerprint(template)
    return {'status':'review_required','template':template,'manifest':manifest,
            'order':[t['id'] for t in order],
            'dependencies':{n:sorted(d) for n,d in graph.items()},
            'cloud_calls':0,'local_calls':0,
            'note':'Static imports and caller-supplied test coverage; parent must approve plan before execution.'}


def revalidate(root,catalog,template):
    """Recompile rather than using unverified cached plans or modified inputs."""
    if not isinstance(template,dict) or 'brief' not in template or 'sha256' not in template:
        raise ValueError('Invalid template')
    actual=compile_plan(root,catalog,template['brief'])
    if actual['template']!=template:
        raise ValueError('Template or inputs changed; review a fresh plan')
    return actual
