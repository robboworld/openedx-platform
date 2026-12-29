# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution. See NOTICE at repository root.

"""Batch reads of persisted LMS data. Never recalculate grades from an API request."""

from math import floor

from completion.models import BlockCompletion
from django.conf import settings
from django.db.models import Max
from django.urls import reverse

from lms.djangoapps.certificates.data import CertificateStatuses
from lms.djangoapps.certificates.models import CertificateInvalidation, GeneratedCertificate
from lms.djangoapps.certificates.utils import has_html_certificates_enabled
from lms.djangoapps.courseware.courses import get_course_blocks_completion_summary
from lms.djangoapps.courseware.models import StudentModule
from lms.djangoapps.grades.models import PersistentCourseGrade


def absolute_url(path):
    """Use the configured LMS origin, never an incoming Host header."""
    return settings.LMS_ROOT_URL.rstrip('/') + path


def completion_percent(user, course):
    """Match the learner's Progress tab, including locked units and the empty course."""
    summary = get_course_blocks_completion_summary(course.id, user)
    complete = summary['complete_count']
    if not complete:
        return 0
    total = complete + summary['incomplete_count'] + summary['locked_count']
    # CompletionDonutChart uses (complete / total * 100).toFixed(0), including 12.5 -> 13.
    return floor(complete / total * 100 + 0.5)


def _certificate(certificate, revoked, allow_links):
    if certificate is None:
        return 'not_issued', None
    if certificate.pk in revoked or certificate.status in (
        CertificateStatuses.invalidated, CertificateStatuses.unavailable, CertificateStatuses.deleted,
    ):
        return 'revoked', None
    if not certificate.is_valid():
        return ('revoked' if certificate.verify_uuid else 'not_issued'), None
    link = None
    if allow_links and certificate.verify_uuid:
        link = absolute_url(reverse(
            'certificates:render_cert_by_uuid', kwargs={'certificate_uuid': certificate.verify_uuid},
        ))
    return 'issued', link


def results_by_user(run, course, ids):
    """Return the scalar fields used by both the journal and the current member list."""
    if not ids:
        return {}
    grades = dict(PersistentCourseGrade.objects.filter(
        course_id=course.id, user_id__in=ids,
    ).values_list('user_id', 'percent_grade'))
    certificates = {
        c.user_id: c for c in GeneratedCertificate.objects.filter(
            course_id=course.id, user_id__in=ids,
        ).only('user_id', 'verify_uuid', 'status')
    }
    revoked = set(CertificateInvalidation.objects.filter(
        generated_certificate_id__in=[c.pk for c in certificates.values()], active=True,
    ).values_list('generated_certificate_id', flat=True))
    activity = dict(StudentModule.objects.filter(
        course_id=course.id, student_id__in=ids,
    ).values('student_id').annotate(last=Max('modified')).values_list('student_id', 'last'))
    completions = BlockCompletion.objects.filter(context_key=course.id, user_id__in=ids)
    for uid, changed in completions.values('user_id').annotate(last=Max('modified')).values_list('user_id', 'last'):
        if uid not in activity or activity[uid] < changed:
            activity[uid] = changed

    threshold = course.lowest_passing_grade
    allow_links = run.share_certificate_links and has_html_certificates_enabled(course)
    results = {}
    for uid in ids:
        grade = grades.get(uid)
        status, url = _certificate(certificates.get(uid), revoked, allow_links)
        results[uid] = {
            'grade_percent': None if grade is None else round(grade * 100, 2),
            'passed': None if grade is None or threshold is None else grade >= float(threshold),
            'last_activity_at': activity.get(uid),
            'certificate_status': status,
            'certificate_url': url,
        }
    return results
