# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution. See NOTICE at repository root.

"""Reconcile local invitations with LMS state under a per-run transaction lock."""

import hashlib
import json
from collections import defaultdict
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.serializers.json import DjangoJSONEncoder
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone

from common.djangoapps.student.models import CourseAccessRole, CourseEnrollment
from openedx.core.djangoapps.course_groups.models import CohortMembership

from .models import Change, Invitation
from .results import results_by_user


def _users(emails):
    by_email = defaultdict(list)
    users = get_user_model().objects.annotate(normalized=Lower('email')).filter(normalized__in=emails)
    for user in users:
        by_email[user.normalized].append(user)
    return by_email


def _review_reason(invite, matches, staff, enrollment, group, now):
    """A missing record is never enough to infer withdrawal."""
    if len(matches) > 1 or (invite.learner_id and (not matches or invite.learner_id != matches[0].pk)):
        return Invitation.Reason.EMAIL
    if matches and (matches[0].is_staff or matches[0].is_superuser or matches[0].pk in staff):
        return Invitation.Reason.STAFF
    if not matches or not matches[0].is_active or not enrollment:
        if invite.learner_id or now >= invite.invited_at + timedelta(hours=24):
            return Invitation.Reason.WAIT
        return ''
    if enrollment.is_active and group != (invite.group_id, invite.group):
        return Invitation.Reason.GROUP
    if not invite.learner_id:
        if not enrollment.is_active and group != (invite.group_id, invite.group):
            return Invitation.Reason.GROUP
        if not invite.allow_existing and (not enrollment.created or enrollment.created < invite.registered_at):
            return Invitation.Reason.EARLY
    return ''


def _transition(invite, active, when, events):
    if invite.is_active == active or (invite.is_active is None and not active):
        return
    invite.is_active = active
    invite.fingerprint = ''
    if active:
        invite.enrolled_at = when
    events.append(Change(
        invitation=invite, occurred_at=when,
        status=Change.Kind.ENROLLED if active else Change.Kind.WITHDRAWN,
    ))


def _apply_history(invite, enrollment, history, now, events):
    # Replaying active flags (not just the latest enrollment) preserves transitions
    # such as enrolled -> withdrawn -> enrolled between two hourly polls.
    for entry in history:
        if invite.history_at and entry.history_date <= invite.history_at:
            continue
        if entry.history_date < invite.registered_at:
            continue
        invite.history_at = entry.history_date
        if entry.history_type != '-':
            _transition(invite, entry.is_active, entry.history_date, events)
    # Some LMS paths update the current row directly without a history entry.
    first = invite.is_active is None
    when = enrollment.created if first and enrollment.created else now
    _transition(invite, enrollment.is_active, when, events)


def _state(invite):
    return (invite.learner_id, invite.is_active, invite.enrolled_at, invite.history_at,
            invite.fingerprint, invite.review, invite.notified_at)


def reconcile(run, course, *, invitation_id=None):
    """Return eligible invitations with current results. The caller locks the run first."""
    now = timezone.now()
    records = Invitation.objects.filter(run=run)
    if invitation_id is not None:
        records = records.filter(pk=invitation_id)
    invitations = list(records.order_by('pk'))
    before = {item.pk: _state(item) for item in invitations}
    users = _users([item.email for item in invitations])
    ids = {u.pk for matches in users.values() for u in matches}
    bindings = dict(Invitation.objects.filter(run=run, learner_id__in=ids).values_list('learner_id', 'pk'))
    roles = CourseAccessRole.objects.filter(user_id__in=ids).filter(Q(course_id=course.id) | Q(org=course.org))
    staff = {uid for uid, key in roles.values_list('user_id', 'course_id') if not key or key == course.id}
    enrollments = {
        row.user_id: row for row in CourseEnrollment.objects.filter(course_id=course.id, user_id__in=ids)
    }
    groups = {
        uid: (gid, name) for uid, gid, name in CohortMembership.objects.filter(
            course_id=course.id, user_id__in=ids, course_user_group__course_id=course.id,
        ).values_list('user_id', 'course_user_group_id', 'course_user_group__name')
    }

    eligible = []
    for item in invitations:
        matches = users[item.email]
        uid = matches[0].pk if len(matches) == 1 else None
        enrollment = enrollments.get(uid)
        reason = _review_reason(item, matches, staff, enrollment, groups.get(uid), now)
        if uid in bindings and bindings[uid] != item.pk:
            reason = Invitation.Reason.EMAIL
        if item.review != reason:
            item.review = reason
            item.notified_at = None
        if reason or not enrollment or not matches[0].is_active:
            continue
        item.learner = matches[0]
        eligible.append(item)

    if eligible:
        start = min(item.history_at or item.registered_at for item in eligible)
        history = defaultdict(list)
        for entry in CourseEnrollment.history.filter(
            course_id=course.id, user_id__in=[i.learner_id for i in eligible], history_date__gte=start,
        ).order_by('history_date', 'history_id'):
            history[entry.user_id].append(entry)
        events = []
        for item in eligible:
            _apply_history(item, enrollments[item.learner_id], history[item.learner_id], now, events)

        results = results_by_user(run, course, [i.learner_id for i in eligible if i.is_active])
        for item in eligible:
            if not item.is_active:
                continue
            data = results[item.learner_id]
            digest = hashlib.sha256(json.dumps(data, cls=DjangoJSONEncoder, sort_keys=True).encode()).hexdigest()
            if item.fingerprint and digest != item.fingerprint:
                events.append(Change(invitation=item, status=Change.Kind.UPDATED, occurred_at=now))
            item.fingerprint = digest
        Change.objects.bulk_create(sorted(events, key=lambda event: event.occurred_at))
    else:
        results = {}

    dirty = [i for i in invitations if before[i.pk] != _state(i)]
    if dirty:
        Invitation.objects.bulk_update(dirty, [
            'learner', 'is_active', 'enrolled_at', 'history_at', 'fingerprint', 'review', 'notified_at',
        ])
    return eligible, results
