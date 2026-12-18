# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution (curator chat). See NOTICE at repository root.
"""
Texts of the curator chat pages, Russian and English (the courses site is English by default).
Kept here and not in the theme catalog: the pages are Robbo's own, like notifications/robbo_texts.py.
"""

from django.utils.translation import get_language

TEXTS = {
    'ru': {
        'tab': 'Вопрос куратору',
        'title': 'Вопрос куратору',
        'intro': 'Здесь можно спросить куратора курса о заданиях и материалах. Ответ придёт сюда, '
                 'а уведомление о нём — в колокольчик.',
        'empty': 'Вы ещё ничего не спрашивали. Напишите вопрос ниже.',
        'you': 'Вы',
        'curator': 'Куратор',
        'removed': 'Сообщение удалено',
        'about': 'Задание:',
        'attach': 'Вопрос про задание',
        'detach': 'Убрать',
        'placeholder': 'Ваш вопрос',
        'send': 'Отправить',
        'reply': 'Ответить',
        'reply_placeholder': 'Ваш ответ',
        'waiting': 'Ждёт ответа',
        'answered': 'Есть ответ',
        'closed': 'Вопрос решён',
        'closed_learner': 'Куратор отметил вопрос решённым. Если остались вопросы — просто напишите ещё.',
        'close': 'Отметить вопрос решённым',
        'reply_close': 'Ответить и отметить решённым',
        'reopen': 'Открыть снова',
        'back': 'Ко всем вопросам',
        'to_course': 'Вернуться к курсу',
        'not_enrolled': 'Задать вопрос куратору могут только учащиеся курса. Запишитесь на курс, '
                        'чтобы написать.',
        'err_empty': 'Напишите текст сообщения.',
        'err_too_long': 'Сообщение слишком длинное: не больше 4000 знаков.',
        'err_too_many': 'Слишком много сообщений подряд. Подождите несколько минут.',
        'sent': 'Сообщение отправлено.',
        'saved_curators': 'Список кураторов сохранён.',
        'disabled_learner': 'Вопросы куратору в этом курсе сейчас не принимаются. Предыдущая переписка '
                            'осталась здесь.',
        'switch_title': 'Вопрос куратору в этом курсе',
        'switch_on_state': 'Включён: у учеников есть вкладка «Вопрос куратору» и кнопка «Спросить куратора» '
                           'под заданиями.',
        'switch_off_state': 'Выключен: вкладки и кнопки у учеников нет, новые вопросы не принимаются. '
                            'Прежнюю переписку ученики видят, кураторы могут ответить.',
        'turn_on': 'Включить',
        'turn_off': 'Выключить',
        'switched_on': 'Вопрос куратору включён.',
        'switched_off': 'Вопрос куратору выключен.',
        'disabled_curator': 'Вопрос куратору в этом курсе выключен: новые вопросы не приходят.',
        # instructor dashboard
        'section': 'Вопросы учеников',
        'section_intro': 'Вопросы учеников кураторам курса. О новых вопросах кураторы узнают в колокольчике; '
                         'письма можно включить в настройках уведомлений. Время — московское.',
        'filter_state': 'Показать',
        'state_waiting': 'Ждут ответа',
        'state_open': 'Открытые',
        'state_all': 'Все',
        'filter_group': 'Группа',
        'filter_block': 'Задание',
        'any': 'Любая',
        'any_block': 'Любое',
        'apply': 'Показать',
        'learner': 'Ученик',
        'last_message': 'Последнее сообщение',
        'status': 'Состояние',
        'when': 'Когда',
        'no_threads': 'Вопросов нет.',
        'no_threads_filtered': 'Нет вопросов с такими условиями.',
        'open_thread': 'Открыть',
        'more': 'Показаны последние {count}.',
        'curators': 'Кураторы курса',
        'curators_intro': 'Выберите, кто будет получать вопросы учеников и отвечать на них. '
                          'Если никого не отметить, вопросы получит вся команда курса.',
        'curators_all': 'Сейчас вопросы получает вся команда курса.',
        'curators_none_team': 'В команде курса пока никого нет.',
        'save': 'Сохранить',
        'role_instructor': 'администратор курса',
        'role_staff': 'команда курса',
        'role_limited_staff': 'ограниченный доступ',
        'role_platform': 'глобальный персонал',
        'no_access': 'Вопросы учеников видят кураторы курса.',
    },
    'en': {
        'tab': 'Ask a curator',
        'title': 'Ask a curator',
        'intro': 'Ask the curator of the course about assignments and materials. The answer comes here, '
                 'with a notification in the bell.',
        'empty': 'You have not asked anything yet. Write your question below.',
        'you': 'You',
        'curator': 'Curator',
        'removed': 'Message removed',
        'about': 'Assignment:',
        'attach': 'Question about',
        'detach': 'Remove',
        'placeholder': 'Your question',
        'send': 'Send',
        'reply': 'Reply',
        'reply_placeholder': 'Your answer',
        'waiting': 'Waiting for an answer',
        'answered': 'Answered',
        'closed': 'Solved',
        'closed_learner': 'The curator marked the question as solved. If you have more questions, just write again.',
        'close': 'Mark as solved',
        'reply_close': 'Reply and mark as solved',
        'reopen': 'Reopen',
        'back': 'All questions',
        'to_course': 'Back to the course',
        'not_enrolled': 'Only learners of the course can ask the curator. Enroll in the course to write.',
        'err_empty': 'Write the text of the message.',
        'err_too_long': 'The message is too long: 4000 characters at most.',
        'err_too_many': 'Too many messages in a row. Wait a few minutes.',
        'sent': 'The message has been sent.',
        'saved_curators': 'The list of curators has been saved.',
        'disabled_learner': 'Questions to the curator are not accepted in this course now. The previous '
                            'conversation stays here.',
        'switch_title': 'Ask a curator in this course',
        'switch_on_state': 'On: learners have the «Ask a curator» tab and the «Ask the curator» button under '
                           'assignments.',
        'switch_off_state': 'Off: no tab and no button for learners, new questions are not accepted. Learners '
                            'see the previous conversation, curators can answer it.',
        'turn_on': 'Turn on',
        'turn_off': 'Turn off',
        'switched_on': '«Ask a curator» is on.',
        'switched_off': '«Ask a curator» is off.',
        'disabled_curator': '«Ask a curator» is off in this course: new questions do not come.',
        'section': 'Learner questions',
        'section_intro': 'Questions of learners to the curators of the course. Curators learn about new questions '
                         'in the bell; letters can be turned on in the notification settings. Moscow time.',
        'filter_state': 'Show',
        'state_waiting': 'Waiting for an answer',
        'state_open': 'Open',
        'state_all': 'All',
        'filter_group': 'Group',
        'filter_block': 'Assignment',
        'any': 'Any',
        'any_block': 'Any',
        'apply': 'Show',
        'learner': 'Learner',
        'last_message': 'Last message',
        'status': 'Status',
        'when': 'When',
        'no_threads': 'No questions.',
        'no_threads_filtered': 'No questions match these filters.',
        'open_thread': 'Open',
        'more': 'The latest {count} are shown.',
        'curators': 'Course curators',
        'curators_intro': 'Choose who receives and answers learner questions. '
                          'If nobody is selected, the whole course team receives them.',
        'curators_all': 'The whole course team gets the questions now.',
        'curators_none_team': 'The course team is empty.',
        'save': 'Save',
        'role_instructor': 'course admin',
        'role_staff': 'course team',
        'role_limited_staff': 'limited access',
        'role_platform': 'platform staff',
        'no_access': 'Learner questions are seen by the curators of the course.',
    },
}


def texts():
    language = (get_language() or 'ru').split('-')[0]
    return TEXTS.get(language, TEXTS['en'])
