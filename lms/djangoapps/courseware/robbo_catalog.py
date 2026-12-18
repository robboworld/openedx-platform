# Copyright (C) 2024-2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# This file is part of the Robbo Open edX distribution. See NOTICE at repository root.

# pylint: disable=missing-docstring
"""
Robbo /courses page: hero copy, featured course metadata, and catalog stubs.

All learner-visible strings for this page are defined here (single edit point);
templates only interpolate context. Later these can be replaced by a translation
layer without changing Mako/SCSS structure.

Image files live in the comprehensive theme at:
  themes/robbo-theme/lms/static/images/catalog/<filename>
Referenced in templates via staticfiles path ``images/catalog/...``.

Slug → source assets (replace files under ``images/catalog/`` when refreshing art):
  mcu.png               ← MCU illustration (featured + «микроконтроллеры» stub)
  stub-postgres.png     ← Photoroom export (591×320; legacy featured fallback)
  featured-mcu.png      ← carve.photos no-bg preview 552×320 (PostgreSQL stub card)
  stub-mcu-advanced.png ← legacy filename (replaced by mcu.png in data)
  stub-freecad.png      ← carve.photos no-bg preview 552×320
  stub-linux.png        ← carve.photos no-bg preview 552×320
  stub-manipulators.png ← carve.photos no-bg preview 552×320
  stub-ai.png           ← carve.photos no-bg preview 552×320
  stub-python.png       ← Photoroom export 552×320
  stub-industrial.png   ← carve.photos no-bg preview 552×320
"""
from __future__ import annotations

import hashlib
import logging
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

from django.conf import settings
from django.core.cache import cache
from django.urls import reverse
from django.utils.translation import gettext as _
from opaque_keys import InvalidKeyError
from opaque_keys.edx.keys import CourseKey
from organizations import api as organizations_api
from organizations.exceptions import InvalidOrganizationException
from openedx.core.djangoapps.models.course_details import CourseDetails
from openedx.core.djangoapps.site_configuration import helpers as configuration_helpers
from openedx.core.djangolib.markup import HTML, Text
from xmodule.contentstore.content import StaticContent
from xmodule.contentstore.django import contentstore
from xmodule.exceptions import NotFoundError

from common.djangoapps.student.models import CourseEnrollment
from common.djangoapps.student.robbo_activation import activation_required
from common.djangoapps.student.roles import GlobalStaff

log = logging.getLogger(__name__)


def user_can_see_robbo_instructor_catalog(user) -> bool:
    """
    True only for platform superuser or global staff (GlobalStaff).

    Course-team roles (instructor/staff on a course) do not see the hidden catalog block.
    """
    if user is None or not user.is_authenticated:
        return False
    if getattr(user, 'is_superuser', False):
        return True
    return GlobalStaff().has_user(user)


def user_can_see_robbo_studio_header_link(user) -> bool:
    """Superuser or global staff only (same as hidden catalog block)."""
    return user_can_see_robbo_instructor_catalog(user)


def user_can_see_robbo_lms_header_link(user) -> bool:
    """«LMS» pill in the Studio header: the same audience as the «Студия» pill in LMS headers."""
    return user_can_see_robbo_studio_header_link(user)


def get_robbo_studio_root_url() -> str:
    """
    CMS / Studio base URL from site config or LMS settings (Tutor ``CMS_ROOT_URL`` / ``CMS_BASE``).
    """
    url = configuration_helpers.get_value(
        'CMS_ROOT_URL',
        getattr(settings, 'CMS_ROOT_URL', None),
    )
    if url:
        return str(url).rstrip('/')

    cms_base = getattr(settings, 'CMS_BASE', None)
    if not cms_base:
        return ''

    if str(cms_base).startswith(('http://', 'https://')):
        return str(cms_base).rstrip('/')

    use_https = configuration_helpers.get_value(
        'ENABLE_HTTPS',
        settings.FEATURES.get('ENABLE_HTTPS', False),
    )
    scheme = 'https' if use_https else 'http'
    return f'{scheme}://{cms_base}'.rstrip('/')


def get_robbo_instructor_catalog_banner(course_count: int = 0) -> Dict[str, Any]:
    """
    Copy for the instructor-only section divider on /courses.

    See docs/design/robbo-courses-catalog-instructor-banner.md for layout spec.
    """
    label = 'Ниже расположены курсы, которые видят только персонал платформы'
    label_html = Text('Ниже расположены курсы, которые видят только {accent}').format(
        accent=_build_instructor_tip_accent_html(),
    )
    return {
        'label': label,
        'label_html': label_html,
    }


def _build_instructor_tip_accent_html() -> HTML:
    """«персонал платформы» with hover/focus tooltip."""
    return HTML(
        '<div class="robbo-courses-catalog__instructor-tip">'
        '<span class="robbo-courses-catalog__instructor-tip-anchor" '
        'tabindex="0" role="button" '
        'aria-label="Подсказка: кто видит скрытый каталог" '
        'aria-describedby="robbo-instructor-role-tip">'
        '<span class="robbo-courses-catalog__instructor-bar-accent">персонал платформы</span>'
        '<span class="robbo-courses-catalog__instructor-tip-icon" aria-hidden="true">'
        '<svg class="robbo-courses-catalog__instructor-tip-icon-svg" width="14" height="14" '
        'viewBox="0 0 16 16" focusable="false" xmlns="http://www.w3.org/2000/svg">'
        '<circle cx="8" cy="8" r="7" stroke="currentColor" stroke-width="1.5" fill="none"/>'
        '<path d="M8 7.1V11" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/>'
        '<circle cx="8" cy="4.9" r="0.9" fill="currentColor"/>'
        '</svg>'
        '</span>'
        '</span>'
        '<div id="robbo-instructor-role-tip" role="tooltip" '
        'class="robbo-courses-catalog__instructor-tip-popup">'
        '<p class="robbo-courses-catalog__instructor-tip-heading">'
        'Кто видит этот блок'
        '</p>'
        '<ul class="robbo-courses-catalog__instructor-tip-list">'
        '<li>Администратор</li>'
        '<li>Персонал образовательной платформы (глобальный staff)</li>'
        '</ul>'
        '</div>'
        '</div>'
    )


def get_robbo_instructor_catalog_courses(public_courses_list: list) -> List[Any]:
    """
    Published, non-archived site courses hidden from the learner catalog.

    ``CourseOverview`` only includes published runs. Courses already shown in the public
    grid above are excluded to avoid duplicate cards.
    """
    from lms.djangoapps.branding import get_visible_courses  # pylint: disable=import-outside-toplevel

    public_ids = {course.id for course in public_courses_list}
    return [
        course for course in get_visible_courses(active_only=True)
        if course.id not in public_ids
    ]


def get_robbo_courses_account_banners(request) -> Dict[str, Any]:
    """
    Page-top and featured-card notices for /courses (parity with learner dashboard patterns).

    - Anonymous: prompt to sign in / register (two placements: banner + featured line).
    - Authenticated, inactive: email activation copy (banner + «Требуется активация…» on card).
    """
    user = getattr(request, 'user', None)
    if user is None or (user.is_authenticated and user.is_active):
        return {
            'mode': 'none',
            'top_title': '',
            'top_body': None,
            'featured_line': '',
        }

    platform_name = configuration_helpers.get_value('platform_name', settings.PLATFORM_NAME)
    next_path = request.get_full_path() or '/courses'
    query = urlencode({'next': next_path})
    signin_url = f'{reverse("signin_user")}?{query}'
    register_url = f'{reverse("register_user")}?{query}'

    if not user.is_authenticated:
        top_body = Text(
            'Чтобы получить полный доступ к каталогу, {signin} или {register}.'
        ).format(
            signin=HTML(
                '<a class="robbo-courses-catalog__account-banner-link" href="{u}">войдите</a>'
            ).format(u=signin_url),
            register=HTML(
                '<a class="robbo-courses-catalog__account-banner-link" href="{u}">зарегистрируйтесь</a>'
            ).format(u=register_url),
        )
        return {
            'mode': 'anonymous',
            'top_title': 'Войдите или зарегистрируйтесь',
            'top_body': top_body,
            'featured_line': 'Для полного доступа к курсу войдите в учётную запись.',
        }

    activation_email_support_link = (
        configuration_helpers.get_value(
            'ACTIVATION_EMAIL_SUPPORT_LINK', settings.ACTIVATION_EMAIL_SUPPORT_LINK
        )
        or settings.SUPPORT_SITE_LINK
    )
    top_body = Text(
        'Проверьте почту {email_start}{email}{email_end} — мы отправили ссылку для активации '
        'учётной записи «{platform}». Если письма нет, загляните в «Спам» или '
        '{link_start}напишите в поддержку{link_end}.'
    ).format(
        email_start=HTML('<strong>'),
        email_end=HTML('</strong>'),
        email=user.email,
        platform=platform_name,
        link_start=HTML(
            '<a class="robbo-courses-catalog__account-banner-link" target="_blank" rel="noopener" '
            'href="{u}">'
        ).format(u=activation_email_support_link),
        link_end=HTML('</a>'),
    )
    return {
        'mode': 'inactive',
        'top_title': 'Активируйте свою учётную запись!',
        'top_body': top_body,
        'featured_line': 'Требуется активация для полного доступа',
        'resend': get_activation_resend(user),
        'enroll_blocked': activation_required(user),
    }


def get_activation_resend(user) -> Dict[str, str]:
    """Button that sends the activation email once more (``_robbo_resend_activation.html``)."""
    return {
        'url': reverse('send_account_activation_email'),
        'label': 'Отправить письмо ещё раз',
        'sending': 'Отправляем…',
        'sent': f'Письмо отправлено на {user.email}. Обычно оно приходит за пару минут.',
        'error': 'Не получилось отправить письмо. Попробуйте ещё раз через минуту.',
    }


def get_robbo_catalog_hero() -> dict:
    """Empty hero shell on /courses (intro copy lives in the about block below)."""
    return {
        'heading': '',
        'lede': '',
    }


def get_robbo_catalog_about() -> Dict[str, Any]:
    """«О компании» block in guest homepage hero (right column)."""
    return {
        'title': 'О компании',
        'tagline': 'Открытые технологии будущего',
        'stats': [
            {'value': '19', 'label': 'лет на рынке'},
            {'value': '44', 'label': 'стран мира'},
        ],
        'intro': (
            'Уже 19 лет мы внедряем технологии на базе открытого кода (Open Source), развиваем '
            'робототехнику и занимаемся системной интеграцией сложных инженерных систем. Наши '
            'продукты и методики востребованы в '
        ),
        'intro_accent': '44 странах мира',
        'highlights': [
            {
                'label': 'Институты развития:',
                'text': 'лидерский проект АСИ, Лидер НТИ, резидент «Сколково» и кластера «Ломоносов».',
            },
            {
                'label': 'При поддержке:',
                'text': 'Минпромторг, Минцифры, Минобрнауки, Минэкономразвития.',
            },
        ],
    }


def get_robbo_catalog_stubs() -> List[Dict[str, Any]]:
    """Eight placeholder courses: notify button is wired in JS to data-stub-id."""
    return [
        {
            'id': 'mcu-advanced',
            'title': _('Russian microcontrollers: advanced level'),
            'description': _(
                'In-depth study of domestic chip architecture and building complex automation '
                'systems on top of it. Device development skills tailored to local components.'
            ),
            'image': 'mcu.png',
            'notify_label': 'Сообщить об открытии',
        },
        {
            'id': 'postgres',
            'title': _('PostgreSQL: working with databases'),
            'description': _(
                'Relational database design and advanced queries for large datasets. '
                'Administration and performance tuning in PostgreSQL.'
            ),
            'image': 'featured-mcu.png',
            'notify_label': 'Сообщить об открытии',
        },
        {
            'id': 'freecad',
            'title': _('Design in FreeCAD'),
            'description': _(
                'Parametric 3D modeling for precise parts and assemblies. Technical documentation '
                'and production-ready models in open-source CAD.'
            ),
            'image': 'stub-freecad.png',
            'notify_label': 'Сообщить об открытии',
        },
        {
            'id': 'linux-admin',
            'title': _('Linux system administration'),
            'description': _(
                'Deploy and maintain Linux servers: access control and network security. '
                'Shell and automation skills for reliable IT infrastructure.'
            ),
            'image': 'stub-linux.png',
            'notify_label': 'Сообщить об открытии',
        },
        {
            'id': 'manipulators',
            'title': _('Industrial manipulator programming'),
            'description': _(
                'Motion algorithms and control logic for robotic arms on production lines. '
                'Interfaces and machine vision in robotics.'
            ),
            'image': 'stub-manipulators.png',
            'notify_label': 'Сообщить об открытии',
        },
        {
            'id': 'ai-production',
            'title': _('AI in manufacturing processes'),
            'description': _(
                'Neural networks and analytics to predict equipment wear and optimize output. '
                'Machine learning to improve plant efficiency.'
            ),
            'image': 'stub-ai.png',
            'notify_label': 'Сообщить об открытии',
        },
        {
            'id': 'python',
            'title': _('Python programming'),
            'description': _(
                'Application software and scripts in a widely used language for engineering tasks. '
                'From syntax basics to data tooling and service integration.'
            ),
            'image': 'stub-python.png',
            'notify_label': 'Сообщить об открытии',
        },
        {
            'id': 'industrial-controllers',
            'title': _('Domestic industrial controllers'),
            'description': _(
                'How local PLCs work and how to program them for industrial plants. '
                'Practical skills for reliable process automation (ICS/SCADA).'
            ),
            'image': 'stub-industrial.png',
            'notify_label': 'Сообщить об открытии',
        },
    ]


def _pick_featured_course(courses_list: list) -> Optional[Any]:
    """
    Use the first course in ``courses_list`` (same order as the view: sorted by start date or
    announcement). Optional ``ROBBO_CATALOG_FEATURED_COURSE_ID`` overrides when set and found.
    """
    if not courses_list:
        return None
    course_id = getattr(settings, 'ROBBO_CATALOG_FEATURED_COURSE_ID', None)
    if course_id:
        try:
            key = CourseKey.from_string(course_id)
        except InvalidKeyError:
            key = None
        if key is not None:
            for course in courses_list:
                if getattr(course, 'id', None) == key:
                    return course
            # Wrong id in settings: fall back to first available course in list.
    return courses_list[0]


def _absolute_url(request, path: str) -> str:
    if request and hasattr(request, 'build_absolute_uri') and path.startswith('/'):
        return request.build_absolute_uri(path)
    return path


CATALOG_PLACEHOLDER_IMAGE_URL = '/theming/asset/images/no_course_image.png'
CATALOG_IMAGE_MISSING_CACHE_TTL = 10 * 60


def _course_asset_is_missing(url: str) -> bool:
    """
    True when ``url`` is a course asset path (``/asset-v1:...``) with no file in the contentstore.

    Studio sets ``course_image`` to ``images_course_image.jpg`` for every new course but never
    uploads that file, so the card ``<img>`` got a 404 (Firefox: NS_BINDING_ABORTED in the console)
    before ``onerror`` swapped in the placeholder. Cached per URL: a new course image gets a new
    file name, and a file uploaded under the default name shows up after the TTL.
    """
    path = (url or '').split('?', 1)[0]
    __, path = StaticContent.parse_versioned_asset_path(path)
    if not path.startswith(('/asset-v1:', '/c4x/')):
        return False

    cache_key = 'robbo:catalog_image_missing:v1:' + hashlib.md5(path.encode('utf-8')).hexdigest()
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    try:
        asset_key = StaticContent.get_location_from_path(path)
    except InvalidKeyError:
        return False
    if asset_key is None:
        return False
    try:
        contentstore().get_attrs(asset_key)
        missing = False
    except NotFoundError:
        missing = True
    except Exception:  # pylint: disable=broad-except
        log.warning('Catalog: could not check course image %s', path, exc_info=True)
        return False
    cache.set(cache_key, missing, CATALOG_IMAGE_MISSING_CACHE_TTL)
    return missing


def course_image_or_placeholder(url: str) -> str:
    """``url``, or the placeholder when it is a course asset whose file is not in the course's Files."""
    if _course_asset_is_missing(url):
        return CATALOG_PLACEHOLDER_IMAGE_URL
    return url


def course_org_display_name(course) -> str:
    """
    The organization as learners read it on the course about page. The org of a course key is Latin
    only (ROBBO), so: the course's own «Course Organization Display String» (Studio, Advanced
    Settings); else the organization's name in the LMS admin (Organizations, e.g. «РОББО»); else the
    org itself. The admin name is also what certificates print as the organization.
    """
    own = (getattr(course, 'display_organization', None) or '').strip()
    if own:
        return own
    org = course.id.org
    try:
        name = (organizations_api.get_organization_by_short_name(org).get('name') or '').strip()
    except InvalidOrganizationException:
        name = ''
    return name or org


def _catalog_course_image_url(course) -> str:
    """
    Thumbnail for catalog cards; ``get_courses`` returns ``CourseOverview`` instances.

    A course image whose file is not in the course's Files gives the placeholder right away.
    """
    image_urls = getattr(course, 'image_urls', None)
    if image_urls:
        url = (
            image_urls.get('small')
            or image_urls.get('large')
            or image_urls.get('raw')
            or ''
        )
    else:
        url = getattr(course, 'course_image_url', '') or (
            settings.STATIC_URL + settings.DEFAULT_COURSE_ABOUT_IMAGE_URL
        )
    return course_image_or_placeholder(url)


def _catalog_course_uses_placeholder_image(course) -> bool:
    """True when the card will show the platform default / missing-course artwork."""
    raw = (_catalog_course_image_url(course) or '').strip()
    if not raw:
        return True

    path = raw.split('?', 1)[0].rstrip('/')
    if path.endswith('no_course_image.png'):
        return True

    default = (settings.STATIC_URL + settings.DEFAULT_COURSE_ABOUT_IMAGE_URL).rstrip('/')
    return path == default or path.endswith(default.lstrip('/'))


def build_robbo_catalog_course_cards(
    request,
    courses_list: list,
    as_new_learner: bool = False,
) -> List[Dict[str, Any]]:
    """
    Catalog grid cards for courses visible on /courses (same list as ``get_courses`` in the view).

    ``as_new_learner``: cards as a learner who is not enrolled yet sees them, without the current
    user's enrollment, progress and enroll-on-click (course card preview, ``robbo_card_preview``).
    """
    from lms.djangoapps.courseware.robbo_course_progress import get_cached_courses_progress  # pylint: disable=import-outside-toplevel
    from openedx.features.course_experience import course_home_url  # pylint: disable=import-outside-toplevel

    cards: List[Dict[str, Any]] = []
    user = getattr(request, 'user', None) if request else None
    # Robbo: accounts without a confirmed email have their courses too, they only cannot enroll.
    is_learner = not as_new_learner and user is not None and user.is_authenticated

    enrolled_ids = set()
    progress_by_course: Dict[Any, Optional[Dict[str, int]]] = {}
    progress_pending = set()
    if is_learner and courses_list:
        enrolled_ids = set(
            CourseEnrollment.objects.filter(
                user=user, is_active=True, course_id__in=[course.id for course in courses_list],
            ).values_list('course_id', flat=True)
        )
        # Only the cached progress: the rest follows the cards (robbo_courses_catalog.js asks
        # /api/learner_home/robbo_progress), so building a course tree no longer holds the page.
        progress_by_course, missing = get_cached_courses_progress(
            user, [course for course in courses_list if course.id in enrolled_ids]
        )
        progress_pending = set(missing)

    for course in courses_list:
        title = course.display_name_with_default
        short = (getattr(course, 'short_description', None) or '').strip()
        if not short:
            short = get_course_excerpt_from_overview(course)
        short = _normalize_catalog_course_description(short)

        cta_url = _absolute_url(request, course_home_url(course.id))
        image_url = _absolute_url(request, _catalog_course_image_url(course))
        about_url = _absolute_url(request, reverse('about_course', args=[str(course.id)]))
        is_image_placeholder = _catalog_course_uses_placeholder_image(course)

        card: Dict[str, Any] = {
            'course_id': str(course.id),
            'title': title,
            'description': short,
            'image_url': image_url,
            'image_alt': title,
            'is_image_placeholder': is_image_placeholder,
            'about_url': about_url,
            'cta_url': cta_url,
            'cta_label': 'Записаться',
        }
        card.update(_course_card_meta(course))

        if is_learner:
            if course.id in enrolled_ids:
                card['is_enrolled'] = True
                card['cta_label'] = 'Продолжить обучение'
                progress = progress_by_course.get(course.id)
                if progress and progress['percent'] > 0:
                    card['progress_percent'] = progress['percent']
                elif course.id in progress_pending:
                    card['progress_pending'] = True
            elif not activation_required(user):
                card['cta_enroll'] = True
                card['change_enrollment_url'] = reverse('change_enrollment')

        cards.append(card)

    return cards


def _guest_course_price_offer(course) -> Dict[str, Any]:
    """Price badge and register CTA copy for guest landing cards."""
    from common.djangoapps.course_modes.models import CourseMode  # pylint: disable=import-outside-toplevel
    from lms.djangoapps.robbo_payments.utils import format_checkout_price_display  # pylint: disable=import-outside-toplevel

    verified = CourseMode.verified_mode_for_course(course.id)
    if verified and int(verified.min_price) > 0:
        price_display = format_checkout_price_display(verified.min_price, verified.currency)
        return {
            'cta_label': f'Записаться — {price_display}',
        }
    return {
        'cta_label': 'Записаться бесплатно',
    }


def _guest_course_register_cta(request, course, about_path: str) -> Dict[str, Any]:
    """Per-course registration URL (next = course about page) for anonymous guests."""
    offer = _guest_course_price_offer(course)
    next_url = _absolute_url(request, about_path)
    register_path = reverse('register_user') + '?' + urlencode({'next': next_url})
    return {
        'cta_url': _absolute_url(request, register_path),
        'cta_label': offer['cta_label'],
        'show_about_link': True,
    }


def build_robbo_guest_homepage_course_cards(
    request,
    courses_list: list,
) -> List[Dict[str, Any]]:
    """
    Guest landing (/) course cards: register CTA per course (next = about page).
    """
    from openedx.features.course_experience import course_home_url  # pylint: disable=import-outside-toplevel

    cards: List[Dict[str, Any]] = []
    user = getattr(request, 'user', None) if request else None
    is_authenticated = user is not None and user.is_authenticated

    for course in courses_list:
        title = course.display_name_with_default
        short = (getattr(course, 'short_description', None) or '').strip()
        if not short:
            short = get_course_excerpt_from_overview(course)
        short = _normalize_guest_course_description(short)

        about_path = reverse('about_course', args=[str(course.id)])
        about_url = _absolute_url(request, about_path)
        image_url = _absolute_url(request, _catalog_course_image_url(course))

        card: Dict[str, Any] = {
            'course_id': str(course.id),
            'title': title,
            'description': short,
            'image_url': image_url,
            'image_alt': title,
            'is_image_placeholder': _catalog_course_uses_placeholder_image(course),
            'about_url': about_url,
        }
        card.update(_course_card_meta(course))
        card['teaser'] = _guest_card_teaser(short)

        if is_authenticated:
            card.update({
                'cta_url': _absolute_url(request, course_home_url(course.id)),
                'cta_label': 'Начать обучение',
                'show_about_link': False,
            })
        else:
            card.update(_guest_course_register_cta(request, course, about_path))

        cards.append(card)

    return cards


def _guest_card_teaser(text: str, max_len: int = 96) -> str:
    """One-line teaser for compact landing cards."""
    snippet = _normalize_guest_course_description(text)
    if not snippet:
        return ''
    return _ellipsize(snippet, max_len)


_GUEST_COURSE_DESC_BOILERPLATE = (
    'about this course',
    'include your long course description here',
    'include your course description here',
    'enter short description',
    'вставьте здесь подробное описание курса',
    'это второй абзац подробного описания',
)

# Default Open edX overview / short_description placeholder (catalog cards).
_CATALOG_DEFAULT_DESC_PREFIX = 'about this course include your long course'


def _normalize_catalog_course_description(text: str) -> str:
    """Drop Open edX placeholder copy from catalog and guest landing cards."""
    snippet = (text or '').strip()
    if not snippet:
        return ''
    lowered = snippet.lower()
    if lowered.startswith(_CATALOG_DEFAULT_DESC_PREFIX):
        return ''
    for phrase in _GUEST_COURSE_DESC_BOILERPLATE:
        if phrase in lowered:
            return ''
    return snippet


def _normalize_guest_course_description(text: str) -> str:
    """Drop Open edX placeholder copy from guest landing cards."""
    return _normalize_catalog_course_description(text)


def _course_card_meta(course) -> Dict[str, str]:
    """Start date for catalog and guest landing cards (single-line meta row)."""
    meta: Dict[str, str] = {}

    advertised_start = getattr(course, 'advertised_start', None)
    if advertised_start:
        meta['start_label'] = f'Старт: {advertised_start}'
    else:
        start = getattr(course, 'start', None)
        if start is not None:
            meta['start_label'] = f'Старт: {start.strftime("%d.%m.%Y")}'

    return meta


def build_robbo_catalog_featured(
    request,
    courses_list: list,
) -> Optional[Dict[str, Any]]:
    """
    Build context for the featured (real) course: CTA points to MFE / LMS course home.
    """
    from openedx.features.course_experience import course_home_url  # pylint: disable=import-outside-toplevel

    course = _pick_featured_course(courses_list)
    if not course:
        return None

    image_filename = getattr(settings, 'ROBBO_CATALOG_FEATURED_IMAGE', 'mcu.png')
    title = course.display_name_with_default
    short = (getattr(course, 'short_description', None) or '').strip()
    if not short:
        short = get_course_excerpt_from_overview(course)
    short = _normalize_catalog_course_description(short)
    if not short:
        short = _(
            'Hands-on course on Russian microcontrollers: architecture, localization, and '
            'porting scenarios from open and proprietary peripherals.'
        )

    cta_url = course_home_url(course.id)
    if request and hasattr(request, 'build_absolute_uri') and cta_url.startswith('/'):
        cta_url = request.build_absolute_uri(cta_url)

    featured: Dict[str, Any] = {
        'course_id': str(course.id),
        'title': title,
        'description': short,
        'cta_url': cta_url,
        'cta_label': 'Начать обучение',
        'image': image_filename,
        'image_alt': title,
    }

    # Enroll-on-click: active users who are not yet enrolled POST to change_enrollment (see catalog JS).
    user = getattr(request, 'user', None) if request else None
    if user is not None and user.is_authenticated and user.is_active:
        if not CourseEnrollment.is_enrolled(user, course.id):
            featured['cta_enroll'] = True
            featured['change_enrollment_url'] = reverse('change_enrollment')

    return featured


CATALOG_EXCERPT_CACHE_TTL = 24 * 60 * 60


def get_course_excerpt_from_overview(course) -> str:
    """
    Use overview HTML from the course About page if set.

    Reads only the ``overview`` About item (``CourseDetails.fetch`` loads the whole course and
    ~13 About items) and caches the snippet until the course is republished.
    """
    modified = getattr(course, 'modified', None)
    cache_key = 'robbo:catalog_excerpt:v2:' + hashlib.md5(
        f'{course.id}|{modified.isoformat() if modified else "-"}'.encode('utf-8')
    ).hexdigest()
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    try:
        overview = CourseDetails.fetch_about_attribute(course.id, 'overview')
    except Exception:  # pylint: disable=broad-except
        return ''
    snippet = _html_to_snippet(str(overview), max_len=500) if overview else ''
    cache.set(cache_key, snippet, CATALOG_EXCERPT_CACHE_TTL)
    return snippet


def _ellipsize(text: str, max_len: int) -> str:
    """Cut at a word boundary; no «.…» when the cut falls on the end of a sentence."""
    if len(text) <= max_len:
        return text
    cut = text[:max_len]
    if ' ' in cut:
        cut = cut.rsplit(' ', 1)[0]
    return cut.rstrip(' .,;:!?…–—-') + '…'


def _html_to_snippet(html: str, max_len: int) -> str:
    """
    Plain text of the overview without its section headings: «Об этом курсе» read as the first
    words of the description on the card.
    """
    import re  # pylint: disable=import-outside-toplevel
    from html import unescape  # pylint: disable=import-outside-toplevel

    def plain(markup):
        return unescape(' '.join(re.sub(r'<[^>]+>', ' ', markup).split()))

    body = re.sub(r'<h([1-6])\b[^>]*>.*?</h\1\s*>', ' ', html, flags=re.IGNORECASE | re.DOTALL)
    return _ellipsize(plain(body) or plain(html), max_len)
