# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution (curator chat). See NOTICE at repository root.
"""
Curator chat: who may write and answer, the queue, the notifications (once per question and per
unread answer), the list of curators, the course tab and the instructor dashboard tab.
"""

from unittest import mock

from django.core.cache import cache
from django.test import RequestFactory
from django.urls import reverse

from common.djangoapps.student.models import CourseEnrollment
from common.djangoapps.student.roles import CourseInstructorRole, CourseStaffRole
from common.djangoapps.student.tests.factories import TEST_PASSWORD, UserFactory
from lms.djangoapps.robbo_curator_chat import access, chat
from lms.djangoapps.robbo_curator_chat.models import CourseCurator, CuratorMessage, CuratorThread
from lms.djangoapps.robbo_curator_chat.tabs import CuratorChatTab
from lms.djangoapps.robbo_curator_chat.views import dashboard_section
from openedx.core.djangolib.testing.utils import skip_unless_lms
from xmodule.modulestore.tests.django_utils import SharedModuleStoreTestCase
from xmodule.modulestore.tests.factories import BlockFactory, CourseFactory

NOTIFY = 'openedx.core.djangoapps.notifications.robbo_events.notify'


@skip_unless_lms
class CuratorChatTest(SharedModuleStoreTestCase):
    """The whole conversation through the pages."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.course = CourseFactory.create(display_name='Роботы')
        chapter = BlockFactory.create(parent=cls.course, category='chapter', display_name='Раздел')
        sequential = BlockFactory.create(parent=chapter, category='sequential', display_name='Подраздел')
        cls.unit = BlockFactory.create(parent=sequential, category='vertical', display_name='Задание 2')
        cls.other_course = CourseFactory.create()

    def setUp(self):
        super().setUp()
        cache.clear()
        self.learner = UserFactory.create()
        CourseEnrollment.enroll(self.learner, self.course.id)
        self.admin = UserFactory.create()  # course admin
        CourseInstructorRole(self.course.id).add_users(self.admin)
        self.staff = UserFactory.create()
        CourseStaffRole(self.course.id).add_users(self.staff)
        self.stranger = UserFactory.create()
        self.learner_url = reverse('robbo_curator_chat:learner', kwargs={'course_id': str(self.course.id)})
        access.set_enabled(self.course.id, True, self.admin)  # off by default
        patcher = mock.patch(NOTIFY)
        self.notify = patcher.start()
        self.addCleanup(patcher.stop)

    def login(self, user):
        self.client.logout()
        self.client.login(username=user.username, password=TEST_PASSWORD)

    def ask(self, text='Не понимаю задание', block=''):
        self.login(self.learner)
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(self.learner_url, {'text': text, 'block': block})

    def thread(self):
        return CuratorThread.objects.get(course_key=self.course.id, learner=self.learner)

    def thread_url(self):
        return reverse('robbo_curator_chat:thread', kwargs={'course_id': str(self.course.id), 'thread_id': self.thread().id})

    def answer(self, user, text='Посмотри пример', **extra):
        self.login(user)
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(self.thread_url(), {'action': 'reply', 'text': text, **extra})

    def sent(self, notification_type):
        return [call.args for call in self.notify.call_args_list if call.args[3] == notification_type]

    def test_question_with_block_goes_to_whole_team(self):
        response = self.ask(block=str(self.unit.location))
        assert response.status_code == 302
        message = CuratorMessage.objects.get()
        assert (message.text, message.block_key, message.block_label) == (
            'Не понимаю задание', str(self.unit.location), 'Задание 2')
        assert self.thread().waiting
        [(user_ids, course_key, app, _type, context, url)] = self.sent(chat.QUESTION_TYPE)
        assert set(user_ids) == {self.admin.id, self.staff.id}
        assert app == 'learner_progress'
        assert context['question'] == 'Не понимаю задание'
        assert url.endswith(self.thread_url())

    def test_one_notification_per_waiting_question(self):
        self.ask('Первый')
        self.ask('Второй')
        assert len(self.sent(chat.QUESTION_TYPE)) == 1
        self.answer(self.admin)
        self.ask('Третий')
        assert len(self.sent(chat.QUESTION_TYPE)) == 2

    def test_block_of_another_course_or_garbage_is_dropped(self):
        other = str(self.other_course.location).replace('type@course', 'type@vertical')
        for block in (other, 'not-a-key', str(self.course.location)):
            self.ask(block=block)
        assert not CuratorMessage.objects.exclude(block_key='').exists()

    def test_unencoded_plus_in_block_key(self):
        self.login(self.learner)
        response = self.client.get(self.learner_url + '?block=' + str(self.unit.location))
        assert 'Задание 2' in response.content.decode()

    def test_empty_and_long_messages_are_refused(self):
        self.ask('   ')
        self.ask('я' * 4001)
        assert not CuratorMessage.objects.exists()

    def test_rate_limit(self):
        for number in range(chat.RATE_LIMIT + 3):
            self.ask(f'Вопрос {number}')
        assert CuratorMessage.objects.count() == chat.RATE_LIMIT

    def test_not_enrolled_cannot_write(self):
        self.login(self.stranger)
        assert self.client.post(self.learner_url, {'text': 'Привет'}).status_code == 404
        assert 'robbo-cc-form' not in self.client.get(self.learner_url).content.decode()

    def test_answer_notifies_learner_once_until_seen(self):
        self.ask()
        self.answer(self.staff, 'Первый ответ')
        self.answer(self.staff, 'Дополнение')
        assert len(self.sent(chat.ANSWER_TYPE)) == 1
        assert not self.thread().waiting
        self.login(self.learner)
        content = self.client.get(self.learner_url).content.decode()
        assert 'Первый ответ' in content and 'Дополнение' in content
        self.answer(self.staff, 'Ещё')
        [(user_ids, *_rest)] = self.sent(chat.ANSWER_TYPE)[1:]
        assert user_ids == [self.learner.id]

    def test_close_and_learner_reopens(self):
        self.ask()
        self.answer(self.admin, 'Готово', close='1')
        thread = self.thread()
        assert thread.closed and not thread.waiting
        self.ask('Ещё вопрос')
        thread = self.thread()
        assert not thread.closed and thread.waiting

    def test_learner_and_stranger_cannot_open_a_thread_page(self):
        self.ask()
        for user in (self.learner, self.stranger):
            self.login(user)
            assert self.client.get(self.thread_url()).status_code == 404
        self.login(UserFactory.create(is_staff=True))
        assert self.client.get(self.thread_url()).status_code == 200

    def test_chosen_curators(self):
        self.login(self.admin)
        url = reverse('robbo_curator_chat:curators', kwargs={'course_id': str(self.course.id)})
        self.client.post(url, {'curator': [str(self.staff.id), str(self.stranger.id)]})
        assert access.chosen_ids(self.course.id) == {self.staff.id}
        self.ask()
        [(user_ids, *_rest)] = self.sent(chat.QUESTION_TYPE)
        assert set(user_ids) == {self.staff.id}
        # the admin edits the list but does not read the questions any more
        self.login(self.admin)
        assert self.client.get(self.thread_url()).status_code == 404

    def test_curators_list_only_for_admins(self):
        url = reverse('robbo_curator_chat:curators', kwargs={'course_id': str(self.course.id)})
        self.login(self.staff)
        assert self.client.post(url, {'curator': [str(self.staff.id)]}).status_code == 404
        assert not CourseCurator.objects.exists()

    def test_platform_staff_can_choose_only_themselves_outside_team(self):
        manager = UserFactory.create(is_staff=True)
        other = UserFactory.create(is_staff=True)
        request = RequestFactory().get('/')
        request.user = manager
        checkbox = f'name="curator" value="{manager.id}"'
        html = dashboard_section(request, self.course.id)['robbo_html']
        assert html.count(checkbox) == 1
        assert f'name="curator" value="{other.id}"' not in html
        assert access.curator_ids(self.course.id) == {self.admin.id, self.staff.id}

        self.login(manager)
        url = reverse('robbo_curator_chat:curators', kwargs={'course_id': str(self.course.id)})
        response = self.client.post(url, {'curator': [manager.id, other.id, self.stranger.id]})
        assert response.status_code == 302
        assert CourseCurator.objects.get(course_key=self.course.id).user_id == manager.id
        assert manager.id not in access.team_ids(self.course.id)
        assert f'{checkbox} checked' in dashboard_section(request, self.course.id)['robbo_html']
        self.ask()
        [(user_ids, *_rest)] = self.sent(chat.QUESTION_TYPE)
        assert set(user_ids) == {manager.id}

    def test_superuser_can_opt_in_and_course_admin_can_manage_existing_selection(self):
        manager = UserFactory.create(is_staff=False, is_superuser=True)
        key = self.course.id
        assert access.set_curators(key, [manager.id], self.admin) == set()
        assert access.set_curators(key, [manager.id], manager) == {manager.id}
        request = RequestFactory().get('/')
        request.user = self.admin
        html = dashboard_section(request, key)['robbo_html']
        assert f'name="curator" value="{manager.id}" checked' in html
        access.set_curators(key, [manager.id, self.staff.id], self.admin)
        assert access.curator_ids(key) == {manager.id, self.staff.id}
        access.set_curators(key, [], self.admin)
        assert access.curator_ids(key) == {self.admin.id, self.staff.id}

    def test_platform_self_assignment_requires_active_privileges(self):
        manager = UserFactory.create(is_staff=True)
        key = self.course.id
        access.set_curators(key, [manager.id], manager)
        for is_active, is_staff in ((False, True), (True, False)):
            manager.is_active, manager.is_staff = is_active, is_staff
            manager.save(update_fields=['is_active', 'is_staff'])
            assert access.curator_ids(key) == {self.admin.id, self.staff.id}

    def test_platform_staff_in_team_appears_once(self):
        manager = UserFactory.create(is_staff=True)
        CourseStaffRole(self.course.id).add_users(manager)
        members = access.curator_candidates(self.course.id, manager)
        assert [m['roles'] for m in members if m['user'] == manager] == [{'staff'}]

    def test_former_team_member_must_opt_in_to_continue_as_platform_staff(self):
        manager = UserFactory.create(is_staff=True)
        key = self.course.id
        CourseStaffRole(key).add_users(manager)
        access.set_curators(key, [manager.id], self.admin)
        CourseStaffRole(key).remove_users(manager)
        assert access.curator_ids(key) == {self.admin.id, self.staff.id}
        access.set_curators(key, [manager.id], manager)
        assert access.curator_ids(key) == {manager.id}

    def test_left_team_falls_back_to_whole_team(self):
        access.set_curators(self.course.id, [self.staff.id], self.admin)
        CourseStaffRole(self.course.id).remove_users(self.staff)
        assert access.curator_ids(self.course.id) == {self.admin.id}

    def test_course_tab_for_enrolled_only(self):
        assert CuratorChatTab.is_enabled(self.course, self.learner)
        assert not CuratorChatTab.is_enabled(self.course, self.stranger)

    def test_dashboard_section(self):
        self.ask()
        request = RequestFactory().get('/')
        request.user = self.staff
        section = dashboard_section(request, self.course.id)
        assert section['section_key'] == 'robbo_curator_chat'
        assert 'Не понимаю задание' in section['robbo_html']
        assert 'robbo-cc-curators' not in section['robbo_html']  # staff cannot edit the list
        request.user = self.stranger
        assert dashboard_section(request, self.course.id) is None

    def test_retirement(self):
        self.ask()
        self.answer(self.staff)
        chat.retire_user(self.staff)
        assert CuratorMessage.objects.get(from_curator=True).text == ''
        chat.retire_user(self.learner)
        assert not CuratorThread.objects.exists()

    def test_switch_off_hides_tab_and_stops_questions(self):
        self.ask('До выключения')
        url = reverse('robbo_curator_chat:switch', kwargs={'course_id': str(self.course.id)})
        self.login(self.staff)  # the team cannot switch
        assert self.client.post(url, {'enabled': '0'}).status_code == 404
        assert access.is_enabled(self.course.id)
        self.login(self.admin)
        assert self.client.post(url, {'enabled': '0'}).status_code == 302
        assert not access.is_enabled(self.course.id)
        assert not CuratorChatTab.is_enabled(self.course, self.learner)
        self.login(self.learner)
        assert self.client.post(self.learner_url, {'text': 'После'}).status_code == 404
        content = self.client.get(self.learner_url).content.decode()
        assert 'До выключения' in content and 'robbo-cc-form' not in content
        self.answer(self.staff, 'Ответ после выключения')  # old conversations can still be answered
        assert CuratorMessage.objects.filter(from_curator=True).exists()
        self.login(self.admin)
        self.client.post(url, {'enabled': '1'})
        assert CuratorChatTab.is_enabled(self.course, self.learner)

    def test_off_by_default(self):
        assert not access.is_enabled(self.other_course.id)
        with self.settings(ROBBO_CURATOR_CHAT_DEFAULT_ENABLED=True):
            assert access.is_enabled(self.other_course.id)
            access.set_enabled(self.other_course.id, False, self.admin)
            assert not access.is_enabled(self.other_course.id)

    def test_tab_only_for_ordinary_learners(self):
        for member in (self.staff, self.admin, UserFactory.create(is_staff=True)):
            CourseEnrollment.enroll(member, self.course.id)
            assert not CuratorChatTab.is_enabled(self.course, member)
        assert CuratorChatTab.is_enabled(self.course, self.learner)

    def test_notification_defaults(self):
        from openedx.core.djangoapps.notifications.base_notification import COURSE_NOTIFICATION_TYPES
        question, answer = COURSE_NOTIFICATION_TYPES[chat.QUESTION_TYPE], COURSE_NOTIFICATION_TYPES[chat.ANSWER_TYPE]
        assert (question['web'], question['email']) == (True, False)  # curators: on the site only
        assert (answer['web'], answer['email']) == (True, False)  # learner: on the site only
