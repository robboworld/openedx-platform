# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution (course history). See NOTICE at repository root.
"""
Writing to the course history.

An author saves a block several times in a few minutes, and each save is a request of its own:
repeats of a mergeable action (same course, person, action, object and target) within
``MERGE_WINDOW`` add to ``count`` of the last row and merge its details (first old value, last new
one). Staff actions in the LMS are not merged: every enrollment or grade change is its own line.

The history must never break the action it records: every failure here is logged and swallowed.
"""

import logging
from dataclasses import dataclass, field
from datetime import timedelta

from django.db import DatabaseError
from django.db.models import F
from django.utils import timezone

from .models import CourseAction

log = logging.getLogger(__name__)

MERGE_WINDOW = timedelta(minutes=10)

_LIMITS = {'action': 64, 'label': 255, 'object_key': 255, 'object_label': 255}


@dataclass
class Entry:
    """One line for the history, as the action catalog (actions.py) describes a request."""

    course_key: object
    category: str
    action: str
    label: str
    object_key: str = ''
    object_label: str = ''
    target_user: object = None
    details: dict = field(default_factory=dict)
    merge: bool = False


def merge_details(old, new):
    """
    Details of a merged row: ``changes`` keep the first old value and the last new one per field,
    lists are joined without repeats, other keys take the newest value.
    """
    merged = dict(old or {})
    for key, value in (new or {}).items():
        if key == 'changes' and isinstance(value, list):
            by_name = {change.get('name'): dict(change) for change in merged.get('changes', [])}
            for change in value:
                name = change.get('name')
                if name in by_name:
                    by_name[name].update({k: v for k, v in change.items() if k != 'old'})
                else:
                    by_name[name] = dict(change)
            merged['changes'] = list(by_name.values())
        elif isinstance(value, list) and isinstance(merged.get(key), list):
            merged[key] = merged[key] + [item for item in value if item not in merged[key]]
        else:
            merged[key] = value
    return merged


def record(entry, *, user, source):
    """Write ``entry`` done by ``user`` in ``source`` (cms or lms). Returns the row, or ``None`` on failure."""
    now = timezone.now()
    fields = {
        name: (getattr(entry, name) or '')[:limit] for name, limit in _LIMITS.items()
    }
    try:
        if entry.merge:
            same = CourseAction.objects.filter(
                course_key=entry.course_key, user=user, source=source, action=fields['action'],
                object_key=fields['object_key'], target_user=entry.target_user,
                updated__gte=now - MERGE_WINDOW,
            ).order_by('-updated').first()
            if same is not None:
                CourseAction.objects.filter(pk=same.pk).update(
                    count=F('count') + 1, updated=now,
                    details=merge_details(same.details, entry.details),
                    object_label=fields['object_label'] or same.object_label,
                )
                return same
        return CourseAction.objects.create(
            course_key=entry.course_key, created=now, updated=now, user=user, source=source,
            category=entry.category, target_user=entry.target_user, details=entry.details or {}, **fields,
        )
    except DatabaseError:
        log.exception('robbo_course_history: could not write %s on %s', entry.action, entry.course_key)
        return None
