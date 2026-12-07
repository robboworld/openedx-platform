# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution (course history). See NOTICE at repository root.
"""How rows of the course history read on the page and in the instructor dashboard tab."""

from .actions import BLOCK_FIELDS, short_value
from .models import CourseAction

CATEGORY_LABELS = dict(CourseAction.CATEGORIES)
SOURCE_LABELS = dict(CourseAction.SOURCES)

EMAIL_TARGETS = {'myself': 'себе', 'staff': 'команде курса', 'learners': 'всем учащимся'}


def _person(user):
    if user is None:
        return None
    profile = getattr(user, 'profile', None)
    return {'username': user.username, 'name': getattr(profile, 'name', '') or '', 'email': user.email}


def _email_target(target):
    if target in EMAIL_TARGETS:
        return EMAIL_TARGETS[target]
    kind, _, name = str(target).partition(':')
    return {'cohort': f'группе «{name}»', 'track': f'режиму «{name}»'}.get(kind, str(target))


def detail_lines(details):
    """Details of a row as short lines; logins and emails go apart (``identifiers``)."""
    details = details or {}
    lines = []
    for change in details.get('changes', []):
        label = change.get('label') or change.get('name')
        if change.get('long'):
            lines.append(f'{label}: изменено')
        elif 'old' in change:
            lines.append(f"{label}: {change.get('old')} → {change.get('new')}")
        else:
            lines.append(f"{label}: {change.get('new')}")
    if details.get('fields'):
        names = []
        for name in details['fields']:
            text = BLOCK_FIELDS.get(name, name)
            text = text[:1].lower() + text[1:]
            if text not in names:
                names.append(text)
        lines.append('Что изменено: ' + ', '.join(names))
    if details.get('name'):
        lines.append(f"Название: {details['name']}")
    if details.get('source'):
        lines.append(f"Откуда: {details['source']}")
    to = details.get('to')
    if isinstance(to, list):
        lines.append('Кому: ' + ', '.join(_email_target(target) for target in to))
    elif to:
        lines.append(f'Куда: {to}')
    if details.get('file'):
        lines.append(f"Файл: {details['file']}")
    if details.get('blocks'):
        lines.append('Задания: ' + ', '.join(details['blocks']))
    if details.get('score'):
        lines.append(f"Балл: {details['score']}")
    if details.get('due'):
        lines.append(f"Новый срок: {short_value(details['due']) or details['due']}")
    if details.get('schedule'):
        lines.append(f"Отправка по расписанию: {short_value(details['schedule']) or details['schedule']}")
    if details.get('everyone'):
        lines.append('Для всех учащихся курса')
    if details.get('only_if_higher'):
        lines.append('Только если новый балл выше')
    if details.get('notified'):
        lines.append('Учащимся отправлено письмо')
    if 'enabled' in details:
        lines.append(f"Группы включены: {short_value(details['enabled']) or details['enabled']}")
    if details.get('reason'):
        lines.append(f"Причина: {details['reason']}")
    if details.get('request'):
        lines.append(f"Запрос: {details['request']}")
    return lines


def row(action):
    details = action.details or {}
    identifiers = details.get('identifiers') or []
    count = details.get('count') or len(identifiers)
    target = action.target_user
    if target is not None and count == 1 and identifiers and identifiers[0] in (target.username, target.email):
        identifiers, count = [], 0  # already shown as «Кого касается»
    return {
        'pk': action.pk,
        'course_key': str(action.course_key),
        'updated': action.updated,
        'created': action.created,
        'count': action.count,
        'user': _person(action.user),
        'source': SOURCE_LABELS.get(action.source, action.source),
        'category': CATEGORY_LABELS.get(action.category, action.category),
        'category_code': action.category,
        'label': action.label,
        'object_label': action.object_label,
        'object_key': action.object_key,
        'target': _person(target),
        'lines': detail_lines(details),
        'identifiers': identifiers,
        'identifiers_more': max(count - len(identifiers), 0),
    }


def rows(actions):
    return [row(action) for action in actions]
