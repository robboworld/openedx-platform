# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
# Part of the Robbo Open edX distribution. See NOTICE at repository root.
"""Course-wide active reports, excluding historical flags and team discussions."""
import logging

from django.contrib.contenttypes.models import ContentType
from django.db import DatabaseError
from django.db.models import Q
from forum.backend import is_mysql_backend_enabled
from forum.backends.mongodb import Contents
from forum.backends.mysql.models import AbuseFlagger, Comment, CommentThread
from pymongo.errors import PyMongoError

from openedx.core.djangoapps.django_comment_common.models import (
    FORUM_ROLE_ADMINISTRATOR, FORUM_ROLE_MODERATOR, Role,
)

log = logging.getLogger(__name__)


def pending_reports(user, course_key):
    """Return None when the viewer should not receive a course-wide count."""
    if not user.is_authenticated or not user.is_active:
        return None
    if not (user.is_staff or user.is_superuser or Role.objects.filter(
        course_id=course_key, users=user, name__in=(FORUM_ROLE_ADMINISTRATOR, FORUM_ROLE_MODERATOR)
    ).exists()):
        return None
    course_id = str(course_key)
    try:
        if not is_mysql_backend_enabled(course_id):
            rows = Contents().aggregate([
                {"$match": {"course_id": course_id, "context": "course", "abuse_flaggers.0": {"$exists": True}}},
                {"$group": {"_id": None, "total": {"$sum": {"$size": "$abuse_flaggers"}}}},
            ])
            return next(iter(rows), {"total": 0})["total"]
        threads = CommentThread.objects.filter(course_id=course_id, context="course")
        comments = Comment.objects.filter(comment_thread__in=threads)
        return AbuseFlagger.objects.filter(
            Q(content_type=ContentType.objects.get_for_model(CommentThread), content_object_id__in=threads)
            | Q(content_type=ContentType.objects.get_for_model(Comment), content_object_id__in=comments)
        ).count()
    except (DatabaseError, PyMongoError):
        log.warning("Unable to count discussion reports", exc_info=True)
        return None
