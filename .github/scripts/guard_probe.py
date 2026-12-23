# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
# Part of the Robbo Open edX distribution. See NOTICE at repository root.
"""Inject an incorrect success response only for the activation denial in the probe process."""
import os
from pathlib import Path
from unittest.mock import patch

import pytest


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item):
    from openedx.core.djangoapps.enrollments import views

    original = views.Response
    changed = []

    def respond(*args, **kwargs):
        response = original(*args, **kwargs)
        if response.status_code == 403 and response.data == {'message': views.activation_required_message()}:
            response.status_code = 200
            changed.append(response)
        return response

    check = item.cls.assert_enrollment_status

    def observe(instance, *args, **kwargs):
        try:
            return check(instance, *args, **kwargs)
        except AssertionError as error:
            tb = error.__traceback__
            while tb:
                frame = tb.tb_frame
                if (frame.f_code.co_name == 'assert_enrollment_status'
                        and frame.f_locals.get('expected_status') == 403
                        and len(changed) == 1 and frame.f_locals.get('response') is changed[0]):
                    (Path(os.environ['ROBBO_PROBE_DIR']) / 'detected').touch()
                tb = tb.tb_next
            raise

    with patch.object(views, 'Response', respond), patch.object(item.cls, 'assert_enrollment_status', observe):
        yield
