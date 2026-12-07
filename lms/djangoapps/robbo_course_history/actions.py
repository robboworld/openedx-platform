# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution (course history). See NOTICE at repository root.
"""
The action catalog: which requests are actions on a course and how they read in the history.

``CourseHistoryMiddleware`` hands every POST, PUT, PATCH and DELETE to ``match`` before the view
runs (a rule may take a snapshot then: the old settings, the name of a block about to be deleted)
and calls ``Call.describe`` after a successful answer. A rule is found by the full view name of
the request (``namespace:url_name``) among the rules of its service; the rule itself sees the URL
name (``Call.name``).

- Studio: every change of a course that no rule names is still written, as «Другое изменение» with
  its URL name, so nothing done in Studio goes unseen. ``CMS_SKIP`` lists requests that change
  nothing (previews, checks).
- LMS: only the staff actions listed in ``LMS_RULES``; requests of learners (answers, progress,
  forum, enrolling themselves) are never written.

Labels are nouns («Публикация», «Запись на курс»): they need no grammatical gender of the person.
"""

import json
import logging
from datetime import datetime

from django.contrib.auth import get_user_model
from django.db.models import Q
from django.http import QueryDict
from django.http.request import RawPostDataException
from opaque_keys import InvalidKeyError
from opaque_keys.edx.keys import AssetKey, CourseKey, UsageKey
from opaque_keys.edx.locator import CourseLocator
from zoneinfo import ZoneInfo

from .models import CourseAction
from .recorder import Entry

log = logging.getLogger(__name__)
User = get_user_model()

CONTENT, SETTINGS, TEAM, LEARNERS = (
    CourseAction.CONTENT, CourseAction.SETTINGS, CourseAction.TEAM, CourseAction.LEARNERS,
)
# Dates in old and new values of settings are shown in the time of the page (Moscow).
DISPLAY_TZ = ZoneInfo('Europe/Moscow')
# Request and response bodies above these sizes are not read: their actions are still written.
MAX_REQUEST_BODY = 5 * 1024 * 1024
MAX_RESPONSE_BODY = 1024 * 1024
# A value of a setting longer than this is shown as «изменено» instead of old → new.
MAX_VALUE_CHARS = 160
# Logins and emails typed by staff that are kept per row (the count is always kept).
MAX_IDENTIFIERS = 50

BLOCK_TYPES = {
    'course': 'курс',
    'chapter': 'раздел',
    'sequential': 'подраздел',
    'vertical': 'блок',
    'problem': 'задача',
    'html': 'текст',
    'video': 'видео',
    'discussion': 'обсуждение',
    'openassessment': 'задание с проверкой ответа',
    'drag-and-drop-v2': 'задание на перетаскивание',
    'library_content': 'материалы из библиотеки',
    'itembank': 'банк задач',
    'split_test': 'эксперимент',
    'scorm': 'SCORM',
    'kinescope': 'видео Kinescope',
    'stl_viewer': '3D-модель',
    'lti_consumer': 'LTI',
    'course_info': 'страница сведений о курсе',
    'static_tab': 'страница курса',
    'about': 'страница «О курсе»',
    'word_cloud': 'облако слов',
    'poll': 'опрос',
    'survey': 'анкета',
    'pdf': 'PDF',
}

# Fields of blocks as Studio saves them (changes of block edits).
BLOCK_FIELDS = {
    'display_name': 'Название',
    'data': 'Содержимое',
    'start': 'Дата выпуска',
    'due': 'Срок сдачи',
    'format': 'Тип задания',
    'graded': 'Оценивается',
    'visible_to_staff_only': 'Скрыто от учащихся',
    'hide_from_toc': 'Скрыто из навигации',
    'group_access': 'Доступ групп',
    'isPrereq': 'Обязательное условие',
    'weight': 'Вес',
    'max_attempts': 'Число попыток',
    'showanswer': 'Показ ответа',
    'show_correctness': 'Показ правильности',
    'rerandomize': 'Случайные значения',
    'show_reset_button': 'Кнопка сброса',
    'hide_after_due': 'Скрыть после срока',
    'is_time_limited': 'Ограничение по времени',
    'default_time_limit_minutes': 'Ограничение по времени, минут',
    'is_proctored_enabled': 'Контролируемый экзамен',
    'is_practice_exam': 'Пробный экзамен',
    'robbo_paid_only': 'Только полный доступ',
    'discussion_enabled': 'Обсуждение',
    'self_paced': 'В своём темпе',
}

ROLES = {
    'instructor': 'Администратор',
    'staff': 'Сотрудник',
    'limited_staff': 'Ограниченный доступ к материалам',
    'beta': 'Бета-тестер',
    'beta_testers': 'Бета-тестер',
    'data_researcher': 'Исследователь данных',
    'ccx_coach': 'Тренер CCX',
    'finance_admin': 'Финансовый администратор',
    'sales_admin': 'Администратор продаж',
    'Administrator': 'Администратор форума',
    'Moderator': 'Модератор форума',
    'Group Moderator': 'Модератор группы на форуме',
    'Community TA': 'Помощник на форуме',
}

DETAILS_FIELDS = {
    'title': 'Название',
    'subtitle': 'Подзаголовок',
    'language': 'Язык',
    'start_date': 'Дата начала',
    'end_date': 'Дата окончания',
    'enrollment_start': 'Начало записи',
    'enrollment_end': 'Конец записи',
    'certificate_available_date': 'Дата выдачи сертификатов',
    'certificates_display_behavior': 'Когда показывать сертификаты',
    'self_paced': 'В своём темпе',
    'short_description': 'Краткое описание',
    'description': 'Описание',
    'overview': 'Обзор курса',
    'about_sidebar_html': 'Боковая панель «О курсе»',
    'duration': 'Продолжительность',
    'effort': 'Трудоёмкость',
    'intro_video': 'Видео о курсе',
    'license': 'Лицензия',
    'course_image_name': 'Обложка курса',
    'banner_image_name': 'Баннер',
    'video_thumbnail_image_name': 'Обложка видео',
    'syllabus': 'Программа',
    'pre_requisite_courses': 'Обязательные курсы',
    'entrance_exam_enabled': 'Вступительный экзамен',
    'entrance_exam_minimum_score_pct': 'Проходной балл вступительного экзамена',
    'learning_info': 'Чему научится',
    'instructor_info': 'Преподаватели',
}
DETAILS_SKIP = {
    'org', 'course_id', 'run', 'entrance_exam_id', 'course_image_asset_path',
    'banner_image_asset_path', 'video_thumbnail_image_asset_path',
}

GRADING_FIELDS = {
    'graders': 'Типы заданий',
    'grade_cutoffs': 'Границы оценок',
    'grace_period': 'Отсрочка сдачи',
    'minimum_grade_credit': 'Минимальная оценка для зачёта',
}

COURSE_TYPE_SECTIONS = {
    'full_access': 'Полный доступ',
    'certificate': 'Сертификат',
    'paid_content': 'Платный контент',
}

# Handlers of an XBlock's own editor in Studio that save it (others only read: upload URLs, previews).
STUDIO_SAVE_HANDLERS = {'studio_submit', 'submit_studio_edits', 'update_editor_context'}

REPORTS = {
    'calculate_grades_csv': 'Оценки',
    'problem_grade_report': 'Оценки по задачам',
    'get_students_features': 'Список учащихся',
    'get_robbo_extended_students_features': 'Подробный список учащихся',
    'get_problem_responses': 'Ответы на задачу',
    'generate_problem_responses': 'Ответы на задачу',
    'export_ora2_data': 'Ответы на задания с проверкой',
    'export_ora2_summary': 'Сводка по заданиям с проверкой',
    'export_ora2_submission_files': 'Файлы ответов на задания с проверкой',
    'get_students_who_may_enroll': 'Кто может записаться',
    'get_anon_ids': 'Анонимные идентификаторы',
    'get_proctored_exam_results': 'Результаты экзаменов',
    'get_course_survey_results': 'Результаты анкеты',
    'get_issued_certificates': 'Выданные сертификаты',
}
# Reports whose view name has a namespace (the key is the URL name the rule sees).
REPORT_VIEWS = {'generate_problem_responses': 'instructor_api_v1:generate_problem_responses'}

# Studio requests that change nothing of the course: never written, not even as «Другое изменение».
CMS_SKIP = {
    'preview_handler',  # an author answering a problem in the preview
    'xblock_view_handler', 'xblock_outline_handler', 'xblock_container_handler',
    'course_notifications_handler', 'robbo_asset_upload_check', 'link_check', 'link_check_status',
    'cms_api_youtube_transcripts_check', 'course_validation', 'course_quality', 'generate_video_upload_link',
    'export_output_handler', 'export_status_handler', 'import_status_handler', 'proctoring_errors',
    'video_encodings_download', 'asset_usage_path_handler', 'course_search_index_handler',
}


# ---------------------------------------------------------------------------------------------------
# Reading requests


_MISSING = object()
# URL arguments that hold a course or a block of a course.
KEY_KWARGS = ('course_key_string', 'course_id', 'course_key', 'pk', 'usage_key_string', 'usage_key', 'usage_id')


def _parse_request(request):
    """The body as a dict or list; ``{}`` when it is a file upload, too big or not JSON / a form."""
    content_type = request.META.get('CONTENT_TYPE', '')
    if content_type.startswith('multipart/'):
        return {}  # never read uploads before the view: course archives are hundreds of megabytes
    try:
        length = int(request.META.get('CONTENT_LENGTH') or 0)
    except ValueError:
        length = 0
    if length > MAX_REQUEST_BODY:
        return {}
    try:
        if 'json' in content_type:
            return json.loads(request.body or b'null') or {}
        if request.method == 'POST':
            return request.POST
        if content_type.startswith('application/x-www-form-urlencoded'):
            return QueryDict(request.body)
    except (ValueError, RawPostDataException):
        pass
    return {}


def _json_response(response):
    if getattr(response, 'streaming', False) or 'json' not in response.get('Content-Type', ''):
        return {}
    content = response.content
    if not content or len(content) > MAX_RESPONSE_BODY:
        return {}
    try:
        return json.loads(content)
    except ValueError:
        return {}


def _get(data, key, default=None):
    if isinstance(data, (dict, QueryDict)):
        value = data.get(key, default)
        return default if value is None else value
    return default


def _truthy(value):
    return str(value).lower() in ('1', 'true', 'on', 'yes')


def course_key_of(value):
    """A course key from a course or block key string; ``None`` for libraries and junk."""
    if not value:
        return None
    for parse in (CourseKey.from_string, lambda s: UsageKey.from_string(s).course_key):
        try:
            key = parse(str(value))
        except (InvalidKeyError, AttributeError, TypeError):
            continue
        if isinstance(key, CourseLocator):
            return key.replace(branch=None, version_guid=None)
    return None


def kwargs_course_key(kwargs):
    for name in KEY_KWARGS:
        key = course_key_of((kwargs or {}).get(name))
        if key is not None:
            return key
    return None


def usage_key_of(value):
    """A block key of a course; ``None`` for library blocks (their keys have no course) and junk."""
    if not value:
        return None
    try:
        key = UsageKey.from_string(str(value))
        return key if isinstance(key.course_key, CourseLocator) else None
    except Exception:  # pylint: disable=broad-except
        return None


def block_info(usage_key, fields=()):
    """
    ``{'name', 'type'}`` of a block, from the modulestore; only the type when it is gone. With
    ``fields``, also ``values``: what these fields hold now (JSON-safe), to compare before and after.
    """
    info = {'name': '', 'type': usage_key.block_type}
    try:
        from xmodule.modulestore.django import modulestore  # pylint: disable=import-outside-toplevel
        block = modulestore().get_item(usage_key, depth=0)
    except Exception:  # pylint: disable=broad-except
        return info
    info['name'] = getattr(block, 'display_name', '') or ''
    if fields:
        values = {}
        for name in fields:
            try:
                values[name] = getattr(block, name)
            except Exception:  # pylint: disable=broad-except
                continue
        info['values'] = _plain(values)
    return info


def block_label(info):
    kind = BLOCK_TYPES.get(info.get('type'), info.get('type') or 'компонент')
    name = (info.get('name') or '').strip()
    return f'{kind} «{name}»' if name else f'{kind} без названия'


def user_by_identifier(identifier):
    identifier = (identifier or '').strip()
    if not identifier:
        return None
    return User.objects.filter(Q(username=identifier) | Q(email__iexact=identifier)).first()


def _split_identifiers(value):
    """Logins or emails as staff typed them: one per line or comma-separated, or a JSON list."""
    if isinstance(value, (list, tuple)):
        return [str(item).strip() for item in value if str(item).strip()]
    return [item.strip() for item in str(value or '').replace('\n', ',').split(',') if item.strip()]


def _identifiers_details(identifiers):
    return {'identifiers': identifiers[:MAX_IDENTIFIERS], 'count': len(identifiers)}


def short_value(value):
    """How a value of a setting reads: dates in Moscow time, yes/no, short JSON; ``None`` when too long."""
    if value is None or value == '' or value == [] or value == {}:
        return '—'
    if isinstance(value, bool):
        return 'да' if value else 'нет'
    if isinstance(value, datetime):
        return value.astimezone(DISPLAY_TZ).strftime('%d.%m.%Y %H:%M')
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        except ValueError:
            parsed = None
        if parsed is not None and parsed.tzinfo is not None and len(value) >= 19:
            return parsed.astimezone(DISPLAY_TZ).strftime('%d.%m.%Y %H:%M')
        text = value
    else:
        text = json.dumps(value, ensure_ascii=False, default=str)
    return text if len(text) <= MAX_VALUE_CHARS else None


def diff(before, after, labels=None, skip=()):
    """``changes`` for the details: the fields whose value differs, with old and new as they read."""
    labels = labels or {}
    changes = []
    for name in sorted(set(before) | set(after)):
        if name in skip:
            continue
        old, new = before.get(name), after.get(name)
        if old == new:
            continue
        change = {'name': name, 'label': str(labels.get(name, name))}
        old_text, new_text = short_value(old), short_value(new)
        if old_text is None or new_text is None:
            change['long'] = True
        else:
            change.update(old=old_text, new=new_text)
        changes.append(change)
    return changes


def _plain(values):
    """JSON-safe copy (dates become ISO strings), so that before and after compare as stored."""
    return json.loads(json.dumps(values, default=lambda v: v.isoformat() if isinstance(v, datetime) else str(v)))


# ---------------------------------------------------------------------------------------------------
# A request being recorded


class Call:
    """One mutating request: what a rule reads before and after the view."""

    def __init__(self, request, service, name, view_kwargs, rule):
        self.request = request
        self.service = service
        self.name = name
        self.method = request.method
        self.kwargs = view_kwargs or {}
        self._data = _parse_request(request)
        self.rule = rule
        self.before = {}
        self.response = None
        self._response_data = _MISSING

    @property
    def data(self):
        """
        The request body. A multipart form is not read before the view (it may be a large upload);
        after the view it is taken from what the view parsed (Django and DRF keep it in ``_post``).
        """
        if not self._data and self.request.META.get('CONTENT_TYPE', '').startswith('multipart/'):
            parsed = getattr(self.request, '_post', None)
            if parsed is not None:
                return parsed
        return self._data

    @property
    def response_data(self):
        if self._response_data is _MISSING:
            self._response_data = _json_response(self.response) if self.response is not None else {}
        return self._response_data

    @property
    def course_key(self):
        return kwargs_course_key(self.kwargs)

    @property
    def usage_key(self):
        # usage_id: the XBlock handler URL of the LMS
        return usage_key_of(
            self.kwargs.get('usage_key_string') or self.kwargs.get('usage_key') or self.kwargs.get('usage_id')
        )

    def get(self, key, default=None):
        return _get(self.data, key, default)

    def uploaded_file_name(self, field):
        files = getattr(self.request, '_files', None)  # only when the view has parsed the upload
        upload = files.get(field) if files is not None else None
        return getattr(upload, 'name', '') or ''

    def entry(self, category, action, label, **kwargs):
        kwargs.setdefault('course_key', self.course_key)
        return Entry(category=category, action=action, label=label, **kwargs)

    def prepare(self):
        if self.rule.before is not None:
            self.before = self.rule.before(self) or {}

    def describe(self, response):
        self.response = response
        entries = self.rule.describe(self) or []
        return [entry for entry in entries if entry is not None and entry.course_key is not None]


class Rule:
    def __init__(self, describe, before=None):
        self.describe = describe
        self.before = before


CMS_RULES = {}
LMS_RULES = {}


def rule(rules, *names, before=None):
    def register(describe):
        for name in names:
            rules[name] = Rule(describe, before)
        return describe
    return register


def cms(*names, before=None):
    return rule(CMS_RULES, *names, before=before)


def lms(*names, before=None):
    return rule(LMS_RULES, *names, before=before)


def match(request, service, view_kwargs):
    """The ``Call`` to record for this request, or ``None`` when it is not an action on a course."""
    resolver_match = getattr(request, 'resolver_match', None)
    if resolver_match is None:
        return None
    rules = CMS_RULES if service == 'cms' else LMS_RULES
    name = resolver_match.url_name or resolver_match.view_name
    # The full view name: URL names repeat across namespaces (xblock_handler of Studio and of xblock_api).
    if resolver_match.view_name in rules:
        return Call(request, service, name, view_kwargs, rules[resolver_match.view_name])
    if service != 'cms' or resolver_match.url_name in CMS_SKIP or kwargs_course_key(view_kwargs) is None:
        return None
    return Call(request, service, name, view_kwargs, _OTHER)


def _other(call):
    return [call.entry(
        CONTENT, 'other', 'Другое изменение', merge=True,
        details={'request': f'{call.method} {call.name}'},
    )]


_OTHER = Rule(_other)


# ---------------------------------------------------------------------------------------------------
# Studio: content


# Settings of a block the Studio request sends outside ``metadata``; graderType is the field «format».
BLOCK_REQUEST_FIELDS = {'graderType': 'format'}
BLOCK_PREREQ_KEYS = ('isPrereq', 'prereqUsageKey', 'prereqMinScore', 'prereqMinCompletion')


def _edited_fields(call):
    """Fields of the block the save request may change: they are compared before and after."""
    metadata = call.get('metadata')
    fields = set(metadata) if isinstance(metadata, dict) else set()
    fields |= {name for name in (call.get('nullout') or []) if isinstance(name, str)}
    fields |= {field for key, field in BLOCK_REQUEST_FIELDS.items() if call.get(key) is not None}
    if call.get('data') is not None:
        fields.add('data')
    return sorted(fields)


def _block_before(call):
    usage_key = call.usage_key
    if usage_key is None and call.method == 'PATCH':
        usage_key = usage_key_of(call.get('move_source_locator'))
    if usage_key is None:
        return {}
    return block_info(usage_key, _edited_fields(call) if call.method in ('POST', 'PUT') else ())


@cms('xblock_handler', 'cms.djangoapps.contentstore:v0:cms_api_xblock', 'cms.djangoapps.contentstore:v0:cms_api_create_xblock', before=_block_before)
def _xblock(call):
    usage_key = call.usage_key
    if usage_key is not None:
        return [_xblock_change(call, usage_key)]
    if call.kwargs.get('usage_key_string'):
        return []  # a block of a library: not a course
    if call.method == 'PATCH':
        source = usage_key_of(call.get('move_source_locator'))
        parent = usage_key_of(call.get('parent_locator'))
        if source is None:
            return []
        details = {'to': block_label(block_info(parent))} if parent is not None else {}
        return [call.entry(
            CONTENT, 'block.move', 'Перемещение', course_key=source.course_key,
            object_key=str(source), object_label=block_label(call.before or block_info(source)), details=details,
        )]
    created = usage_key_of(call.response_data.get('locator'))
    if created is None:
        return []
    info = block_info(created)
    details = {}
    if call.get('duplicate_source_locator'):
        action, label = 'block.duplicate', 'Копия'
        source = usage_key_of(call.get('duplicate_source_locator'))
        if source is not None:
            details['source'] = block_label(block_info(source))
    elif call.get('staged_content') == 'clipboard':
        action, label = 'block.paste', 'Вставка из буфера обмена'
    elif call.get('library_content_key'):
        action, label = 'block.library', 'Добавление из библиотеки'
    else:
        action, label = 'block.create', 'Создание'
    parent = usage_key_of(call.get('parent_locator'))
    if parent is not None:
        details['to'] = block_label(block_info(parent))
    return [call.entry(
        CONTENT, action, label, course_key=created.course_key,
        object_key=str(created), object_label=block_label(info), details=details,
    )]


def _xblock_change(call, usage_key):
    before = call.before or {'type': usage_key.block_type, 'name': ''}
    entry = {'course_key': usage_key.course_key, 'object_key': str(usage_key), 'merge': True}
    if call.method == 'DELETE':
        return call.entry(CONTENT, 'block.delete', 'Удаление', object_label=block_label(before), **entry)
    publish = call.get('publish')
    if publish == 'make_public':
        return call.entry(CONTENT, 'block.publish', 'Публикация', object_label=block_label(before), **entry)
    if publish == 'discard_changes':
        return call.entry(
            CONTENT, 'block.discard', 'Отмена неопубликованных изменений', object_label=block_label(before), **entry,
        )
    fields = _edited_fields(call)
    after = block_info(usage_key, fields)
    label = block_label(after)
    # Studio sends the whole form: only what differs from before the save is a change.
    changes = diff(before.get('values', {}), after.get('values', {}), BLOCK_FIELDS, skip={'data'})
    data_changed = 'data' in fields and before.get('values', {}).get('data') != after.get('values', {}).get('data')
    details = {'changes': changes} if changes else {}
    prereq = ['isPrereq'] if any(call.get(key) is not None for key in BLOCK_PREREQ_KEYS) else []
    if prereq:
        details['fields'] = prereq
    if data_changed:
        details['changes'] = [{'name': 'data', 'label': BLOCK_FIELDS['data'], 'long': True}] + changes
        return call.entry(CONTENT, 'block.edit', 'Правка содержимого', object_label=label, details=details, **entry)
    if [change['name'] for change in changes] == ['display_name'] and not prereq:
        return call.entry(CONTENT, 'block.rename', 'Переименование', object_label=label, details=details, **entry)
    if changes or prereq:
        return call.entry(CONTENT, 'block.settings', 'Правка настроек', object_label=label, details=details, **entry)
    if call.get('children') is not None:
        return call.entry(CONTENT, 'block.reorder', 'Изменение порядка', object_label=label, **entry)
    if publish == 'republish' or call.get('fields') is not None or call.get('summary_configuration_enabled') is not None:
        return call.entry(CONTENT, 'block.settings', 'Правка настроек', object_label=label, **entry)
    return None  # saved without changes


@cms('component_handler')
def _component_handler(call):
    usage_key = call.usage_key
    if call.kwargs.get('handler') not in STUDIO_SAVE_HANDLERS or usage_key is None:
        return []
    return [call.entry(
        CONTENT, 'block.edit', 'Правка содержимого', course_key=usage_key.course_key, merge=True,
        object_key=str(usage_key), object_label=block_label(block_info(usage_key)),
    )]


def _block_entry(category, action, label, merge=True):
    def describe(call):
        usage_key = call.usage_key
        if usage_key is None:
            return []
        return [call.entry(
            category, action, label, course_key=usage_key.course_key, merge=merge,
            object_key=str(usage_key), object_label=block_label(call.before or block_info(usage_key)),
        )]
    return describe


cms('robbo_problem_settings', before=_block_before)(_block_entry(CONTENT, 'block.settings', 'Правка настроек задачи'))
cms('robbo_reset_section_group_access', before=_block_before)(
    _block_entry(CONTENT, 'block.group_access_reset', 'Снятие ограничений по группам'))


@cms('cms.djangoapps.contentstore:v2:sync_from_upstream', 'cms.djangoapps.contentstore:v2:downstream', before=_block_before)
def _library_link(call):
    labels = {
        ('sync_from_upstream', 'POST'): ('block.sync', 'Обновление из библиотеки'),
        ('sync_from_upstream', 'DELETE'): ('block.sync_decline', 'Отказ от обновления из библиотеки'),
        ('downstream', 'PUT'): ('block.link', 'Привязка к библиотеке'),
        ('downstream', 'DELETE'): ('block.unlink', 'Отвязка от библиотеки'),
    }
    action, label = labels.get((call.name, call.method), ('block.library_other', 'Связь с библиотекой'))
    return _block_entry(CONTENT, action, label)(call)


@cms('orphan_handler')
def _orphans(call):
    return [call.entry(CONTENT, 'course.orphans', 'Удаление компонентов вне структуры курса')]


@cms('course_info_update_handler')
def _course_update(call):
    action, label = {
        'POST': ('update.add', 'Новость курса: добавление'),
        'PUT': ('update.edit', 'Новость курса: правка'),
        'DELETE': ('update.delete', 'Новость курса: удаление'),
    }.get(call.method, ('update.edit', 'Новость курса: правка'))
    date = call.get('date') or ''
    return [call.entry(
        CONTENT, action, label, merge=call.method == 'PUT',
        object_key=str(call.kwargs.get('provided_id') or ''), object_label=f'от {date}' if date else '',
    )]


@cms('tabs_handler', 'cms.djangoapps.contentstore:v0:course_tab_settings', 'cms.djangoapps.contentstore:v0:course_tab_reorder')
def _tabs(call):
    if call.get('tabs') is not None or call.name == 'course_tab_reorder':
        return [call.entry(CONTENT, 'tabs.reorder', 'Порядок страниц курса', merge=True)]
    hidden = call.get('is_hidden')
    tab = call.get('tab_id_locator') or call.request.GET.get('tab_id') or {}
    name = tab.get('tab_id') if isinstance(tab, dict) else str(tab)
    label = 'Скрытие страницы курса' if _truthy(hidden) else 'Показ страницы курса'
    return [call.entry(CONTENT, 'tabs.visibility', label, object_key=name or '', object_label=name or '', merge=True)]


def _asset_name(call):
    for value in (call.kwargs.get('asset_key_string'),):
        if value:
            try:
                return AssetKey.from_string(value).path
            except InvalidKeyError:
                return str(value)
    asset = call.response_data.get('asset') if isinstance(call.response_data, dict) else None
    if isinstance(asset, dict):
        return asset.get('display_name') or asset.get('id') or ''
    return call.uploaded_file_name('file')


@cms('assets_handler', 'cms.djangoapps.contentstore:v0:cms_api_create_retrieve_assets', 'cms.djangoapps.contentstore:v0:cms_api_update_destroy_assets')
def _assets(call):
    name = _asset_name(call)
    if call.method == 'DELETE':
        action, label = 'file.delete', 'Удаление файла'
    elif call.kwargs.get('asset_key_string'):
        locked = call.get('locked')
        action, label = 'file.lock', ('Файл доступен только учащимся курса' if _truthy(locked)
                                      else 'Файл доступен всем по ссылке')
    else:
        action, label = 'file.upload', 'Загрузка файла'
    return [call.entry(CONTENT, action, label, object_key=name, object_label=f'«{name}»' if name else '')]


@cms('cms.djangoapps.contentstore:v1:robbo_asset_folders_move')
def _asset_folders(call):
    return [call.entry(CONTENT, 'file.move', 'Файлы: перемещение по папкам', merge=True)]


@cms('videos_handler', 'cms.djangoapps.contentstore:v0:cms_api_create_videos_upload', 'cms.djangoapps.contentstore:v0:cms_api_videos_uploads')
def _videos(call):
    if call.method == 'DELETE':
        video = call.kwargs.get('edx_video_id') or ''
        return [call.entry(CONTENT, 'video.delete', 'Удаление видео', object_key=video, object_label=video)]
    names = [item.get('file_name') for item in (call.get('files') or []) if isinstance(item, dict)]
    names = [name for name in names if name]
    return [call.entry(CONTENT, 'video.upload', 'Загрузка видео', object_label=', '.join(names)[:255])]


@cms('video_images_handler', 'cms.djangoapps.contentstore:v0:cms_api_videos_images')
def _video_image(call):
    video = call.kwargs.get('edx_video_id') or ''
    return [call.entry(CONTENT, 'video.image', 'Обложка видео', object_key=video, object_label=video, merge=True)]


@cms('transcript_delete_handler', 'cms.djangoapps.contentstore:v0:cms_api_video_transcripts')
def _transcripts(call):
    video = call.kwargs.get('edx_video_id') or call.get('edx_video_id') or ''
    label = 'Удаление субтитров' if call.method == 'DELETE' else 'Загрузка субтитров'
    return [call.entry(CONTENT, 'video.transcript', label, object_key=video, object_label=video, merge=True)]


@cms('textbooks_list_handler', 'textbooks_detail_handler')
def _textbooks(call):
    name = call.get('tab_title') or ''
    label = {'DELETE': 'Удаление учебника', 'POST': 'Учебник: добавление'}.get(call.method, 'Учебник: правка')
    if call.name == 'textbooks_list_handler' and call.method == 'PUT':
        label = 'Учебники: правка списка'
    return [call.entry(
        CONTENT, 'textbook', label, merge=True, object_key=str(call.kwargs.get('textbook_id') or ''),
        object_label=f'«{name}»' if name else '',
    )]


@cms('import_handler', 'courses_api:course_import')
def _import(call):
    data = call.response_data if isinstance(call.response_data, dict) else {}
    if call.name == 'import_handler' and 'ImportStatus' not in data:
        return []  # a chunk of the archive: the line is written when the last one arrives
    name = call.uploaded_file_name('course-data') or call.uploaded_file_name('course_data')
    return [call.entry(CONTENT, 'course.import', 'Импорт курса из архива', details={'file': name} if name else {})]


@cms('export_handler')
def _export(call):
    return [call.entry(CONTENT, 'course.export', 'Экспорт курса в архив')]


@cms('course_handler')
def _course(call):
    if call.kwargs.get('course_key_string') or call.method != 'POST':
        return []
    data = call.response_data if isinstance(call.response_data, dict) else {}
    rerun_key = course_key_of(data.get('destination_course_key'))
    if rerun_key is not None:
        source = course_key_of(call.get('source_course_key'))
        entries = [call.entry(
            SETTINGS, 'course.rerun', 'Создание курса перезапуском', course_key=rerun_key,
            details={'source': str(source)} if source else {},
        )]
        if source is not None:
            entries.append(call.entry(
                SETTINGS, 'course.rerun_source', 'Перезапуск курса', course_key=source,
                details={'to': str(rerun_key)},
            ))
        return entries
    created = course_key_of(data.get('course_key'))
    if created is None:
        return []
    return [call.entry(SETTINGS, 'course.create', 'Создание курса', course_key=created,
                       details={'name': call.get('display_name') or ''})]


@cms('cms.djangoapps.contentstore:v1:robbo_course_delete')
def _course_delete(call):
    if call.method != 'DELETE':
        return []
    return [call.entry(SETTINGS, 'course.delete', 'Удаление курса')]


# ---------------------------------------------------------------------------------------------------
# Studio: settings


def _details_snapshot(call):
    from openedx.core.djangoapps.models.course_details import CourseDetails  # pylint: disable=import-outside-toplevel
    return _plain(dict(CourseDetails.fetch(call.course_key).__dict__))


def _details_before(call):
    return {'details': _details_snapshot(call)}


@cms('settings_handler', 'cms.djangoapps.contentstore:v1:course_details', before=_details_before)
def _details(call):
    changes = diff(call.before.get('details', {}), _details_snapshot(call), DETAILS_FIELDS, DETAILS_SKIP)
    if not changes:
        return []
    return [call.entry(SETTINGS, 'settings.details', 'Расписание и подробности', merge=True,
                       details={'changes': changes})]


def _grading_snapshot(call):
    from cms.djangoapps.models.settings.course_grading import CourseGradingModel  # pylint: disable=import-outside-toplevel
    model = CourseGradingModel.fetch(call.course_key)
    graders = [
        f"{grader.get('type')} — {grader.get('weight')}% (заданий {grader.get('min_count')}, "
        f"не учитывать {grader.get('drop_count')})"
        for grader in (model.graders or [])
    ]
    cutoffs = ', '.join(
        f'{letter} от {round(float(value) * 100)}%'
        for letter, value in sorted((model.grade_cutoffs or {}).items(), key=lambda item: -float(item[1]))
    )
    grace = model.grace_period or {}
    grace_text = f"{grace.get('hours', 0)} ч {grace.get('minutes', 0)} мин" if grace else ''
    return {
        'graders': '; '.join(graders), 'grade_cutoffs': cutoffs, 'grace_period': grace_text,
        'minimum_grade_credit': model.minimum_grade_credit,
    }


def _grading_before(call):
    return {'grading': _grading_snapshot(call)}


@cms('grading_handler', 'cms.djangoapps.contentstore:v1:course_grading', 'cms.djangoapps.contentstore:v0:cms_api_update_grading', before=_grading_before)
def _grading(call):
    before = call.before.get('grading', {})
    after = _grading_snapshot(call)
    changes = []
    for name in GRADING_FIELDS:
        if before.get(name) != after.get(name):
            change = {'name': name, 'label': GRADING_FIELDS[name]}
            old, new = short_value(before.get(name)), short_value(after.get(name))
            if old is None or new is None or len(str(old)) + len(str(new)) > 2 * MAX_VALUE_CHARS:
                change['long'] = True
            else:
                change.update(old=old, new=new)
            changes.append(change)
    if not changes:
        return []
    return [call.entry(SETTINGS, 'settings.grading', 'Оценивание', merge=True, details={'changes': changes})]


def _advanced_keys(call):
    return [key for key in (call.data if isinstance(call.data, dict) else {}) if isinstance(key, str)]


def _advanced_snapshot(call, keys):
    from cms.djangoapps.models.settings.course_metadata import CourseMetadata  # pylint: disable=import-outside-toplevel
    from xmodule.modulestore.django import modulestore  # pylint: disable=import-outside-toplevel
    course = modulestore().get_course(call.course_key)
    fields = CourseMetadata.fetch_all(course, filter_fields=keys) if keys else {}
    return {
        'values': _plain({key: field.get('value') for key, field in fields.items()}),
        'labels': {key: str(field.get('display_name') or key) for key, field in fields.items()},
    }


def _advanced_before(call):
    return {'advanced': _advanced_snapshot(call, _advanced_keys(call))}


@cms('advanced_settings_handler', 'cms.djangoapps.contentstore:v0:course_advanced_settings', before=_advanced_before)
def _advanced(call):
    before = call.before.get('advanced', {})
    after = _advanced_snapshot(call, _advanced_keys(call))
    changes = diff(before.get('values', {}), after['values'], after['labels'])
    if not changes:
        return []
    return [call.entry(SETTINGS, 'settings.advanced', 'Расширенные настройки', merge=True,
                       details={'changes': changes})]


def _flatten(prefix, value, out):
    if isinstance(value, dict):
        for key, item in value.items():
            _flatten(f'{prefix}.{key}' if prefix else str(key), item, out)
    else:
        out[prefix] = value
    return out


@cms('cms.djangoapps.contentstore:v1:robbo_course_type')
def _course_type(call):
    if not isinstance(call.data, dict):
        return []
    values = _flatten('', {key: value for key, value in call.data.items() if key in COURSE_TYPE_SECTIONS}, {})
    changes = []
    for name, value in sorted(values.items()):
        section, _, rest = name.partition('.')
        text = short_value(value)
        change = {'name': name, 'label': f'{COURSE_TYPE_SECTIONS.get(section, section)}: {rest}' if rest
                  else COURSE_TYPE_SECTIONS.get(section, section)}
        if text is None:
            change['long'] = True
        else:
            change['new'] = text
        changes.append(change)
    return [call.entry(SETTINGS, 'settings.course_type', 'Тип курса', merge=True, details={'changes': changes})]


def _partition_name(call):
    from xmodule.modulestore.django import modulestore  # pylint: disable=import-outside-toplevel
    partition_id = call.kwargs.get('group_configuration_id')
    try:
        course = modulestore().get_course(call.course_key)
        for partition in course.user_partitions:
            if str(partition.id) == str(partition_id):
                return {'name': partition.name}
    except Exception:  # pylint: disable=broad-except
        pass
    return {}


@cms('group_configurations_list_handler', 'group_configurations_detail_handler', before=_partition_name)
def _group_configurations(call):
    name = call.get('name') or call.before.get('name') or ''
    if call.method == 'DELETE':
        action, label = 'settings.groups_delete', 'Удаление конфигурации групп'
    elif call.name == 'group_configurations_list_handler':
        action, label = 'settings.groups_add', 'Добавление конфигурации групп'
    else:
        action, label = 'settings.groups_edit', 'Правка конфигурации групп'
    return [call.entry(SETTINGS, action, label, merge=call.method != 'DELETE',
                       object_key=str(call.kwargs.get('group_configuration_id') or ''),
                       object_label=f'«{name}»' if name else '')]


@cms('certificates_list_handler', 'certificates_detail_handler', 'signatory_detail_handler',
     'certificate_activation_handler', 'cms.djangoapps.contentstore:v1:robbo_certificate_design')
def _certificates(call):
    if call.name == 'certificate_activation_handler':
        active = _truthy(call.get('is_active'))
        label = 'Сертификаты: включение' if active else 'Сертификаты: выключение'
        return [call.entry(SETTINGS, 'settings.certificates_active', label)]
    if call.name == 'robbo_certificate_design':
        label = 'Оформление сертификата: удаление' if call.method == 'DELETE' else 'Оформление сертификата'
        return [call.entry(SETTINGS, 'settings.certificate_design', label, merge=True)]
    if call.name == 'signatory_detail_handler':
        return [call.entry(SETTINGS, 'settings.certificate_signatory', 'Сертификат: удаление подписи')]
    label = {
        'DELETE': 'Удаление шаблона сертификата',
    }.get(call.method, 'Шаблон сертификата: добавление' if call.name == 'certificates_list_handler'
          else 'Шаблон сертификата: правка')
    name = call.get('name') or ''
    return [call.entry(SETTINGS, 'settings.certificate', label, merge=call.method != 'DELETE',
                       object_label=f'«{name}»' if name else '')]


@cms('cms.djangoapps.contentstore:v1:proctored_exam_settings')
def _proctoring(call):
    return [call.entry(SETTINGS, 'settings.proctoring', 'Настройки экзаменов', merge=True)]


@cms('course_apps_api:v1:course_apps')
def _course_apps(call):
    app = call.get('app_id') or ''
    enabled = call.get('enabled')
    label = 'Страницы и ресурсы: включение' if _truthy(enabled) else 'Страницы и ресурсы: выключение'
    return [call.entry(SETTINGS, 'settings.app', label, object_key=app, object_label=f'«{app}»' if app else '')]


@cms('discussions', 'discussions-settings')
def _discussions(call):
    return [call.entry(SETTINGS, 'settings.discussions', 'Настройки обсуждений', merge=True)]


# ---------------------------------------------------------------------------------------------------
# Studio: the course team


def _team_role(user, course_key):
    from common.djangoapps.student.roles import (  # pylint: disable=import-outside-toplevel
        CourseInstructorRole, CourseLimitedStaffRole, CourseStaffRole,
    )
    for role in (CourseInstructorRole, CourseStaffRole, CourseLimitedStaffRole):
        if role(course_key).has_user(user):
            return role.ROLE
    return None


def _team_before(call):
    user = user_by_identifier(call.kwargs.get('email'))
    return {'role': _team_role(user, call.course_key) if user else None}


@cms('course_team_handler', before=_team_before)
def _course_team(call):
    email = call.kwargs.get('email')
    target = user_by_identifier(email)
    if not email or target is None:
        return []
    old_role = call.before.get('role')
    new_role = _team_role(target, call.course_key)
    if old_role == new_role:
        return []
    if new_role is None:
        action, label = 'team.remove', 'Исключение из команды курса'
    elif old_role is None:
        action, label = 'team.add', 'Добавление в команду курса'
    else:
        action, label = 'team.role', 'Смена роли в команде курса'
    return [call.entry(TEAM, action, label, target_user=target, details={'changes': [{
        'name': 'role', 'label': 'Роль',
        'old': ROLES.get(old_role, old_role) or '—', 'new': ROLES.get(new_role, new_role) or '—',
    }]})]


# ---------------------------------------------------------------------------------------------------
# LMS: enrollments, team roles, grades, groups, certificates, reports


@lms('students_update_enrollment')
def _enrollment(call):
    enroll = call.get('action') == 'enroll'
    results = call.response_data.get('results', []) if isinstance(call.response_data, dict) else []
    identifiers = [item.get('identifier') for item in results if isinstance(item, dict) and item.get('identifier')]
    identifiers = identifiers or _split_identifiers(call.get('identifiers'))
    details = _identifiers_details(identifiers)
    if call.get('reason'):
        details['reason'] = call.get('reason')
    if _truthy(call.get('email_students')):
        details['notified'] = True
    return [call.entry(
        LEARNERS, 'learners.enroll' if enroll else 'learners.unenroll',
        'Запись на курс' if enroll else 'Отчисление с курса',
        target_user=user_by_identifier(identifiers[0]) if len(identifiers) == 1 else None, details=details,
    )]


@lms('register_and_enroll_students')
def _register_and_enroll(call):
    name = call.uploaded_file_name('students_list')
    return [call.entry(LEARNERS, 'learners.register', 'Регистрация и запись учащихся из CSV',
                       details={'file': name} if name else {})]


@lms('modify_access', 'update_forum_role_membership')
def _modify_access(call):
    role = call.get('rolename') or ''
    allow = call.get('action') == 'allow'
    target = user_by_identifier(call.get('unique_student_identifier'))
    role_label = ROLES.get(role, role)
    return [call.entry(
        TEAM, 'team.lms_allow' if allow else 'team.lms_revoke',
        f'Выдача роли «{role_label}»' if allow else f'Снятие роли «{role_label}»',
        target_user=target, details={} if target else {'identifiers': [call.get('unique_student_identifier')]},
    )]


@lms('bulk_beta_modify_access')
def _beta(call):
    add = call.get('action') == 'add'
    identifiers = _split_identifiers(call.get('identifiers'))
    return [call.entry(
        TEAM, 'team.beta_add' if add else 'team.beta_remove',
        'Добавление бета-тестеров' if add else 'Исключение бета-тестеров',
        target_user=user_by_identifier(identifiers[0]) if len(identifiers) == 1 else None,
        details=_identifiers_details(identifiers),
    )]


def _problem_entry(call, action, label, details=None):
    usage_key = usage_key_of(call.get('problem_to_reset') or call.get('url'))
    identifier = call.get('unique_student_identifier') or call.get('student')
    everyone = _truthy(call.get('all_students'))
    details = dict(details or {})
    if everyone:
        details['everyone'] = True
    target = None if everyone else user_by_identifier(identifier)
    if identifier and target is None and not everyone:
        details['identifiers'] = [identifier]
    return call.entry(
        LEARNERS, action, label, target_user=target, details=details,
        object_key=str(usage_key) if usage_key else '',
        object_label=block_label(block_info(usage_key)) if usage_key else '',
    )


@lms('reset_student_attempts', 'reset_student_attempts_for_entrance_exam')
def _reset_attempts(call):
    if _truthy(call.get('delete_module')):
        return [_problem_entry(call, 'learners.delete_state', 'Удаление ответов учащегося')]
    return [_problem_entry(call, 'learners.reset_attempts', 'Сброс попыток')]


@lms('rescore_problem', 'rescore_entrance_exam')
def _rescore(call):
    details = {'only_if_higher': True} if _truthy(call.get('only_if_higher')) else {}
    return [_problem_entry(call, 'learners.rescore', 'Перепроверка задачи', details)]


@lms('override_problem_score')
def _override(call):
    return [_problem_entry(call, 'learners.override_score', 'Изменение балла за задачу',
                           {'score': str(call.get('score') or '')})]


@lms('mark_student_can_skip_entrance_exam')
def _skip_entrance(call):
    return [_problem_entry(call, 'learners.skip_entrance_exam', 'Разрешение пропустить вступительный экзамен')]


@lms('change_due_date', 'reset_due_date')
def _due_date(call):
    details = {}
    if call.get('due_datetime'):
        details['due'] = call.get('due_datetime')
    if call.get('reason'):
        details['reason'] = call.get('reason')
    if call.name == 'change_due_date':
        return [_problem_entry(call, 'learners.extension', 'Продление срока сдачи', details)]
    return [_problem_entry(call, 'learners.extension_reset', 'Отмена продления срока', details)]


@lms('send_email')
def _send_email(call):
    try:
        targets = json.loads(call.get('send_to') or '[]')
    except ValueError:
        targets = [call.get('send_to')]
    details = {'to': [str(target) for target in targets]}
    if call.get('schedule'):
        details['schedule'] = call.get('schedule')
    subject = call.get('subject') or ''
    return [call.entry(LEARNERS, 'learners.email', 'Письмо учащимся',
                       object_label=f'«{subject}»'[:255] if subject else '', details=details)]


@lms('lms.djangoapps.instructor_task:modify-scheduled-bulk-email-messages')
def _scheduled_email(call):
    label = 'Удаление запланированного письма' if call.method == 'DELETE' else 'Правка запланированного письма'
    return [call.entry(LEARNERS, 'learners.email_schedule', label,
                       object_key=str(call.kwargs.get('schedule_id') or ''))]


def _cohort_name(call):
    from openedx.core.djangoapps.course_groups.models import CourseUserGroup  # pylint: disable=import-outside-toplevel
    cohort_id = call.kwargs.get('cohort_id')
    if not cohort_id:
        return {}
    name = CourseUserGroup.objects.filter(id=cohort_id).values_list('name', flat=True).first()
    return {'name': name} if name else {}


@lms('cohorts', 'api_cohorts:cohort_handler', before=_cohort_name)
def _cohort(call):
    name = call.get('name') or call.before.get('name') or ''
    if not call.kwargs.get('cohort_id'):
        action, label = 'groups.create', 'Создание группы'
    else:
        action, label = 'groups.edit', 'Правка группы'
    return [call.entry(LEARNERS, action, label, object_key=str(call.kwargs.get('cohort_id') or ''),
                       object_label=f'«{name}»' if name else '')]


@lms('add_to_cohort', 'remove_from_cohort', 'api_cohorts:cohort_users', before=_cohort_name)
def _cohort_users(call):
    name = call.before.get('name') or ''
    adding = call.name == 'add_to_cohort' or (call.name == 'cohort_users' and call.method == 'POST')
    identifiers = _split_identifiers(call.get('users') or call.get('username') or call.kwargs.get('username'))
    return [call.entry(
        LEARNERS, 'groups.add_users' if adding else 'groups.remove_user',
        'Добавление в группу' if adding else 'Исключение из группы',
        object_key=str(call.kwargs.get('cohort_id') or ''), object_label=f'«{name}»' if name else '',
        target_user=user_by_identifier(identifiers[0]) if len(identifiers) == 1 else None,
        details=_identifiers_details(identifiers) if len(identifiers) != 1 else {},
    )]


@lms('course_cohort_settings', 'api_cohorts:cohort_settings')
def _cohort_settings(call):
    return [call.entry(LEARNERS, 'groups.settings', 'Настройки групп', merge=True,
                       details={'enabled': call.get('is_cohorted')} if call.get('is_cohorted') is not None else {})]


@lms('add_users_to_cohorts', 'api_cohorts:cohort_users_csv')
def _cohorts_csv(call):
    name = call.uploaded_file_name('uploaded-file')
    return [call.entry(LEARNERS, 'groups.csv', 'Распределение по группам из CSV',
                       details={'file': name} if name else {})]


@lms('robbo_groups:cohort_invite', before=_cohort_name)
def _cohort_invite(call):
    label = {
        'issue': 'Новая ссылка-приглашение в группу',
        'enable': 'Ссылка-приглашение включена',
        'disable': 'Ссылка-приглашение выключена',
    }.get(call.get('action'), 'Ссылка-приглашение')
    name = call.before.get('name') or ''
    return [call.entry(LEARNERS, 'groups.invite', label, object_key=str(call.kwargs.get('cohort_id') or ''),
                       object_label=f'«{name}»' if name else '')]


@lms('robbo_groups:cohort_members', before=_cohort_name)
def _cohort_member(call):
    unenroll = call.get('action') == 'unenroll'
    name = call.before.get('name') or ''
    return [call.entry(
        LEARNERS, 'learners.unenroll' if unenroll else 'groups.remove_user',
        'Отчисление с курса' if unenroll else 'Исключение из группы',
        object_key=str(call.kwargs.get('cohort_id') or ''), object_label=f'группа «{name}»' if name else '',
        target_user=user_by_identifier(call.get('username')),
    )]


@lms('robbo_groups:cohort_delete', before=_cohort_name)
def _cohort_delete(call):
    name = call.before.get('name') or ''
    return [call.entry(LEARNERS, 'groups.delete', 'Удаление группы',
                       object_key=str(call.kwargs.get('cohort_id') or ''), object_label=f'«{name}»' if name else '')]


def _certificate_target(call):
    data = call.data if isinstance(call.data, dict) else {}
    identifier = data.get('user_name') or data.get('user_email') or data.get('user') or ''
    return user_by_identifier(identifier), identifier


@lms('enable_certificate_generation', 'start_certificate_generation', 'start_certificate_regeneration',
     'certificate_exception_view', 'generate_certificate_exceptions', 'generate_bulk_certificate_exceptions',
     'certificate_invalidation_view')
def _lms_certificates(call):
    if call.name == 'enable_certificate_generation':
        enabled = _truthy(call.get('certificates-enabled'))
        label = ('Самостоятельное получение сертификатов: включение' if enabled
                 else 'Самостоятельное получение сертификатов: выключение')
        return [call.entry(SETTINGS, 'settings.certificates_self', label)]
    if call.name in ('certificate_exception_view', 'certificate_invalidation_view'):
        target, identifier = _certificate_target(call)
        exception = call.name == 'certificate_exception_view'
        if call.method == 'DELETE':
            label = 'Исключение для сертификата: удаление' if exception else 'Восстановление сертификата'
        else:
            label = 'Исключение для сертификата: добавление' if exception else 'Аннулирование сертификата'
        return [call.entry(LEARNERS, 'learners.certificate', label, target_user=target,
                           details={} if target or not identifier else {'identifiers': [identifier]})]
    label = {
        'start_certificate_generation': 'Выдача сертификатов',
        'start_certificate_regeneration': 'Перевыпуск сертификатов',
        'generate_certificate_exceptions': 'Выдача сертификатов по исключениям',
        'generate_bulk_certificate_exceptions': 'Исключения для сертификатов из CSV',
    }[call.name]
    return [call.entry(LEARNERS, 'learners.certificates', label)]


ROBBO_CERTIFICATE_ACTIONS = {
    'add_honor_mode': 'Сертификаты: добавлен бесплатный режим',
    'remove_audit_mode': 'Сертификаты: убран режим без сертификата',
    'enrollments_to_honor': 'Сертификаты: учащиеся переведены в бесплатный режим',
    'enable_self_generation': 'Сертификаты: включено самостоятельное получение',
    'repair_display_behavior': 'Сертификаты: исправлен показ сертификатов',
}


@lms(*(f'robbo_certificates:{name}' for name in ROBBO_CERTIFICATE_ACTIONS))
def _robbo_certificates(call):
    return [call.entry(SETTINGS, f'settings.{call.name}', ROBBO_CERTIFICATE_ACTIONS[call.name])]


@lms(*(REPORT_VIEWS.get(name, name) for name in REPORTS))
def _report(call):
    if call.name in ('get_students_features', 'get_robbo_extended_students_features') and not call.kwargs.get('csv'):
        return []  # the table on the page, not a file
    return [call.entry(LEARNERS, 'learners.report', f'Отчёт «{REPORTS[call.name]}»')]


@lms('set_course_mode_price', 'course_modes_api:v1:course_modes_list', 'course_modes_api:v1:course_modes_detail')
def _course_modes(call):
    mode = call.kwargs.get('mode_slug') or call.get('mode_slug') or call.get('mode') or ''
    label = 'Режимы курса: удаление' if call.method == 'DELETE' else 'Режимы курса и цены'
    return [call.entry(SETTINGS, 'settings.modes', label, merge=True, object_label=mode)]


def _user_by_submission(uuid):
    if not uuid:
        return None
    try:
        from common.djangoapps.student.models import user_by_anonymous_id  # pylint: disable=import-outside-toplevel
        from submissions import api as submissions_api  # pylint: disable=import-outside-toplevel
        student_id = submissions_api.get_submission_and_student(uuid)['student_item']['student_id']
        return user_by_anonymous_id(student_id)
    except Exception:  # pylint: disable=broad-except
        return None


@lms('ora-staff-grader:update-grade')
def _ora_grade(call):
    usage_key = usage_key_of(call.request.GET.get('oraLocation'))
    if usage_key is None:
        return []
    return [call.entry(
        LEARNERS, 'learners.ora_grade', 'Оценка ответа', course_key=usage_key.course_key,
        object_key=str(usage_key), object_label=block_label(block_info(usage_key)),
        target_user=_user_by_submission(call.request.GET.get('submissionUUID')),
    )]


@lms('xblock_handler')
def _lms_xblock_handler(call):
    handler = call.kwargs.get('handler')
    labels = {'staff_assess': 'Оценка ответа', 'cancel_submission': 'Отмена ответа учащегося'}
    usage_key = call.usage_key
    if handler not in labels or usage_key is None:
        return []
    return [call.entry(
        LEARNERS, f'learners.ora_{handler}', labels[handler], course_key=usage_key.course_key,
        object_key=str(usage_key), object_label=block_label(block_info(usage_key)),
        target_user=_user_by_submission(call.get('submission_uuid')),
    )]


@lms('grades_api:v1:course_gradebook_bulk_update')
def _gradebook(call):
    rows = call.data if isinstance(call.data, list) else []
    user_ids = sorted({row.get('user_id') for row in rows if isinstance(row, dict) and row.get('user_id')})
    usage_keys = {usage_key_of(row.get('usage_id')) for row in rows if isinstance(row, dict)}
    blocks = sorted(block_label(block_info(key)) for key in usage_keys if key is not None)
    target = User.objects.filter(id=user_ids[0]).first() if len(user_ids) == 1 else None
    details = {'blocks': blocks[:MAX_IDENTIFIERS]}
    if target is None:
        details.update(_identifiers_details([
            username for username in User.objects.filter(id__in=user_ids).values_list('username', flat=True)
        ]))
    return [call.entry(LEARNERS, 'learners.gradebook', 'Изменение оценок в журнале', target_user=target,
                       details=details)]


@lms('bulk_grades:bulk_grades')
def _bulk_grades(call):
    name = call.uploaded_file_name('csv')
    return [call.entry(LEARNERS, 'learners.bulk_grades', 'Загрузка оценок из CSV',
                       details={'file': name} if name else {})]
