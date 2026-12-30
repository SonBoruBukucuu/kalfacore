"""Opt-in autonomous delegation benchmark on a disposable three-module Python project."""
import argparse
import ast
import builtins
import copy
import json
import random
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import server
from benchmarks import run_pair

SOURCES = {
    "pricing.py": "def subtotal(items):\n    return sum(price * qty for price, qty in items)\n\ndef discounted_total(amount, percent=0):\n    return amount\n",
    "shipping.py": "def shipping_fee(amount, has_items):\n    return 499 if has_items else 0\n",
    "checkout.py": "from pricing import subtotal, discounted_total\nfrom shipping import shipping_fee\n\ndef checkout(items, percent=0):\n    amount = subtotal(items)\n    net = discounted_total(amount, percent)\n    fee = shipping_fee(amount, bool(items))\n    return {'subtotal': amount, 'discount': 0, 'shipping': fee, 'total': net + fee}\n",
}
TASK = """Implement consistent integer-cent checkout discounts and shipping across pricing.py, shipping.py and checkout.py.
Keep function names/signatures. subtotal(items) sums (unit-price cents, quantity) pairs; leave its behavior unchanged. Assume valid nonnegative integer item data in a list. discounted_total(amount, percent=0) must reject bool, fractional, string or other non-int percent with ValueError, and reject percent outside 0..100 with ValueError. Return amount minus floor(amount*percent/100), using integer math only (even for huge integers). shipping_fee(amount, has_items) is zero for no items or amount >= 5000, otherwise 499. checkout(items, percent=0) returns exactly subtotal, discount, shipping, total keys (integer cents): discount = subtotal - net; decide shipping using net after discount, not subtotal. Preserve input list. Reuse pricing and shipping helpers and preserve existing imports in checkout; no new imports, attribute access, or extra top-level functions. Use simple pure Python expressions/loops. Edit only the three specified source files. The external independent validator will test results; do not inspect other workspaces or modify tests, use network, install dependencies, or run other cloud agents. Report completion briefly."""

NAMES = {"pricing.py": {"subtotal", "discounted_total"}, "shipping.py": {"shipping_fee"}, "checkout.py": {"checkout"}}
ALLOWED = set("Module FunctionDef arguments arg Return If Raise Assign AnnAssign AugAssign For Expr Constant Name Load Store List Tuple Dict Subscript BinOp Add Sub Mult FloorDiv Mod Compare Lt LtE Gt GtE Eq NotEq Is IsNot BoolOp And Or UnaryOp Not USub UAdd Call keyword IfExp ImportFrom alias GeneratorExp comprehension ListComp Pass".split())
BUILTINS = {n: getattr(builtins, n)
            for n in ("sum", "len", "bool", "int", "type", "isinstance", "ValueError", "TypeError", "range", "min", "max", "all", "any", "list", "tuple")}


def prepare(work):
    work.mkdir(parents=True, exist_ok=False)
    for name, content in SOURCES.items():
        (work / name).write_text(content, encoding="utf-8")


def restricted_load(work):
    """Narrow pure-source grammar and limited builtins, not a general-purpose sandbox."""
    exports = {}
    for name in SOURCES:
        path = work / name
        if not path.is_file() or path.is_symlink() or path.stat().st_size > 6000:
            raise ValueError("Missing or oversized source: " + name)
        tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=name)
        defined = [n.name for n in tree.body if isinstance(n, ast.FunctionDef)]
        if len(defined) != len(NAMES[name]) or set(defined) != NAMES[name]:
            raise ValueError("Unexpected function declarations: " + name)
        imports = [n for n in tree.body if isinstance(n, ast.ImportFrom)]
        expected = {("pricing", "subtotal"), ("pricing", "discounted_total"), ("shipping", "shipping_fee")} if name == "checkout.py" else set()
        actual = {(n.module, alias.name) for n in imports for alias in n.names}
        if actual != expected or any(n.level or any(a.asname for a in n.names) for n in imports):
            raise ValueError("Unexpected imports: " + name)
        if sum(len(n.names) for n in imports) != len(expected):
            raise ValueError("Duplicate imports")
        if name == "checkout.py":
            called = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
            if not {"subtotal", "discounted_total", "shipping_fee"} <= called:
                raise ValueError("Checkout must call all three helpers")
        for n in ast.walk(tree):
            if type(n).__name__ not in ALLOWED:
                raise ValueError("Unsupported syntax: " + type(n).__name__)
            if isinstance(n, ast.Name) and n.id.startswith("__"):
                raise ValueError("Dunder names forbidden")
            if isinstance(n, ast.arg) and n.arg.startswith("__"):
                raise ValueError("Dunder arguments forbidden")
            if isinstance(n, ast.FunctionDef) and (n not in tree.body or n.decorator_list):
                raise ValueError("Nested/decorated functions forbidden")
            if isinstance(n, ast.ImportFrom) and n not in imports:
                raise ValueError("Nested imports forbidden")
            if isinstance(n, ast.Call) and (not isinstance(n.func, ast.Name) or n.func.id not in set(BUILTINS) | set().union(*NAMES.values())):
                raise ValueError("Unexpected call")
        for n in tree.body:
            if not (isinstance(n, (ast.FunctionDef, ast.ImportFrom)) or isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str)):
                raise ValueError("Unexpected top-level statement")
        tree.body = [n for n in tree.body if not isinstance(n, ast.ImportFrom)]
        ns = {"__builtins__": dict(BUILTINS)}
        ns.update({symbol: exports[symbol] for _, symbol in expected})
        exec(compile(tree, name, "exec"), ns)
        exports.update({symbol: ns[symbol] for symbol in NAMES[name]})
    return exports


def oracle(work):
    f = restricted_load(work)
    checks = 0
    def check(actual, expected):
        nonlocal checks
        if type(actual) is not type(expected) or actual != expected or isinstance(expected, dict) and any(type(actual[k]) is not int for k in expected):
            raise AssertionError(f"Expected {expected!r}; got {actual!r}")
        checks += 1
    for percent in (True, False, -1, 101, 1.5, "10", None):
        for func, arg in ((f['discounted_total'], 100), (f['checkout'], [(100, 1)])):
            try:
                func(arg, percent)
            except ValueError:
                checks += 1
            else:
                raise AssertionError("Invalid percent accepted: " + repr(percent))
    for amount in (0, 1, 4999, 5000, 5001, 10**25):
        check(f['discounted_total'](amount), amount)
        for percent in (0, 1, 17, 50, 99, 100):
            check(f['discounted_total'](amount, percent), amount - amount * percent // 100)
        for has_items in (False, True):
            check(f['shipping_fee'](amount, has_items), 499 if has_items and amount < 5000 else 0)
    rng = random.Random(243)
    examples = [([], 0), ([(5000, 1)], 0), ([(5000, 1)], 1), ([(10001, 1)], 50), ([(0, 3)], 100), ([(10**25, 3)], 17)]
    examples += [([(rng.randrange(12000), rng.randrange(5)) for _ in range(rng.randrange(8))], rng.randrange(101)) for _ in range(200)]
    for items, percent in examples:
        before = copy.deepcopy(items)
        amount = sum(price * qty for price, qty in items)
        discount = amount * percent // 100
        net = amount - discount
        fee = 499 if items and net < 5000 else 0
        check(f['subtotal'](items), amount)
        check(f['checkout'](items, percent), {'subtotal': amount, 'discount': discount, 'shipping': fee, 'total': net + fee})
        check(items, before)
    check(f['checkout']([(5000, 1)]), {'subtotal': 5000, 'discount': 0, 'shipping': 0, 'total': 5000})
    return checks


def verify(work):
    # Run the narrow oracle in a separate process with a timeout. No arbitrary candidate imports.
    try:
        p = subprocess.run([sys.executable, '-I', '-B', str(Path(__file__).resolve()), '--oracle', str(work)],
                           capture_output=True, text=True, timeout=10)
        if p.returncode == 0:
            return {"validation": "pass", "checks": int(p.stdout.strip())}
        return {"validation": "fail", "error": p.stdout.strip()[-800:] or p.stderr.strip()[-800:]}
    except subprocess.TimeoutExpired:
        return {"validation": "fail", "error": "Oracle timed out"}


def local_check(root):
    work = root / 'local'; prepare(work)
    server.ROOT = str(work)
    server.METRICS = root / 'local-metrics.jsonl'
    specs = [{'path': name, 'action': 'edit'} for name in SOURCES]
    result = server.propose_package(specs, TASK)
    # Preview contract: copy only known candidate text into another disposable directory.
    candidate = root / 'candidate'; prepare(candidate)
    report = {k: result.get(k) for k in ('job_id', 'elapsed_seconds', 'prompt_tokens', 'completion_tokens', 'finish_reason', 'proposal_valid')}
    proposal = server.PACKAGES.get(result['job_id'])
    if not result.get('proposal_valid') or not proposal:
        return {**report, 'validation': 'fail', 'error': result.get('error', 'No changed proposal')}
    for row in proposal['changes']:
        (candidate / row['path']).write_text(row['candidate'], encoding='utf-8', newline='')
    report.update(verify(candidate))
    report['originals_unchanged'] = all((work / k).read_text(encoding='utf-8') == v for k,v in SOURCES.items())
    report['cloud_calls'] = 0
    return report


def case(root, mode, require_delegation=False):
    work = root / mode; prepare(work)
    before = run_pair.metric_ids()
    instruction = ('Use only your own reasoning and ordinary workspace tools. No LocalCrew or other models.' if mode == 'baseline' else
                   'You may use the registered LocalCrew MCP worker for bounded candidate edits. Decide independently what to delegate, how to split the task, and whether to revise. Use at most two local generation calls. No other models. If a tool or permission is denied, stop and disclose, do not retry or bypass. Review candidate changes before applying. Do not claim external oracle success. Do not call staging or result-reporting tools.')
    if mode == 'hybrid' and require_delegation:
        instruction = ('This is a policy-guided delegation experiment: use at least one and at most two generation calls to the registered LocalCrew MCP worker. '
                       'LocalCrew is the only permitted secondary model. Decide which self-contained part(s) to delegate and what context to provide; '
                       'you remain responsible for integrating and reviewing the complete project changes. '
                       'If the tool is missing, rejected or denied, stop and disclose that; do not run an alternate client or bypass the restriction. '
                       'Do not call staging or result-reporting tools. Do not claim external oracle success.')
    cmd = [shutil.which('codex'), 'exec', '--json', '--ephemeral', '--no-subagents', '--skip-git-repo-check', '--sandbox', 'workspace-write', '--cd', str(work), '--color', 'never',
           '-c', 'mcp_servers.localcrew.enabled=' + ('true' if mode == 'hybrid' else 'false')]
    if mode == 'hybrid':
        cmd += ['-c', 'mcp_servers.localcrew.env.LOCALCREW_ROOT=' + json.dumps(str(work))]
    cmd.append(TASK + '\n' + instruction)
    start = time.monotonic()
    event_path = root / (mode + '.jsonl')
    with event_path.open('wb') as out, (root / (mode + '.stderr.txt')).open('wb') as err:
        try:
            code = subprocess.run(cmd, stdout=out, stderr=err, cwd=work, timeout=300).returncode
        except subprocess.TimeoutExpired:
            code = 'timeout'
    events = run_pair.read_events(event_path)
    calls = [e['item'] for e in events if e.get('type') == 'item.completed' and e.get('item', {}).get('type') == 'mcp_tool_call']
    jobs = [v for k,v in run_pair.metric_ids().items() if k not in before]
    checks = verify(work)
    return {'mode': mode, 'delegation_policy': 'required' if require_delegation else 'optional', 'exit_code': code, 'elapsed_seconds': round(time.monotonic()-start, 2), 'cloud_usage': run_pair.summarize_usage(events),
            'local_jobs': jobs, 'mcp_tools': [{'server': c.get('server'), 'tool': c.get('tool'), 'status': c.get('status')} for c in calls],
            'files': {name: run_pair.digest(work / name) for name in SOURCES if (work / name).is_file() and not (work / name).is_symlink() and (work / name).stat().st_size <= 6000}, **checks}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--local-check', action='store_true')
    mode.add_argument('--run', action='store_true', help='Authorize up to two cloud Codex runs')
    mode.add_argument('--oracle', type=Path, help=argparse.SUPPRESS)
    p.add_argument('--require-delegation', action='store_true', help='Require one local generation call; still allow the agent to choose task partition')
    args = p.parse_args()
    if args.require_delegation and not args.run:
        p.error('--require-delegation applies only to --run')
    if args.oracle:
        try:
            print(oracle(args.oracle)); return 0
        except Exception as exc:
            print(type(exc).__name__ + ': ' + str(exc)); return 1
    root = ROOT / '.localcrew' / 'project_benchmarks' / uuid.uuid4().hex[:12]
    root.mkdir(parents=True)
    print('Results:', root, flush=True)
    if args.local_check:
        result = local_check(root)
        print(json.dumps(result, indent=2), flush=True)
        (root / 'summary.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
        return 0 if result['validation'] == 'pass' else 1
    if not shutil.which('codex'):
        p.error('codex not available')
    reports = {}
    for mode in ('hybrid', 'baseline'):
        r = reports[mode] = case(root, mode, args.require_delegation)
        print(json.dumps(r, indent=2), flush=True)
        good = r['exit_code'] == 0 and r['cloud_usage'] and r['validation'] == 'pass'
        good = good and (1 <= len(r['local_jobs']) <= 2 and all(j['status'] == 'completed' for j in r['local_jobs']) and all(c['status'] == 'completed' and c['server'] == 'localcrew' for c in r['mcp_tools']) if mode == 'hybrid' else not r['local_jobs'] and not r['mcp_tools'])
        if not good:
            if mode == 'hybrid' and not r['local_jobs'] and not r['mcp_tools'] and r['validation'] == 'pass':
                print('Stopped: valid solution but no observed LocalCrew delegation. No hybrid comparison or savings claim.', flush=True)
            else:
                print('Stopped: task, permissions, verification or treatment isolation failed. No savings claim.', flush=True)
            break
    (root / 'summary.json').write_text(json.dumps(reports, indent=2), encoding='utf-8')
    if len(reports) == 2 and good:
        print(json.dumps(run_pair.compare_usage(reports), indent=2), flush=True)
        return 0
    return 1


if __name__ == '__main__':
    sys.exit(main())
