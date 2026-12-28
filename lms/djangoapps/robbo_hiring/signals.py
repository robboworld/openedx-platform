# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution. See NOTICE at repository root.

"""Remember a verified match even if cohort membership disappears before the first poll."""

from functools import partial

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models.functions import Lower
from rest_framework.exceptions import NotFound

from .models import ORG, HiringCourse, Invitation
from .registry import working_course
from .sync import reconcile


def capture_assignment(sender, instance, raw, using, **kwargs):
    if raw or getattr(instance.course_id, 'org', None) != ORG:
        return
    # Group assignment is part of the learner's transaction. An unavailable
    # HR register must never roll back enrollment or block access to the course.
    transaction.on_commit(
        partial(_bind, instance.course_id, instance.course_user_group_id, instance.user_id),
        using=using, robust=True,
    )


def _bind(key, group_id, user_id):
    email = get_user_model().objects.filter(pk=user_id, is_active=True).values_list(Lower('email'), flat=True)
    records = Invitation.objects.filter(
        run__course_id=key, run__kind=HiringCourse.Kind.WORKING, run__client__enabled=True,
        group_id=group_id, learner_id=None, email__in=email,
    ).select_related('run__client')
    for item in records:
        try:
            with transaction.atomic():
                run, course = working_course(item.run.client, key, lock=True)
                reconcile(run, course, invitation_id=item.pk)
        except NotFound:
            continue
