# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
# Part of the Robbo Open edX distribution. See NOTICE at repository root.

"""Regression tests for translated catalog copy when there is no course description."""
from types import SimpleNamespace
from unittest.mock import patch

from django.utils.translation import override

from lms.djangoapps.courseware import robbo_catalog


def test_catalog_stubs_have_copy():
    """Each upcoming course needs a title and a description."""
    stubs = robbo_catalog.get_robbo_catalog_stubs()
    assert stubs
    assert all(stub['title'] and stub['description'] for stub in stubs)


def test_featured_course_without_description():
    """Fall back to the catalog copy when the course overview is empty."""
    course = SimpleNamespace(id='course-v1:Org+Course+Run', display_name_with_default='Course')
    with override('en'), patch.object(robbo_catalog, 'get_course_excerpt_from_overview', return_value=''), \
            patch('openedx.features.course_experience.course_home_url', return_value='/course/'):
        featured = robbo_catalog.build_robbo_catalog_featured(None, [course])
    assert featured['description'].startswith('Hands-on course on Russian microcontrollers')
