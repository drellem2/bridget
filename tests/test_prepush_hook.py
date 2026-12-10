#!/usr/bin/env python3
# Copyright (C) 2026 Daniel Miller
# SPDX-License-Identifier: GPL-3.0-or-later
#
# Written for this fork of cloverross/bridget; not present upstream.
#
# bridget is free software: you can redistribute it and/or modify it under the
# terms of the GNU General Public License as published by the Free Software
# Foundation, either version 3 of the License, or (at your option) any later
# version. bridget is distributed in the hope that it will be useful, but WITHOUT
# ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS
# FOR A PARTICULAR PURPOSE. See the GNU General Public License for more details.
# You should have received a copy of the GNU General Public License along with
# bridget. If not, see <https://www.gnu.org/licenses/>.

"""hooks/pre-push refuses a push carrying a flagged word (mg-b8074).

The defect: bridget's branches reach public GitHub when a polecat pushes them,
and the refinery runs the box-local public-mirror word scan only at MERGE, after
the branch is already public. GitHub keeps serving a pushed sha after the
branch is deleted, so a gate at merge cannot take a leak back. hooks/pre-push
(ported from pogo, mg-13ba5) runs the same scanner over the commits being
pushed and refuses on a hit.

Every test drives a REAL `git push` into a local bare remote, with a stub
scanner standing in for the box-local one. The stub flags a test-only token;
the real word list never appears in this repository. HOME and POGO_HOME are
both throwaway, so the hook can never reach the developer's real scanner.
The positive controls are the refusals: without them, "the clean push passed"
would say nothing about whether the hook ran at all.
"""
import os
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / 'tests'))

import testtmp  # noqa: E402

HOOKS = REPO / 'hooks'

#: What the stub scanner flags. Test-only; not on any real list.
TOKEN = 'plantedpositivecontrol'

#: Mimics the real scanner's interface: POGO_GATE_BASE / POGO_GATE_HEAD in the
#: environment, exit 0 clean / 1 hit / 2 setup error. Scans added lines and
#: commit messages of base..head, and logs the range it was handed so a test
#: can assert WHICH commits the hook scanned.
STUB_SCANNER = '''#!/bin/sh
echo "$POGO_GATE_BASE $POGO_GATE_HEAD" >> "$STUB_LOG"
[ -f "$STUB_SETUP_ERROR" ] && { echo "stub: REFUSING: setup error"; exit 2; }
[ -n "$POGO_GATE_BASE" ] && [ -n "$POGO_GATE_HEAD" ] || exit 2
mb=$(git merge-base "$POGO_GATE_BASE" "$POGO_GATE_HEAD") || exit 2
hits=$( { git diff -U0 "$mb" "$POGO_GATE_HEAD" | grep '^+' ; git log --format=%B "$POGO_GATE_BASE..$POGO_GATE_HEAD"; } | grep -c ''' + TOKEN + ''')
[ "$hits" -eq 0 ] && { echo "stub: clean"; exit 0; }
echo "stub: FAIL $hits hit(s)"; exit 1
'''


class PrePushCase(unittest.TestCase):
    """A bare 'public' remote, a clone with main pushed, and a stub scanner."""

    with_scanner = True

    def setUp(self):
        self.td = testtmp.TemporaryDirectory('prepush')
        self.addCleanup(self.td.cleanup)
        root = Path(self.td.name)
        self.root = root
        self.work = root / 'work'
        self.bare = root / 'remote.git'
        self.pogo_home = root / 'pogohome'
        self.home = root / 'home'
        self.log = root / 'scan.log'
        self.setup_err = root / 'setup-error'
        for d in (self.work, self.home, self.pogo_home / 'bin'):
            d.mkdir(parents=True)
        if self.with_scanner:
            scanner = self.pogo_home / 'bin' / 'public-mirror-scan'
            scanner.write_text(STUB_SCANNER)
            scanner.chmod(0o755)
        self.git(root, 'init', '-q', '--bare', '-b', 'main', str(self.bare))
        self.git(self.work, 'init', '-q', '-b', 'main')
        self.git(self.work, 'remote', 'add', 'origin', str(self.bare))
        self.commit('README', 'hello\n', 'initial')
        # Seed the remote past the hook so every case starts from a known
        # remote main with refs/remotes/origin/main present.
        self.git(self.work, 'push', '-q', '--no-verify', 'origin', 'main')

    def env(self):
        return {
            'PATH': os.environ.get('PATH', '/usr/bin:/bin'),
            'HOME': str(self.home),
            'POGO_HOME': str(self.pogo_home),
            'STUB_LOG': str(self.log),
            'STUB_SETUP_ERROR': str(self.setup_err),
            'GIT_CONFIG_NOSYSTEM': '1',
            'GIT_CONFIG_GLOBAL': os.devnull,
            'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@example.invalid',
            'GIT_COMMITTER_NAME': 't', 'GIT_COMMITTER_EMAIL': 't@example.invalid',
            'TMPDIR': os.environ.get('TMPDIR', '/tmp'),
        }

    def run_git(self, cwd, *args):
        p = subprocess.run(['git', *args], cwd=cwd, env=self.env(),
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, timeout=60)
        return p.returncode, p.stdout

    def git(self, cwd, *args):
        rc, out = self.run_git(cwd, *args)
        if rc != 0:
            self.fail(f'git {" ".join(args)} exited {rc}:\n{out}')
        return out.strip()

    def commit(self, name, content, msg):
        (self.work / name).write_text(content)
        self.git(self.work, 'add', name)
        self.git(self.work, 'commit', '-q', '-m', msg)
        return self.git(self.work, 'rev-parse', 'HEAD')

    def push(self, *args, remote='origin'):
        return self.run_git(self.work, '-c', f'core.hooksPath={HOOKS}',
                            'push', remote, *args)

    def remote_has(self, ref):
        rc, _ = self.run_git(self.bare, 'rev-parse', '--verify', '--quiet', ref)
        return rc == 0

    def scan_log(self):
        return self.log.read_text() if self.log.exists() else ''


class TestRefuses(PrePushCase):

    def test_fixture_cannot_reach_the_real_scanner(self):
        # Isolation control: both places the hook looks are inside the fixture.
        env = self.env()
        self.assertTrue(env['HOME'].startswith(str(self.root)))
        self.assertTrue(env['POGO_HOME'].startswith(str(self.root)))

    def test_hook_is_tracked_and_executable(self):
        hook = HOOKS / 'pre-push'
        self.assertTrue(os.access(hook, os.X_OK), f'{hook} is not executable')

    def test_refuses_a_flagged_commit_message(self):
        # THE positive control: a flagged commit never reaches the remote.
        self.git(self.work, 'checkout', '-q', '-b', 'feature')
        self.commit('a.txt', 'clean\n', 'add a ' + TOKEN)
        rc, out = self.push('feature')
        self.assertNotEqual(rc, 0, f'flagged push succeeded:\n{out}')
        self.assertIn('REFUSING', out)
        self.assertFalse(self.remote_has('refs/heads/feature'),
                         'remote received the refused branch')

    def test_refuses_a_flagged_added_line(self):
        self.git(self.work, 'checkout', '-q', '-b', 'feature')
        self.commit('a.txt', 'x ' + TOKEN + ' y\n', 'add a')
        rc, out = self.push('feature')
        self.assertNotEqual(rc, 0, f'flagged push succeeded:\n{out}')
        self.assertFalse(self.remote_has('refs/heads/feature'))

    def test_clean_push_passes_and_scanned_the_new_branch(self):
        base = self.git(self.work, 'rev-parse', 'origin/main')
        self.git(self.work, 'checkout', '-q', '-b', 'feature')
        head = self.commit('a.txt', 'clean\n', 'add a')
        rc, out = self.push('feature')
        self.assertEqual(rc, 0, f'clean push refused:\n{out}')
        self.assertTrue(self.remote_has('refs/heads/feature'))
        # The log proves the hook reached the scanner, so the pass is a scan
        # that came back clean and not a hook that never ran.
        self.assertEqual(self.scan_log().strip(), f'{base} {head}')

    def test_update_scans_only_the_new_commits(self):
        self.git(self.work, 'checkout', '-q', '-b', 'feature')
        old = self.commit('a.txt', 'clean\n', 'old ' + TOKEN)
        self.git(self.work, 'push', '-q', '--no-verify', 'origin', 'feature')
        head = self.commit('b.txt', 'clean\n', 'new clean')
        rc, out = self.push('feature')
        self.assertEqual(rc, 0, f'update with clean new commits refused:\n{out}')
        self.assertEqual(self.scan_log().strip(), f'{old} {head}')

    def test_falls_back_to_home_dot_pogo(self):
        bin_ = self.home / '.pogo' / 'bin'
        bin_.mkdir(parents=True)
        (self.pogo_home / 'bin' / 'public-mirror-scan').rename(
            bin_ / 'public-mirror-scan')
        self.git(self.work, 'checkout', '-q', '-b', 'feature')
        self.commit('a.txt', 'clean\n', 'add a ' + TOKEN)
        rc, out = self.push('feature')
        self.assertNotEqual(rc, 0, f'push succeeded; want refused via $HOME/.pogo/bin:\n{out}')

    def test_scanner_setup_error_refuses(self):
        self.setup_err.write_text('')
        self.git(self.work, 'checkout', '-q', '-b', 'feature')
        self.commit('a.txt', 'clean\n', 'add a')
        rc, out = self.push('feature')
        self.assertNotEqual(rc, 0, f'push passed despite a setup error:\n{out}')

    def test_no_base_refuses(self):
        other = self.root / 'other.git'
        self.git(self.work, 'init', '-q', '--bare', str(other))
        self.git(self.work, 'remote', 'add', 'other', str(other))
        rc, out = self.push('main', remote='other')
        self.assertNotEqual(rc, 0, f'push with no base succeeded:\n{out}')
        self.assertIn('cannot find a base', out)

    def test_deletion_passes(self):
        self.git(self.work, 'checkout', '-q', '-b', 'feature')
        self.commit('a.txt', 'clean\n', 'old ' + TOKEN)
        self.git(self.work, 'push', '-q', '--no-verify', 'origin', 'feature')
        rc, out = self.push(':feature')
        self.assertEqual(rc, 0, f'deletion refused:\n{out}')
        self.assertFalse(self.remote_has('refs/heads/feature'))


class TestNoScanner(PrePushCase):
    with_scanner = False

    def test_absent_scanner_is_a_silent_no_op(self):
        # Another machine or a collaborator's clone: the hook stays out of the
        # way, even of a push the scanner would refuse.
        self.git(self.work, 'checkout', '-q', '-b', 'feature')
        self.commit('a.txt', 'clean\n', 'add a ' + TOKEN)
        rc, out = self.push('feature')
        self.assertEqual(rc, 0, f'push refused with no scanner:\n{out}')
        self.assertNotIn('pre-push', out)
        self.assertTrue(self.remote_has('refs/heads/feature'))


if __name__ == '__main__':
    unittest.main()
