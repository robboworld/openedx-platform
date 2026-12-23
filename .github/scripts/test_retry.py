# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
# Part of the Robbo Open edX distribution. See NOTICE at repository root.
"""Exercise the actual retry loop without contacting package registries."""
import importlib.util
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('retry', Path(__file__).parents[1] / 'actions/npm-ci/retry.py')
retry = importlib.util.module_from_spec(spec)
spec.loader.exec_module(retry)


class RetryTest(unittest.TestCase):
    def simulate(self, messages, delays, command='npm ci'):
        results = [subprocess.CompletedProcess([], int(bool(msg)), msg) for msg in messages]
        with patch.object(retry.subprocess, 'run', side_effect=results) as run, \
                patch.object(retry.time, 'sleep') as sleep, patch('builtins.print'):
            self.assertEqual(retry.run(command.split()), results[-1].returncode)
            self.assertEqual(run.call_count, len(results))
            self.assertEqual([call.args[0] for call in sleep.call_args_list], delays)

    def test_temporary(self):
        self.simulate(['ETIMEDOUT', 'HTTP 429\nRetry-After: 8', ''], [2, 8])
        self.simulate(['503 Service Unavailable', ''], [2], 'docker pull mongo')
        self.simulate(['HTTP 502'] * 3, [2, 4], 'pip install test')

    def test_apt_deadline(self):
        results = [subprocess.CompletedProcess([], code, '') for code in (124, 0)]
        with patch.object(retry.subprocess, 'run', side_effect=results) as run, \
                patch.object(retry.time, 'sleep') as sleep, patch('builtins.print'):
            self.assertEqual(retry.run([*retry.APT_FETCH, 'update']), 0)
            self.assertEqual(run.call_count, 2)
            sleep.assert_called_once_with(2)

    def test_non_retryable(self):
        for error in ('HTTP 401', '403 Forbidden', 'EINTEGRITY', 'Hash Sum mismatch',
                      'HTTP 429\nRetry-After: 3600', '404 Not Found', 'invalid signature'):
            self.simulate(['ETIMEDOUT\n' + error], [])
        for cmd in ('npm test', 'make validate', 'python -m pytest', 'npm run lint'):
            self.simulate(['HTTP 503'], [], cmd)


if __name__ == '__main__':
    unittest.main()
