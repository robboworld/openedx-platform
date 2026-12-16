"""
«Студия» / «LMS» header pills: open the same course section on the other platform.

On a course page the pill leads to the matching place of the course on the other side
(unit ↔ unit, outline ↔ course home, schedule ↔ «О курсе», grading ↔ progress…);
a small «home» badge on the pill keeps the old way — the other platform's main page.
Off a course the pill is the old link and has no badge.

Copies of these rules in JavaScript (keep in sync):
- LMS → Studio: ``repos/mfe-overrides/frontend-app-*/src/robbo-layout/platformSwitch.js``;
- Studio → LMS: ``repos/mfe-overrides/frontend-app-authoring/src/header/robboPlatformSwitch.ts``.

Copyright (C) 2026 Robbo <https://robbo.ru>
SPDX-License-Identifier: AGPL-3.0-only
"""
import re
from urllib.parse import quote, unquote

COURSE_KEY_RE = re.compile(r'course-v1:[^/?#+]+\+[^/?#+]+\+[^/?#+]+')
BLOCK_KEY_RE = re.compile(r'block-v1:([^/?#+]+)\+([^/?#+]+)\+([^/?#+]+)\+type@[^/?#+]+\+block@[^/?#]+')

# Keys keep `:`, `+` and `@` in URLs, as Open edX writes them.
_KEY_SAFE = ':+@'


def _q(key):
    return quote(key, safe=_KEY_SAFE)


def _join(root, path):
    return f"{str(root or '').rstrip('/')}{path}"


def _query_params(query):
    """``a=1&b=2`` → ``[('a', '1'), …]``; ``+`` stays ``+`` (course keys carry it unencoded)."""
    params = []
    for part in (query or '').lstrip('?').split('&'):
        name, _, value = part.partition('=')
        if name:
            params.append((unquote(name), unquote(value)))
    return params


def course_key_of_block(block_key):
    """``block-v1:O+C+R+type@x+block@y`` → ``course-v1:O+C+R``; ``None`` for anything else."""
    match = BLOCK_KEY_RE.fullmatch(block_key or '')
    if not match:
        return None
    return 'course-v1:{}+{}+{}'.format(*match.groups())


def _course_context(path, query=''):
    """
    Course key and the blocks named in an LMS or Studio path (or its query, e.g. ORA grading
    ``?ora_location=block-v1:…``). Returns ``(course_key, [block keys in path order])`` or ``(None, [])``.
    """
    path = unquote(path or '')
    blocks = [m.group(0) for m in BLOCK_KEY_RE.finditer(path)]
    match = COURSE_KEY_RE.search(path)
    course_key = match.group(0) if match else None
    if not course_key and blocks:
        course_key = course_key_of_block(blocks[0])
    for _name, value in _query_params(query):
        if course_key:
            break
        match = COURSE_KEY_RE.search(value)
        course_key = match.group(0) if match else course_key_of_block(value)
    if course_key:
        blocks = [b for b in blocks if course_key_of_block(b) == course_key]
    return course_key, blocks


def studio_url_for_lms_path(path, query, studio_root):
    """
    Studio page for the course section open in LMS (``path`` of an LMS page or LMS MFE),
    or ``None`` when the page is not about a course.

    Studio's own (legacy) URLs: they redirect to the authoring MFE where it is on.
    """
    if not studio_root:
        return None
    course_key, blocks = _course_context(path, query)
    if not course_key:
        return None
    path = unquote(path or '')
    key = _q(course_key)
    # Learning MFE `/course/<course>/<sequence>/<unit>` and LMS `jump_to/<block>`.
    if len(blocks) >= 2:
        return _join(studio_root, f'/container/{_q(blocks[-1])}')
    if blocks:
        return _join(studio_root, f'/course/{key}?show={quote(blocks[-1], safe="")}')
    if re.search(r'/(progress|gradebook)(/|$)', path):
        return _join(studio_root, f'/settings/grading/{key}')
    if re.search(r'/(dates|about)/?$', path):
        return _join(studio_root, f'/settings/details/{key}')
    return _join(studio_root, f'/course/{key}')


def lms_url_for_studio_path(path, query, lms_root):
    """
    LMS page for the course section open in Studio (legacy Studio or the authoring MFE path),
    or ``None`` when the page is not about a course (Studio home, libraries…).
    """
    if not lms_root:
        return None
    course_key, blocks = _course_context(path, query)
    if not course_key:
        return None
    path = unquote(path or '')
    key = _q(course_key)
    show = dict(_query_params(query)).get('show', '')
    if not blocks and course_key_of_block(show) == course_key:
        blocks = [show]
    if blocks:
        return _join(lms_root, f'/courses/{key}/jump_to/{_q(blocks[-1])}')
    if re.search(r'/settings/details(/|$)', path):
        return _join(lms_root, f'/courses/{key}/about')
    if re.search(r'/settings/grading(/|$)', path):
        return _join(lms_root, f'/courses/{key}/progress')
    if re.search(r'/course_team(/|$)', path):
        return _join(lms_root, f'/courses/{key}/instructor#view-membership')
    if re.search(r'/pages-and-resources/discussion', path):
        return _join(lms_root, f'/courses/{key}/discussion/forum/')
    return _join(lms_root, f'/courses/{key}/course/')
