# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
# Part of the Robbo Open edX distribution. See NOTICE at repository root.

"""Report every tracked XSS finding and fail on additions relative to a Git commit."""
import os
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

from scripts.xsslint_config import LINTERS


def findings(path):
    """Match by rule and source, ignoring line shifts and retaining duplicate occurrences."""
    directory, name = os.path.split(os.path.join('.', path))
    for linter in LINTERS:
        results = linter.process_file(directory, name)
        for violation in results.violations:
            if not violation.is_disabled:
                key = (violation.rule.rule_id, tuple(getattr(violation, 'lines', ())))
                yield key, getattr(violation, 'start_line', 1)


def git(*args):
    """Fail closed if the comparison commit or its contents are unavailable."""
    return subprocess.check_output(['git', *args])


def check(revision):
    """Lint both versions with the current rules, without executing code from the base."""
    base = git('rev-parse', '--verify', '--end-of-options', revision + '^{tree}').decode().strip()
    previous_paths = set(git('ls-tree', '-r', '-z', '--name-only', base).split(b'\0'))
    total = added = 0
    with tempfile.TemporaryDirectory() as temp:
        for raw in git('ls-files', '-z').split(b'\0'):
            path = Path(os.fsdecode(raw))
            if path.is_symlink() or not path.is_file():
                continue
            current = list(findings(path))
            if not current:
                continue
            old = Counter()
            if raw in previous_paths:
                # Preserve the directory structure because template detection depends on it.
                target = Path(temp, path)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(git('cat-file', 'blob', f'{base}:{path}'))
                old.update(key for key, _ in findings(target))
            for key, line in current:
                total += 1
                new = old[key] == 0
                if new:
                    added += 1
                else:
                    old[key] -= 1
                print(f'{"NEW" if new else "existing"} {path}:{line} {key[0]}')
    print(f'XSS findings: {total} total, {added} new')
    return added


if __name__ == '__main__':
    sys.exit(bool(check(sys.argv[1])))
