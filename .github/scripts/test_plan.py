# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
# Part of the Robbo Open edX distribution. See NOTICE at repository root.
"""Run from platform root with python3 .github/scripts/test_plan.py."""
import runpy
import unittest


class ScopeTests(unittest.TestCase):
    def test_examples(self):
        scope = runpy.run_path('.github/scripts/plan-unit.py')['scope']
        for expected, paths in [
            ('docs', ['docs/setup.md']),
            ('robbo', ['lms/djangoapps/robbo_groups/views.py']),
            ('assets', ['cms/static/js/example.js']),
            ('full', []),
            ('full', ['requirements/edx/base.txt']),
            ('full', ['common/djangoapps/student/models.py']),
            ('full', ['docs/setup.md', 'setup.py']),
            ('full', ['.github/workflows/unit-tests.yml']),
        ]:
            with self.subTest(paths=paths):
                self.assertEqual(scope(paths), expected)


if __name__ == '__main__':
    unittest.main()
