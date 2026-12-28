# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution. See NOTICE at repository root.

"""Course and invitation checks shared by HTTP and the background reconciliation command."""

from django.db.models import Q
from rest_framework.exceptions import APIException, NotFound, ValidationError

from lms.djangoapps.robbo_groups.models import GroupInvite
from openedx.core.djangoapps.content.course_overviews.models import CourseOverview
from openedx.core.djangoapps.course_groups.models import CourseUserGroup

from .models import ORG, HiringCourse, Invitation


class Conflict(APIException):
    status_code = 409


def courses(client):
    """Recheck the organization on the key and the overview, including on case-insensitive databases."""
    runs = HiringCourse.objects.filter(client=client, kind=HiringCourse.Kind.WORKING).order_by('pk')
    allowed = {run.course_id: run for run in runs if run.course_id.org == ORG}
    overviews = CourseOverview.objects.filter(id__in=allowed, org=ORG).only('id', 'org', 'display_name')
    return sorted(
        [(allowed[c.id], c) for c in overviews if c.org == ORG and c.id in allowed],
        key=lambda pair: pair[0].pk,
    )


def working_course(client, course_id, *, lock=False):
    """Lock the run before appending changes or registering invitations."""
    runs = HiringCourse.objects.filter(client=client, client__enabled=True, kind=HiringCourse.Kind.WORKING)
    if lock:
        runs = runs.select_for_update()
    run = runs.filter(course_id=course_id).first()
    if not run or run.course_id.org != ORG or str(run.course_id) != str(course_id):
        raise NotFound()
    course = CourseOverview.objects.filter(pk=run.course_id).first()
    if not course or course.org != ORG or course.id != run.course_id:
        raise NotFound()
    return run, course


def groups(course):
    return GroupInvite.objects.select_related('cohort').filter(
        cohort__course_id=course.id, cohort__group_type=CourseUserGroup.COHORT, is_active=True,
    ).order_by('pk')


def register(run, course, data):
    """The caller locks the run. No LMS account, enrollment or group is created."""
    previous = Invitation.objects.filter(run=run).filter(
        Q(candidate_id=data['candidate_id']) | Q(email=data['email'])
    ).first()
    if previous:
        if all(getattr(previous, key) == data[key] for key in ('candidate_id', 'email', 'group', 'invited_at')):
            return previous, False
        raise Conflict()
    matches = [link for link in groups(course).filter(cohort__name=data['group'])
               if link.cohort.name == data['group'] and link.cohort.course_id == course.id]
    if len(matches) != 1:
        raise ValidationError()
    return Invitation.objects.create(
        run=run, group_id=matches[0].cohort_id, group=data['group'], candidate_id=data['candidate_id'],
        email=data['email'], invited_at=data['invited_at'],
    ), True
