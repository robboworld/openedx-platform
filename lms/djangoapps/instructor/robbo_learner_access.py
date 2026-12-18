# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution. See NOTICE at repository root.
"""
«Могут ли ученики открыть курс» on the «Сведения о курсе» tab of the LMS instructor dashboard.

Course settings that make an ordinary learner (no role in the course) see «Курс ещё не начался», an empty
course or a unit that does not load, while the course team sees everything: course start in the future
(often the Studio default 01.01.2030), sections and subsections released later, content never published,
content hidden from learners, closed self-enrollment.

Checks use the shape of lms/djangoapps/robbo_certificates/readiness.py and the same template
(_robbo-certificate-checks.html). User-facing text is Russian (.cursor/rules/user-facing-copy-ru.mdc).
"""

from datetime import datetime, timezone

from django.conf import settings

from lms.djangoapps.robbo_certificates.readiness import FAIL, INFO, OK, WARN, _check, studio_schedule_url
from xmodule.course_metadata_utils import DEFAULT_START_DATE
from xmodule.modulestore import ModuleStoreEnum
from xmodule.modulestore.django import modulestore

# Names listed in one check before «и ещё N»
MAX_NAMES = 5
# Longer block titles are cut (one name must not fill the card)
MAX_TITLE = 60

KIND_LABELS = {'chapter': 'раздел', 'sequential': 'подраздел', 'vertical': 'блок'}

TEXTS = {
    'fail_title': 'Ученики не смогут открыть курс',
    'ok_title': 'Ученики могут открыть курс',
    'fail_summary': 'Нужно исправить: {failing}{warn_part}. Пока это не сделано, ученик без роли в курсе увидит '
                    '«Курс ещё не начался», пустой курс или ошибку, а команда курса — всё содержимое.',
    'warn_summary': 'Курс открыт ученикам. Стоит проверить: {warnings}.',
    'ok_summary': 'Курс открыт ученикам: дата начала прошла, содержимое опубликовано.',
}


def studio_outline_url(course_key):
    authoring = (getattr(settings, 'MFE_CONFIG', None) or {}).get('COURSE_AUTHORING_MICROFRONTEND_URL')
    if authoring:
        return f'{authoring.rstrip("/")}/course/{course_key}'
    return f'//{settings.CMS_BASE}/course/{course_key}'


def _date(value):
    return f'{value:%d.%m.%Y}'


def _names(blocks, with_date=False):
    """«раздел «Введение» (01.01.2030), подраздел «Урок 1» и ещё 3»."""
    shown = []
    for block in blocks[:MAX_NAMES]:
        title = block.display_name_with_default
        if len(title) > MAX_TITLE:
            title = title[:MAX_TITLE - 1].rstrip() + '…'
        name = f'{KIND_LABELS.get(block.category, "блок")} «{title}»'
        if with_date:
            name += f' ({_date(block.start)})'
        shown.append(name)
    text = ', '.join(shown)
    if len(blocks) > MAX_NAMES:
        text += f' и ещё {len(blocks) - MAX_NAMES}'
    return text


def _key(location):
    """Usage key without branch and version: the same block in the published and draft course."""
    return location.for_branch(None).version_agnostic()


def _walk(block, parent=None):
    """(block, parent) for chapters, subsections and units in course order (no components)."""
    for child in block.get_children():
        if child.category not in KIND_LABELS:
            continue
        yield child, parent
        yield from _walk(child, child)


def _top_most(pairs, matches):
    """
    Blocks that match, without those whose parent matches too: a hidden or unpublished section is named once,
    not together with every subsection and unit in it (they inherit visibility and start).
    """
    picked, picked_keys = [], set()
    for block, parent in pairs:
        if not matches(block):
            continue
        picked_keys.add(_key(block.location))
        if parent is None or _key(parent.location) not in picked_keys:
            picked.append(block)
    return picked


def _start_check(course, now):
    """Check the start date against the current time."""
    start = course.start
    schedule_url = studio_schedule_url(course.id)
    if start is None or start <= now:
        return _check(
            'start', OK, 'Курс уже начался',
            f'Дата начала: {_date(start)}.' if start else 'Дата начала не задана: курс открыт.',
        )
    if start == DEFAULT_START_DATE:
        detail = (
            'Дата начала не выбрана: в Студии осталось значение по умолчанию, 01.01.2030. '
            'Ученики, в том числе записанные по ссылке-приглашению, видят «Курс ещё не начался», '
            'а команда курса — весь курс. Укажите настоящую дату начала в «Расписании и подробностях».'
        )
    else:
        detail = (
            f'Курс начнётся {_date(start)}. До этой даты ученики видят «Курс ещё не начался», '
            'а команда курса — весь курс. Если курс должен быть открыт уже сейчас, поставьте сегодняшнюю '
            'или прошедшую дату в «Расписании и подробностях».'
        )
    return _check('start', FAIL, 'Курс ещё не начался', detail, schedule_url, 'Изменить дату начала')


def course_checks(course):
    """
    Checks for one course (the published course from the instructor dashboard).
    """
    now = datetime.now(timezone.utc)
    course_key = course.id
    outline_url = studio_outline_url(course_key)
    store = modulestore()
    checks = [_start_check(course, now)]
    started = course.start is None or course.start <= now

    with store.branch_setting(ModuleStoreEnum.Branch.published_only, course_key):
        published = store.get_course(course_key, depth=None) or course
    published_pairs = list(_walk(published))
    published_keys = {_key(block.location) for block, _parent in published_pairs}

    with store.branch_setting(ModuleStoreEnum.Branch.draft_preferred, course_key):
        draft = store.get_course(course_key, depth=None)
    # Never published: learners do not see it at all (only what has a published version reaches the LMS)
    unpublished = _top_most(_walk(draft) if draft else [], lambda block: _key(block.location) not in published_keys)

    hidden = _top_most(published_pairs, lambda block: block.visible_to_staff_only)
    hidden_keys = {_key(block.location) for block in hidden}
    # Released later than the course start (a later start of its own; Studio's 01.01.2030 when nothing was chosen)
    later = _top_most(published_pairs, lambda block: (
        block.category in ('chapter', 'sequential') and block.start is not None and block.start > now
        and (course.start is None or block.start > course.start)
        and not block.visible_to_staff_only
    ))
    later_keys = {_key(block.location) for block in later}

    chapters = [block for block in published.get_children() if block.category == 'chapter']
    open_chapters = [
        chapter for chapter in chapters
        if _key(chapter.location) not in hidden_keys and _key(chapter.location) not in later_keys
    ]

    if not chapters:
        checks.append(_check(
            'content', FAIL, 'В курсе нет опубликованных разделов',
            'Ученики увидят пустой курс. Добавьте раздел в «Структуре курса» и опубликуйте его.'
            + (f' Не опубликовано: {_names(unpublished)}.' if unpublished else ''),
            outline_url, 'Открыть структуру курса',
        ))
    elif not open_chapters:
        checks.append(_check(
            'content', FAIL, 'Ученикам не открыт ни один раздел',
            'Все опубликованные разделы скрыты от учеников или откроются позже — ученик увидит пустой курс. '
            'Подробности — в пунктах ниже.',
            outline_url, 'Открыть структуру курса',
        ))
    else:
        checks.append(_check(
            'content', OK, 'Ученикам открыты разделы',
            f'Открыто разделов: {len(open_chapters)} из {len(chapters)}.' if started
            else f'После начала курса будет открыто разделов: {len(open_chapters)} из {len(chapters)}.',
        ))

    if later:
        studio_default = any(block.start == DEFAULT_START_DATE for block in later)
        checks.append(_check(
            'release', WARN, 'Часть содержимого откроется позже',
            f'Ученики пока не видят: {_names(later, with_date=True)}. '
            + ('Дата 01.01.2030 — значение Студии по умолчанию: дату выпуска, скорее всего, не выбрали. '
               if studio_default else '')
            + 'Дату меняют в «Структуре курса»: «Настроить» у раздела или подраздела → «Дата выпуска».',
            outline_url, 'Открыть структуру курса',
        ))

    if unpublished:
        checks.append(_check(
            'unpublished', WARN, 'Есть неопубликованное содержимое',
            f'Ученики не видят: {_names(unpublished)}. Команда курса видит такое содержимое в Студии, '
            'а ученики — только после публикации.',
            outline_url, 'Открыть структуру курса',
        ))

    if hidden:
        checks.append(_check(
            'hidden', INFO, 'Часть содержимого скрыта от учеников',
            f'Видно только команде курса: {_names(hidden)}. Если это не нарочно — снимите «Скрыть от учеников» '
            'в настройках видимости в «Структуре курса».',
            outline_url, 'Открыть структуру курса',
        ))

    enrollment_start, enrollment_end = course.enrollment_start, course.enrollment_end
    if enrollment_end and enrollment_end <= now:
        checks.append(_check(
            'enrollment', WARN, 'Самостоятельная запись закрыта',
            f'Запись закончилась {_date(enrollment_end)}: новые ученики не запишутся сами со страницы курса. '
            'По ссылке-приглашению группы записаться можно.',
            studio_schedule_url(course_key), 'Изменить даты записи',
        ))
    elif enrollment_start and enrollment_start > now:
        checks.append(_check(
            'enrollment', WARN, 'Самостоятельная запись ещё не открыта',
            f'Запись откроется {_date(enrollment_start)}: до этого новые ученики не запишутся сами со страницы курса. '
            'По ссылке-приглашению группы записаться можно.',
            studio_schedule_url(course_key), 'Изменить даты записи',
        ))

    return checks
