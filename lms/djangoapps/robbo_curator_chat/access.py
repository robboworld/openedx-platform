# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution (curator chat). See NOTICE at repository root.
"""
Who is who in the curator chat.

- Learner: an active enrollment in the course. Writes only in their own conversation.
- Curators: selected team members and platform admins who selected themselves. If no selection
  remains valid, the whole course team gets the questions.
- Platform staff and superusers read and answer every conversation, but get no notifications unless
  they are curators.
- The list of curators is edited by the course admin (instructor role), platform staff and superusers.
"""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from common.djangoapps.student.models import CourseAccessRole, CourseEnrollment
from common.djangoapps.student.roles import CourseInstructorRole
from openedx.core.djangoapps.notifications.utils import ROBBO_COURSE_TEAM_ROLES

from .models import CourseCurator, CuratorChatSwitch

User = get_user_model()


def _platform_admin(user):
    return bool(user and user.is_authenticated and (user.is_staff or user.is_superuser))


def team_ids(course_key):
    """Active members of the course team, the default recipients."""
    return set(CourseAccessRole.objects.filter(
        course_id=course_key, role__in=ROBBO_COURSE_TEAM_ROLES, user__is_active=True,
    ).values_list('user_id', flat=True))


def chosen_ids(course_key, team=None):
    """Outside the team only active platform admins who chose themselves remain eligible."""
    if team is None:
        team = team_ids(course_key)
    self_assigned = Q(user_id=F('added_by_id'), user__is_active=True) & (
        Q(user__is_staff=True) | Q(user__is_superuser=True)
    )
    return set(CourseCurator.objects.filter(
        Q(user_id__in=team) | self_assigned, course_key=course_key,
    ).values_list('user_id', flat=True))


def curator_ids(course_key):
    """Who gets the questions: the eligible selection, otherwise the whole team."""
    team = team_ids(course_key)
    return chosen_ids(course_key, team) or team


def is_team_or_staff(user, course_key):
    """Any role in the course (team, beta tester…), platform staff or superuser: not an ordinary learner."""
    if _platform_admin(user):
        return True
    return CourseAccessRole.objects.filter(user=user, course_id=course_key).exists()


def is_curator(user, course_key):
    """Reads and answers the conversations of the course."""
    if _platform_admin(user):
        return True
    return bool(user and user.is_authenticated and user.id in curator_ids(course_key))


def can_manage(user, course_key):
    """Edits the list of curators."""
    if _platform_admin(user):
        return True
    return bool(user and user.is_authenticated and CourseInstructorRole(course_key).has_user(user))


def is_enabled(course_key):
    """«Вопрос куратору» is on in the course (CuratorChatSwitch, otherwise the site default)."""
    enabled = CuratorChatSwitch.objects.filter(course_key=course_key).values_list('enabled', flat=True).first()
    if enabled is None:
        return bool(getattr(settings, 'ROBBO_CURATOR_CHAT_DEFAULT_ENABLED', False))
    return enabled


def set_enabled(course_key, enabled, by_user):
    CuratorChatSwitch.objects.update_or_create(course_key=course_key, defaults={
        'enabled': bool(enabled), 'changed_by': by_user, 'changed': timezone.now(),
    })


def can_ask(user, course_key):
    """Writes to the curators: enrolled, and the chat is on in the course."""
    return bool(
        user and user.is_authenticated and is_enabled(course_key)
        and CourseEnrollment.is_enrolled(user, course_key)
    )


def _candidate_ids(team, chosen, viewer):
    """Managers can keep or remove existing curators. Only the viewer can opt in outside the team."""
    candidates = team | chosen
    if _platform_admin(viewer) and viewer.is_active:
        candidates.add(viewer.id)
    return candidates


@transaction.atomic
def set_curators(course_key, user_ids, by_user):
    """Apply the same choices as the dashboard, discarding obsolete assignments."""
    team = team_ids(course_key)
    current = chosen_ids(course_key, team)
    wanted = set(user_ids) & _candidate_ids(team, current, by_user)
    CourseCurator.objects.filter(course_key=course_key).exclude(user_id__in=current & wanted).delete()
    CourseCurator.objects.bulk_create([
        CourseCurator(course_key=course_key, user_id=user_id, added_by=by_user)
        for user_id in sorted(wanted - current)
    ], ignore_conflicts=True)
    return wanted


def curator_candidates(course_key, viewer):
    """The «Кураторы курса» form: candidates with their roles, sorted by name."""
    roles = {}
    for user_id, role in CourseAccessRole.objects.filter(
        course_id=course_key, role__in=ROBBO_COURSE_TEAM_ROLES, user__is_active=True,
    ).values_list('user_id', 'role'):
        roles.setdefault(user_id, set()).add(role)
    team = set(roles)
    chosen = chosen_ids(course_key, team)
    candidates = _candidate_ids(team, chosen, viewer)
    users = User.objects.filter(id__in=candidates).select_related('profile')
    members = [{
        'user': user, 'roles': roles.get(user.id, set()), 'checked': user.id in chosen,
    } for user in users]
    return sorted(members, key=lambda member: display_name(member['user']).lower())


def display_name(user):
    if user is None:
        return ''
    return (getattr(getattr(user, 'profile', None), 'name', '') or '').strip() or user.username
