# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
# Part of the Robbo Open edX distribution. See NOTICE at repository root.
"""Viewer-specific additions to public forum activity statistics."""
from django.contrib.auth import get_user_model
from django.db.models import Count, Q
from forum.backend import is_mysql_backend_enabled
from forum.backends.mongodb import Contents
from forum.backends.mysql.models import Comment, CommentThread


def _anonymous_counts(course_id, author_ids):
    """Count once per contribution, including nested replies."""
    if is_mysql_backend_enabled(course_id):
        private = Q(anonymous=True) | Q(anonymous_to_peers=True)
        threads = CommentThread.objects.filter(course_id=course_id, context="course")
        for row in threads.filter(private, author_id__in=author_ids).values("author_id").annotate(total=Count("pk")):
            yield row["author_id"], "threads", row["total"]
        comments = Comment.objects.filter(private, author_id__in=author_ids, comment_thread__in=threads)
        for row in comments.values("author_id").annotate(
            responses=Count("pk", filter=Q(parent__isnull=True)),
            replies=Count("parent"),
        ):
            for field in ("responses", "replies"):
                yield row["author_id"], field, row[field]
        return

    for row in Contents().aggregate([
        {"$match": {
            "course_id": course_id, "context": "course",
            "author_id": {"$in": [str(pk) for pk in author_ids]},
            "$or": [{"anonymous": True}, {"anonymous_to_peers": True}],
        }},
        {"$group": {
            "_id": {"author": "$author_id", "type": "$_type",
                    "reply": {"$ne": [{"$ifNull": ["$parent_id", None]}, None]}},
            "total": {"$sum": 1},
        }},
    ]):
        key = row["_id"]
        field = "threads" if key["type"] == "CommentThread" else ("replies" if key["reply"] else "responses")
        yield int(key["author"]), field, row["total"]


def visible_activity(rows, viewer, course_key):
    """Keep shared statistics, pagination and public ordering free of private activity."""
    if not viewer.is_active or not rows:
        return rows
    result = [dict(row) for row in rows]
    by_name = {row["username"]: row for row in result}
    if viewer.is_staff or viewer.is_superuser:
        authors = dict(get_user_model().objects.filter(username__in=by_name).values_list("pk", "username"))
    elif viewer.username in by_name:
        authors = {viewer.pk: viewer.username}
    else:
        return rows
    if authors:
        for pk, field, count in _anonymous_counts(str(course_key), list(authors)):
            row = by_name[authors[pk]]
            row[field] = (row[field] or 0) + count
    return result
