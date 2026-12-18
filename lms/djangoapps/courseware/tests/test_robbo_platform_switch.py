"""
Tests for the «Студия» / «LMS» header pills: the same course section on the other platform.

Copyright (C) 2026 Robbo <https://robbo.ru>
SPDX-License-Identifier: AGPL-3.0-only
"""
import pytest

from lms.djangoapps.courseware.robbo_platform_switch import (
    course_key_of_block,
    lms_url_for_studio_path,
    studio_url_for_lms_path,
)

COURSE = 'course-v1:Org+C1+2026'
SEQ = 'block-v1:Org+C1+2026+type@sequential+block@s1'
UNIT = 'block-v1:Org+C1+2026+type@vertical+block@u1'
STUDIO = 'https://studio.example.org'
LMS = 'https://lms.example.org/'


def test_course_key_of_block():
    assert course_key_of_block(UNIT) == COURSE
    assert course_key_of_block(COURSE) is None
    assert course_key_of_block('lct:Org:lib:unit:u1') is None


@pytest.mark.parametrize('path,query,expected', [
    (f'/learning/course/{COURSE}/{SEQ}/{UNIT}', '', f'/container/{UNIT}'),
    (f'/learning/course/{COURSE}/{SEQ}', '',
     f'/course/{COURSE}?show=block-v1%3AOrg%2BC1%2B2026%2Btype%40sequential%2Bblock%40s1'),
    (f'/learning/course/{COURSE}/home', '', f'/course/{COURSE}'),
    (f'/learning/course/{COURSE}/dates', '', f'/settings/details/{COURSE}'),
    (f'/learning/course/{COURSE}/progress', '', f'/settings/grading/{COURSE}'),
    (f'/courses/{COURSE}/about', '', f'/settings/details/{COURSE}'),
    (f'/courses/{COURSE}/instructor', '', f'/course/{COURSE}'),
    (f'/gradebook/{COURSE}', '', f'/settings/grading/{COURSE}'),
    (f'/discussions/{COURSE}/posts', '', f'/course/{COURSE}'),
    ('/learning/course/course-v1:Org%2BC1%2B2026/home', '', f'/course/{COURSE}'),
    ('/ora-grading/', f'ora_location={UNIT}', f'/course/{COURSE}'),
])
def test_lms_to_studio(path, query, expected):
    assert studio_url_for_lms_path(path, query, STUDIO + '/') == STUDIO + expected


@pytest.mark.parametrize('path', ['/dashboard', '/courses', '/learner-dashboard/', '/account/', '/'])
def test_lms_off_course(path):
    assert studio_url_for_lms_path(path, '', STUDIO) is None


def test_no_studio_url():
    assert studio_url_for_lms_path(f'/courses/{COURSE}/about', '', '') is None


@pytest.mark.parametrize('path,query,expected', [
    (f'/course/{COURSE}', '', f'/courses/{COURSE}/course/'),
    (f'/authoring/course/{COURSE}', f'show={SEQ}', f'/courses/{COURSE}/jump_to/{SEQ}'),
    (f'/container/{UNIT}', 'action=new', f'/courses/{COURSE}/jump_to/{UNIT}'),
    (f'/authoring/course/{COURSE}/container/{UNIT}', '', f'/courses/{COURSE}/jump_to/{UNIT}'),
    (f'/settings/details/{COURSE}', '', f'/courses/{COURSE}/about'),
    (f'/authoring/course/{COURSE}/settings/grading', '', f'/courses/{COURSE}/progress'),
    (f'/course_team/{COURSE}', '', f'/courses/{COURSE}/instructor#view-membership'),
    (f'/authoring/course/{COURSE}/pages-and-resources/discussion/settings', '',
     f'/courses/{COURSE}/discussion/forum/'),
    (f'/authoring/course/{COURSE}/settings/advanced', '', f'/courses/{COURSE}/course/'),
])
def test_studio_to_lms(path, query, expected):
    assert lms_url_for_studio_path(path, query, LMS) == LMS.rstrip('/') + expected


@pytest.mark.parametrize('path', [
    '/home', '/authoring/home', '/library/lib:Org:l1', '/authoring/library/lib:Org:l1', '/'
])
def test_studio_off_course(path):
    assert lms_url_for_studio_path(path, '', LMS) is None
