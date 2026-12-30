"""Harmless local regressions for hardened file and process boundaries."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import stat
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import project_review as review
import server


class BoundaryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / 'project'
        self.root.mkdir()
        self.metrics = self.base / 'metrics.jsonl'
        for name, value in [('ROOT', str(self.root)), ('METRICS', self.metrics), ('PROPOSALS', {}), ('PACKAGES', {})]:
            p = patch.object(server, name, value)
            p.start()
            self.addCleanup(p.stop)

    def hardlink(self, src, dst):
        try:
            os.link(src, dst)
        except OSError as exc:
            self.skipTest(f'Hard links unavailable: {type(exc).__name__}')

    def symlink(self, src, dst, *, directory=False):
        try:
            dst.symlink_to(src, target_is_directory=directory)
        except OSError as exc:
            self.skipTest(f'Symlinks unavailable: {type(exc).__name__}')

    def test_external_hardlink_not_read_or_sent_to_model(self):
        outside = self.base / 'dummy.txt'
        outside.write_text('harmless external marker', encoding='utf-8')
        self.hardlink(outside, self.root / 'alias.txt')
        with patch('server.api') as api, self.assertRaises(ValueError):
            server.delegate('Summarize', files=['alias.txt'])
        api.assert_not_called()

    def test_project_review_rejects_hardlinked_source(self):
        outside = self.base / 'dummy.py'
        outside.write_text('VALUE = 1\n', encoding='utf-8')
        self.hardlink(outside, self.root / 'alias.py')
        with self.assertRaises(ValueError):
            review.read(self.root, 'alias.py')

    def test_hardlinked_metrics_are_not_read_or_appended(self):
        outside = self.base / 'dummy.txt'
        raw = b'harmless marker\n'
        outside.write_bytes(raw)
        self.hardlink(outside, self.metrics)
        self.assertFalse(server.record({'type': 'job', 'job_id': 'dummy'}))
        with self.assertRaises(ValueError):
            list(server.events())
        self.assertEqual(outside.read_bytes(), raw)

    def test_link_and_reparse_metadata_rejected_without_link_privileges(self):
        path = self.root/'dummy.py'
        path.write_bytes(b'VALUE = 1\n')
        for info in (SimpleNamespace(st_mode=stat.S_IFREG,st_nlink=2,st_file_attributes=0),
                     SimpleNamespace(st_mode=stat.S_IFREG,st_nlink=1,st_file_attributes=0x400),
                     SimpleNamespace(st_mode=stat.S_IFLNK,st_nlink=1,st_file_attributes=0)):
            with self.subTest(mode=info.st_mode,links=info.st_nlink,attributes=info.st_file_attributes), patch.object(Path,'lstat',return_value=info):
                with self.assertRaises(ValueError):
                    server.plain_entry(path)
                with self.assertRaises(ValueError):
                    review.regular(path)

    def test_simulated_redirected_storage_rejected_before_mkdir(self):
        path = self.base/'not-created'
        with patch.object(Path,'resolve',return_value=self.base/'elsewhere'), patch.object(Path,'mkdir') as mkdir, self.assertRaises(ValueError):
            server.storage_directory(path,create=True)
        mkdir.assert_not_called()

    def test_nested_symlink_blocked_for_read_and_create(self):
        real = self.root / 'real'
        real.mkdir()
        (real / 'code.py').write_bytes(b'VALUE = 1\n')
        self.symlink(real, self.root / 'alias', directory=True)
        for action in ('edit', 'create'):
            with self.assertRaises(ValueError):
                server.package_snapshot([{'path': 'alias/code.py' if action == 'edit' else 'alias/new.py', 'action': action}])
        with self.assertRaises(ValueError):
            server.read_project_file('alias/code.py')

    def test_redirected_staging_parent_is_rejected(self):
        outside = self.base / 'outside'
        outside.mkdir()
        linked = self.base / 'staged'
        self.symlink(outside, linked, directory=True)
        with self.assertRaises(ValueError):
            server.storage_directory(linked, create=True)
        self.assertEqual(list(outside.iterdir()), [])

    @unittest.skipUnless(os.name == 'nt', 'Windows junction test')
    def test_windows_junction_blocks_project_and_storage_access(self):
        # Native Windows directory junctions usually do not need symlink privileges.
        # All paths are newly created under this test's temporary directory.
        outside = self.base / 'junction-target'
        outside.mkdir()
        marker = outside / 'code.py'
        marker.write_bytes(b'VALUE = 1\n')
        alias = self.root / 'junction-alias'
        env = dict(os.environ, LOCALCREW_TEST_LINK=str(alias), LOCALCREW_TEST_TARGET=str(outside))
        try:
            result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
                "$ErrorActionPreference='Stop'; New-Item -ItemType Junction -Path $env:LOCALCREW_TEST_LINK -Target $env:LOCALCREW_TEST_TARGET | Out-Null"],
                env=env, capture_output=True, timeout=15)
        except (OSError, subprocess.TimeoutExpired) as exc:
            self.skipTest(f'Junction creation unavailable: {type(exc).__name__}')
        if result.returncode != 0:
            self.skipTest('Junction creation unavailable in this environment')
        # Never recursively remove the target. Unlink only the disposable junction.
        info = alias.lstat()
        self.assertTrue(getattr(info, 'st_file_attributes', 0) & 0x400)
        self.assertEqual(alias.resolve(strict=True), outside)
        self.addCleanup(alias.rmdir)
        with self.assertRaises(ValueError):
            server.read_project_file('junction-alias/code.py')
        with self.assertRaises(ValueError):
            server.package_snapshot([{'path':'junction-alias/new.py','action':'create'}])
        with self.assertRaises(ValueError):
            server.storage_directory(alias, create=True)
        with self.assertRaises(ValueError):
            review.read(self.root, 'junction-alias/code.py')
        self.assertEqual(marker.read_bytes(), b'VALUE = 1\n')
        self.assertFalse((outside/'new.py').exists())

    def test_windows_unsafe_paths_rejected_without_api(self):
        for name in ('CON.txt', 'NUL.txt', 'COM1.py', 'LPT¹.txt', 'dir//a.py', 'dir/../a.py', 'file.py ', 'a.py:stream', 'a\\b.py', 'a\n.py'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                server.read_project_file(name)

    def test_duplicate_content_field_rejected(self):
        (self.root / 'a.py').write_bytes(b'VALUE = 1\n')
        with patch('server.delegate',return_value={'output':'{"content":"VALUE = 2", "content":"VALUE = 3"}','job_id':'a'*32,'finish_reason':'stop'}):
            result = server.propose_edit('a.py', 'Edit')
        self.assertFalse(result['proposal_valid'])
        self.assertEqual((self.root/'a.py').read_bytes(), b'VALUE = 1\n')

    def test_duplicate_api_response_keys_rejected(self):
        with patch.object(server,'BASE','http://127.0.0.1:1/v1'), patch('server.build_opener') as opener:
            opener.return_value.open.return_value.__enter__.return_value.read.return_value = b'{"data":[],"data":[1]}'
            with self.assertRaisesRegex(ValueError,'Duplicate JSON key'):
                server.api('/models')

    def test_invalid_staged_record_never_reaches_confirmation(self):
        job = 'd'*32
        path = server.stage_path(job)
        path.parent.mkdir()
        with patch.object(server,'verification_status',return_value=None):
            for data in ('{"root":"a","root":"b"}', ' '*100001):
                path.write_text(data,encoding='utf-8')
                with self.assertRaises(ValueError):
                    server.apply_staged(job,lambda _:self.fail('Unexpected approval prompt'))

    def test_staging_rejects_identical_content_in_different_root(self):
        (self.root / 'a.py').write_bytes(b'VALUE = 1\n')
        second = self.base / 'second'
        second.mkdir()
        (second / 'a.py').write_bytes(b'VALUE = 1\n')
        job = 'a'*32
        with patch('server.delegate',return_value={'output':'{"content":"VALUE = 2"}','job_id':job,'finish_reason':'stop'}):
            self.assertTrue(server.propose_edit('a.py', 'Edit')['proposal_valid'])
        with patch.object(server,'ROOT',str(second)), self.assertRaises(ValueError):
            server.stage_edit(job)
        self.assertFalse(server.stage_path(job).exists())

    def test_review_subprocess_does_not_inherit_dummy_secret(self):
        (self.root / 'test_env.py').write_text('import os, unittest\nclass TestEnv(unittest.TestCase):\n    def test_env(self):\n        self.assertNotIn("LOCALCREW_DUMMY_SECRET", os.environ)\n',encoding='utf-8')
        with patch.dict(os.environ, {'LOCALCREW_DUMMY_SECRET':'harmless-test-marker'}):
            result,_ = review.run_tests(self.root, ['test_env'], 1, 10)
        self.assertEqual(result['status'],'pass')

    def test_existing_review_log_prevents_execution(self):
        src = self.root / 'a.py'
        src.write_bytes(b'VALUE = 1\n')
        (self.root/'test_a.py').write_bytes(b'import unittest\n')
        raw = b'VALUE = 2\n'
        directory = self.base/'review'
        prepared = review.prepare(self.root, {'sources':['a.py'],'tests':['test_a.py'],'support':[], 'min_tests':1,'changes':[{'path':'a.py','base_sha256':review.digest(src.read_bytes()),'candidate':raw.decode(),'candidate_sha256':review.digest(raw)}]},directory)
        log = directory/'baseline-tests.txt'
        log.write_bytes(b'preserve me')
        with patch('project_review.run_tests') as run, self.assertRaises(ValueError):
            review.verify(directory,prepared['review_sha256'])
        run.assert_not_called()
        self.assertEqual(log.read_bytes(),b'preserve me')

    def test_oversize_and_duplicate_stdio_requests_fail_closed(self):
        program = Path(server.__file__).resolve()
        ping = b'{"jsonrpc":"2.0","id":1,"method":"ping"}\n'
        # Oversized line ends with an apparent request; it must not be interpreted.
        data = b'x'*200002 + ping + b'{"id":2,"method":"ping","method":"tools/list"}\n' + ping
        result = subprocess.run([sys.executable,'-I','-B',str(program)],input=data,capture_output=True,timeout=10,check=True)
        replies = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual(len(replies),3)
        self.assertEqual([r.get('error',{}).get('code') for r in replies],[-32700,-32700,None])
        self.assertEqual(replies[-1]['id'],1)
