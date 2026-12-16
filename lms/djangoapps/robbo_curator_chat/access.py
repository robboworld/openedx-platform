# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution (curator chat). See NOTICE at repository root.
"""
Who is who in the curator chat.

- Learner: an active enrollment in the course. Writes only in their own conversation.
- Curator: a member of the course team chosen in «Кураторы курса»; if nobody is chosen (or nobody of
  the chosen is still in the team), the whole team. Curators get the notifications and answer.
- Platform staff and superusers read and answer every conversation, but get no notifications unless
  they are curators.
- The list of curators is edited by the course admin (instructor role), platform staff and superusers.
"""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.utils import timezone

from common.djangoapps.student.models import CourseAccessRole, CourseEnrollment
from common.djangoapps.student.roles import CourseInstructorRole
from openedx.core.djangoapps.notifications.utils import ROBBO_COURSE_TEAM_ROLES

from .models import CourseCurator, CuratorChatSwitch

User = get_user_model()


def _platform_admin(user):
    return bool(user and user.is_authenticated and (user.is_staff or user.is_superuser))


def team_ids(course_key):
    """Active members of the course team: the only people who can be curators."""
    return set(CourseAccessRole.objects.filter(
        course_id=course_key, role__in=ROBBO_COURSE_TEAM_ROLES, user__is_active=True,
    ).values_list('user_id', flat=True))


def chosen_ids(course_key):
    return set(CourseCurator.objects.filter(course_key=course_key).values_list('user_id', flat=True))


def curator_ids(course_key):
    """Who gets the questions: the chosen curators still in the team, otherwise the whole team."""
    team = team_ids(course_key)
    chosen = chosen_ids(course_key) & team
    return chosen or team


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


def set_curators(course_key, user_ids, by_user):
    """Replaces the chosen curators; ids outside the course team are ignored. Returns the chosen ids."""
    wanted = set(user_ids) & team_ids(course_key)
    current = chosen_ids(course_key)
    CourseCurator.objects.filter(course_key=course_key, user_id__in=current - wanted).delete()
    CourseCurator.objects.bulk_create([
        CourseCurator(course_key=course_key, user_id=user_id, added_by=by_user)
        for user_id in sorted(wanted - current)
    ], ignore_conflicts=True)
    return wanted


def team_members(course_key):
    """The course team for the «Кураторы курса» form: users with their roles, sorted by name."""
    roles = {}
    for user_id, role in CourseAccessRole.objects.filter(
        course_id=course_key, role__in=ROBBO_COURSE_TEAM_ROLES, user__is_active=True,
    ).values_list('user_id', 'role'):
        roles.setdefault(user_id, set()).add(role)
    users = User.objects.filter(id__in=roles).select_related('profile')
    members = [{'user': user, 'roles': roles[user.id]} for user in users]
    return sorted(members, key=lambda member: display_name(member['user']).lower())


def display_name(user):
    if user is None:
        return ''
    return (getattr(getattr(user, 'profile', None), 'name', '') or '').strip() or user.username
