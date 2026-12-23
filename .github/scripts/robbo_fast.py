# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
# Part of the Robbo Open edX distribution. See NOTICE at repository root.
"""Small LMS regression suite, run from the edx-platform root with test dependencies."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from xml.etree import ElementTree

INACTIVE = 'openedx/core/djangoapps/enrollments/tests/test_views.py::EnrollmentTest::test_user_not_activated'
CASES = (
    INACTIVE,
    'openedx/core/djangoapps/enrollments/tests/test_views.py::EnrollmentTest::test_user_not_specified',
    'lms/djangoapps/robbo_paid_content/tests/test_paid_content.py::PaidContentTests::test_loading_a_paid_block',
    'lms/djangoapps/robbo_payments/tests/test_robbo_payments.py::WebhookViewTests::test_payment_succeeded_webhook_fulfills',
    'lms/djangoapps/robbo_groups/tests/test_views.py::JoinPageTests::test_signed_in_learner_confirms_with_a_button',
    'lms/djangoapps/robbo_groups/tests/test_views.py::CohortInviteApiTests::test_learner_is_refused',
    'lms/djangoapps/robbo_curator_chat/tests/test_chat.py::CuratorChatTest::test_learner_and_stranger_cannot_open_a_thread_page',
    'lms/djangoapps/robbo_curator_chat/tests/test_chat.py::CuratorChatTest::test_curators_list_only_for_admins',
    'lms/djangoapps/discussion/rest_api/tests/test_api_v2.py::GetThreadListTest::test_flagged_denied_for_student',
)
CMD = [sys.executable, '-m', 'pytest', '-p', 'no:randomly', '--ds=lms.envs.test', '-v', '--tb=short']


def verify_guard(directory):
    """Prove the test catches a simulated policy regression in a separate pytest process."""
    plugin = Path(directory) / 'ci_guard_probe.py'
    plugin.write_text(
        "from unittest.mock import patch\n"
        "def pytest_runtest_setup(item):\n"
        "    change = patch('openedx.core.djangoapps.enrollments.views.activation_required', return_value=False)\n"
        "    change.start()\n"
        "    item.addfinalizer(change.stop)\n", encoding='utf-8')
    env = dict(os.environ, PYTHONPATH=directory + os.pathsep + os.getenv('PYTHONPATH', ''))
    report = Path(directory) / 'probe.xml'
    probe = subprocess.run([*CMD, '-p', 'ci_guard_probe', f'--junitxml={report}', INACTIVE],
                           env=env, stdout=subprocess.DEVNULL, check=False)
    if probe.returncode != 1 or not report.exists():
        raise SystemExit('Activation guard probe failed to detect a regression')
    failed = ElementTree.parse(report).find('.//testcase/failure')
    if failed is None or '403' not in (failed.get('message', '') + str(failed.text)):
        raise SystemExit('Probe failed for an unexpected reason')
    print('Activation guard regression detected as expected')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--verify-guard', action='store_true')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        xml = Path(temp) / 'cases.xml'
        result = subprocess.run([*CMD, f'--junitxml={xml}', *CASES], check=False)
        cases = ElementTree.parse(xml).findall('.//testcase') if xml.exists() else []
        with open(os.getenv('GITHUB_STEP_SUMMARY', os.devnull), 'a', encoding='utf-8') as summary:
            for case in cases:
                status = 'pass' if not any(case.find(k) is not None for k in ('failure', 'error', 'skipped')) else 'blocked'
                print(f"- {status} — {case.get('name')}", file=summary)
        if result.returncode or len(cases) != len(CASES) or any(t.find('skipped') is not None for t in cases):
            raise SystemExit('ROBBO regression suite failed or incomplete')
        if args.verify_guard:
            verify_guard(temp)
