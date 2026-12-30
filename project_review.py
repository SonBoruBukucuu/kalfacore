"""Prepare explicit Python project snapshots and test a reviewed candidate.

A snapshot is not a sandbox. Run only after reviewing ALL code and tests.
No model calls, source writes, automatic application or cloud fallback.
"""
import argparse
import ast
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

MAX_FILE = 64_000
MAX_FILES = 64
HARNESS = """import json, os, re, sys, unittest
sys.path.insert(0, os.getcwd())
class Result(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.details = []
    def remember(self, test, err):
        if len(self.details) >= 8:
            return
        name = test.id()
        kind = err[0].__name__
        if not re.fullmatch(r'[A-Za-z0-9_.]{1,160}', name):
            name = 'unnamed_test'
        if not re.fullmatch(r'[A-Za-z0-9_]{1,60}', kind):
            kind = 'Exception'
        self.details.append({'test': name, 'exception': kind})
    def addFailure(self, test, err):
        self.remember(test, err)
        super().addFailure(test, err)
    def addError(self, test, err):
        self.remember(test, err)
        super().addError(test, err)
    def addSubTest(self, test, subtest, err):
        if err is not None:
            self.remember(test, err)
        super().addSubTest(test, subtest, err)
suite = unittest.defaultTestLoader.loadTestsFromNames(sys.argv[1:])
result = unittest.TextTestRunner(verbosity=2, resultclass=Result).run(suite)
print(json.dumps(dict(tests=result.testsRun, skipped=len(result.skipped),
    failures=len(result.failures), errors=len(result.errors),
    unexpected_successes=len(result.unexpectedSuccesses), expected_failures=len(result.expectedFailures),
    failure_details=result.details)))
sys.exit(0 if result.wasSuccessful() else 1)
"""


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def fingerprint(data):
    return digest(json.dumps(data, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode())


def regular(path):
    info = path.lstat()
    if path.is_symlink() or getattr(info, 'st_file_attributes', 0) & 0x400:
        raise ValueError('Symlinks and reparse points are not supported')
    if not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)):
        raise ValueError('Nonregular filesystem entry is not supported')
    if stat.S_ISREG(info.st_mode) and info.st_nlink != 1:
        raise ValueError('Hard-linked files are not supported')
    return info


def checked_path(root, name, missing=False):
    if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9_/.-]{1,180}', name):
        raise ValueError('Expected explicit relative Python path')
    parts = name.split('/')
    if any(not p or p.startswith('.') or p.endswith('.') or p.lower() in {'__pycache__', 'node_modules', 'secrets', 'credentials'}
           or any(s in p.lower() for s in ('secret', 'credential', 'token', 'private_key', 'id_rsa'))
           or re.fullmatch(r'(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?', p, re.I) for p in parts) or not name.endswith('.py'):
        raise ValueError('Unsafe or unsupported file path')
    path = root
    for i, part in enumerate(parts):
        path = path / part
        if missing and i == len(parts)-1:
            if os.path.lexists(path) or any(p.name.casefold() == part.casefold() for p in path.parent.iterdir()):
                raise ValueError('Creation target already exists')
            return path
        info = regular(path)
        if i == len(parts)-1 and not stat.S_ISREG(info.st_mode):
            raise ValueError('Expected regular file')
        if i != len(parts)-1 and not stat.S_ISDIR(info.st_mode):
            raise ValueError('Expected directory')
    return path


def read(root, name):
    with checked_path(root, name).open('rb') as handle:
        raw = handle.read(MAX_FILE+1)
    if len(raw) > MAX_FILE or b'\0' in raw:
        raise ValueError('File exceeds limit or is binary')
    raw.decode('utf-8-sig')
    return raw


def is_test(name):
    parts = name.lower().split('/')
    return any(p in {'test', 'tests'} for p in parts[:-1]) or parts[-1].startswith('test_') or parts[-1].endswith('_test.py') or parts[-1] == 'conftest.py'


def module_name(name):
    module = name[:-3].replace('/', '.')
    if not all(p.isidentifier() for p in module.split('.')):
        raise ValueError('Test modules must have valid Python identifiers')
    return module


def prepare(root, manifest, directory, *, max_changes=4):
    """Prepare two copies from an explicit reviewed manifest; never execute code."""
    root = Path(root).resolve(strict=True)
    directory = Path(directory).resolve()
    if directory.exists():
        raise FileExistsError('New review directory required')
    if not isinstance(manifest, dict) or set(manifest) != {'sources', 'tests', 'support', 'changes', 'min_tests'}:
        raise ValueError('Invalid review manifest')
    sources, tests, support = (manifest[k] for k in ('sources', 'tests', 'support'))
    if not all(isinstance(x, list) and all(isinstance(n, str) for n in x) for x in (sources, tests, support)):
        raise ValueError('Explicit file lists required')
    names = sources + tests + support
    if not sources or not tests or len(names) > MAX_FILES or len({n.casefold() for n in names}) != len(names):
        raise ValueError('Missing, duplicated or too many files')
    if any(is_test(n) for n in sources) or not all(is_test(n) and not n.endswith('/__init__.py') for n in tests):
        raise ValueError('Tests cannot be editable sources')
    modules = [module_name(n) for n in tests]
    if type(manifest['min_tests']) is not int or not 1 <= manifest['min_tests'] <= 10000:
        raise ValueError('Positive minimum test count required')
    changes = manifest['changes']
    if type(max_changes) is not int or not 1 <= max_changes <= 16:
        raise ValueError('Invalid composition limit')
    if not isinstance(changes, list) or not 1 <= len(changes) <= max_changes:
        raise ValueError('Invalid number of proposed changes')
    proposed = {}
    for row in changes:
        if not isinstance(row, dict) or set(row) != {'path', 'base_sha256', 'candidate', 'candidate_sha256'}:
            raise ValueError('Invalid change')
        name = row['path']
        if name not in sources or name in proposed:
            raise ValueError('Change is not an explicitly editable source')
        if not isinstance(row['candidate'], str):
            raise ValueError('Invalid candidate')
        raw = row['candidate'].encode('utf-8')
        if not raw.strip() or len(raw) > MAX_FILE or b'\0' in raw or digest(raw) != row['candidate_sha256']:
            raise ValueError('Invalid candidate digest or size')
        ast.parse(raw.decode('utf-8'), filename=name)
        proposed[name] = (row['base_sha256'], raw)
    baseline, candidate = {}, {}
    for name in names:
        if name in proposed and proposed[name][0] is None:
            checked_path(root, name, missing=True)
        else:
            baseline[name] = read(root, name)
        if name in proposed:
            base, raw = proposed[name]
            if base is not None and digest(baseline[name]) != base:
                raise ValueError('Source changed after proposal')
            candidate[name] = raw
        else:
            candidate[name] = baseline[name]
    if baseline == candidate:
        raise ValueError('No candidate changes')
    plan = {'version': 1, 'root': str(root), 'baseline': {n: digest(v) for n,v in baseline.items()},
            'candidate': {n: digest(v) for n,v in candidate.items()}, 'created': sorted(set(candidate)-set(baseline)),
            'tests': tests, 'modules': modules, 'min_tests': manifest['min_tests']}
    directory.mkdir(parents=True, exist_ok=False)
    for label, files in (('baseline', baseline), ('candidate', candidate)):
        for name, raw in files.items():
            path = directory / label / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('xb') as handle:
                handle.write(raw)
    receipt = {'plan': plan, 'review_sha256': fingerprint(plan)}
    (directory / 'review.json').write_text(json.dumps(receipt, indent=2), encoding='utf-8')
    return {'status': 'review_required', 'directory': str(directory), 'review_sha256': receipt['review_sha256'],
            'tests': tests, 'changed_files': sorted(proposed), 'applied': False, 'cloud_calls': 0}


def check_integrity(directory, plan):
    for label in ('baseline', 'candidate'):
        root = directory / label
        regular(root)
        expected = plan[label]
        actual = set()
        for current, dirs, files in os.walk(root, followlinks=False):
            for name in dirs + files:
                regular(Path(current) / name)
            for name in files:
                actual.add((Path(current) / name).relative_to(root).as_posix())
        if actual != set(expected):
            raise ValueError('Snapshot file set changed')
        if any(digest(read(root, name)) != sha for name, sha in expected.items()):
            raise ValueError('Snapshot content changed')
    original = Path(plan['root'])
    regular(original)
    if any(digest(read(original, n)) != sha for n, sha in plan['baseline'].items()):
        raise ValueError('Original source or tests changed')
    for n in plan['created']:
        checked_path(original, n, missing=True)


def run_tests(work, modules, minimum, timeout):
    """Only called for a reviewed snapshot. Ordinary Python process, NOT sandboxed."""
    # Do not hand ordinary application secrets or provider credentials to test code.
    # This reduces inherited environment exposure, not filesystem/network access.
    allowed = {'SYSTEMROOT', 'WINDIR', 'SYSTEMDRIVE', 'COMSPEC', 'PATH', 'PATHEXT',
               'TEMP', 'TMP', 'TMPDIR', 'LANG', 'LC_ALL', 'LC_CTYPE', 'TZ'}
    env = {k: v for k, v in os.environ.items() if k.upper() in allowed}
    try:
        result = subprocess.run([sys.executable, '-I', '-B', '-c', HARNESS, *modules],
                                cwd=work, capture_output=True, text=True, encoding='utf-8',
                                errors='replace', timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        return {'status': 'timeout'}, 'Test process timed out'
    log = result.stdout + '\n' + result.stderr
    try:
        data = json.loads(result.stdout.strip().splitlines()[-1])
        fields = {'tests', 'skipped', 'failures', 'errors', 'unexpected_successes', 'expected_failures'}
        details = data.pop('failure_details')
        if set(data) != fields or not all(type(v) is int and v >= 0 for v in data.values()):
            raise ValueError('Invalid test receipt')
        if not isinstance(details, list) or len(details) > 8 or any(
            not isinstance(d, dict) or set(d) != {'test', 'exception'}
            or not isinstance(d['test'], str) or not re.fullmatch(r'[A-Za-z0-9_.]{1,160}', d['test'])
            or not isinstance(d['exception'], str) or not re.fullmatch(r'[A-Za-z0-9_]{1,60}', d['exception'])
            for d in details):
            raise ValueError('Invalid test diagnostics')
    except (TypeError, ValueError, IndexError, KeyError, AttributeError):
        return {'status': 'invalid_receipt', 'exit_code': result.returncode}, log
    passed = result.returncode == 0 and data['tests'] >= minimum and not any(data[k] for k in fields-{'tests'})
    return {'status': 'pass' if passed else 'fail', 'exit_code': result.returncode, **data, 'failure_details': details}, log


def verify(directory, approval, *, timeout=30):
    """Execute only an explicitly approved fingerprint; caller must review all files."""
    directory = Path(directory).resolve(strict=True)
    regular(directory / 'review.json')
    receipt = json.loads((directory / 'review.json').read_text(encoding='utf-8'))
    plan = receipt['plan']
    if approval != receipt['review_sha256'] or approval != fingerprint(plan):
        raise ValueError('Review fingerprint mismatch; do not execute')
    if type(timeout) is not int or not 1 <= timeout <= 120:
        raise ValueError('Timeout must be 1-120 seconds')
    summary = {'status': 'stopped', 'review_sha256': approval, 'applied': False, 'cloud_calls': 0}
    if any(os.path.lexists(directory / name) for name in ('result.json', 'baseline-tests.txt', 'candidate-tests.txt')):
        raise ValueError('Review already attempted; create a fresh snapshot')
    check_integrity(directory, plan)
    for label in ('baseline', 'candidate'):
        report, log = run_tests(directory / label, plan['modules'], plan['min_tests'], timeout)
        with (directory / (label+'-tests.txt')).open('x', encoding='utf-8') as handle:
            handle.write(log)
        summary[label] = report
        try:
            check_integrity(directory, plan)
        except (ValueError, OSError):
            summary['reason'] = 'File integrity changed; discard snapshots'
            break
        if report['status'] not in ('pass', 'fail'):
            summary['reason'] = 'Test runner incomplete'
            break
    else:
        summary.update(status='verified_candidate' if summary['candidate']['status'] == 'pass' else 'candidate_failed',
                       originals_unchanged=True, tests_unchanged=True)
    with (directory / 'result.json').open('x', encoding='utf-8') as handle:
        json.dump(summary, handle, indent=2)
    return summary


def package_changes(package):
    return [{k: row[k] for k in ('path', 'base_sha256', 'candidate', 'candidate_sha256')} for row in package['changes']]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='mode', required=True)
    prep = sub.add_parser('prepare')
    prep.add_argument('--root', required=True)
    prep.add_argument('--manifest', required=True)
    prep.add_argument('--directory', required=True)
    run = sub.add_parser('verify', help='Runs reviewed Python on this computer; NOT a sandbox')
    run.add_argument('--directory', required=True)
    run.add_argument('--approve-reviewed', required=True, help='Exact review SHA-256, after inspecting all code/tests')
    args = parser.parse_args()
    try:
        if args.mode == 'prepare':
            manifest = json.loads(Path(args.manifest).read_text(encoding='utf-8-sig'))
            result = prepare(args.root, manifest, args.directory)
        else:
            result = verify(args.directory, args.approve_reviewed)
        print(json.dumps(result, indent=2))
        return 0 if result['status'] in ('review_required', 'verified_candidate') else 1
    except (ValueError, OSError, KeyError, TypeError, SyntaxError) as exc:
        parser.exit(1, f'Review stopped: {type(exc).__name__}: {exc}\n')


if __name__ == '__main__':
    raise SystemExit(main())
