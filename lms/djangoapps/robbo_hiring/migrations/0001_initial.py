# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution. See NOTICE at repository root.

from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone
import opaque_keys.edx.django.models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        migrations.swappable_dependency(settings.OAUTH2_PROVIDER_APPLICATION_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='HiringClient',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('enabled', models.BooleanField(default=False, verbose_name='Доступ разрешён')),
                ('application', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, to=settings.OAUTH2_PROVIDER_APPLICATION_MODEL)),
            ],
            options={
                'verbose_name': 'клиент HR API',
                'verbose_name_plural': 'Клиенты HR API',
            },
        ),
        migrations.CreateModel(
            name='HiringCourse',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('course_id', opaque_keys.edx.django.models.CourseKeyField(max_length=255)),
                ('kind', models.CharField(choices=[('working', 'Рабочий'), ('test', 'Тестовый'), ('service', 'Служебный')], max_length=10, verbose_name='Тип запуска')),
                ('share_certificate_links', models.BooleanField(default=False, verbose_name='Публикация ссылок проверена и разрешена')),
                ('client', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='robbo_hiring.hiringclient')),
                ('coordinator', models.ForeignKey(blank=True, limit_choices_to={'is_active': True, 'is_staff': True}, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'verbose_name': 'запуск HR',
                'verbose_name_plural': 'Запуски HR',
            },
        ),
        migrations.CreateModel(
            name='RequestAudit',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('timestamp', models.DateTimeField(auto_now_add=True, db_index=True)),
                ('request_id', models.UUIDField(unique=True)),
                ('application_id', models.PositiveBigIntegerField(null=True)),
                ('operation', models.CharField(max_length=32)),
                ('course', models.CharField(blank=True, max_length=255)),
                ('status', models.PositiveSmallIntegerField()),
                ('count', models.PositiveIntegerField(default=0)),
            ],
        ),
        migrations.CreateModel(
            name='Invitation',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('candidate_id', models.CharField(max_length=100)),
                ('email', models.EmailField(max_length=254)),
                ('group_id', models.PositiveBigIntegerField()),
                ('group', models.CharField(db_column='cohort_name', max_length=255)),
                ('invited_at', models.DateTimeField()),
                ('registered_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('is_active', models.BooleanField(null=True)),
                ('enrolled_at', models.DateTimeField(null=True)),
                ('history_at', models.DateTimeField(null=True)),
                ('fingerprint', models.CharField(blank=True, max_length=64)),
                ('review', models.CharField(blank=True, choices=[('waiting', 'Запись или подтверждение почты не найдены за 24 часа'), ('email', 'Почта изменилась или неоднозначна'), ('group', 'Группа не совпадает с приглашением'), ('early', 'Запись на курс предшествует регистрации приглашения'), ('staff', 'Пользователь входит в команду курса или персонал')], max_length=16, verbose_name='Причина проверки')),
                ('notified_at', models.DateTimeField(null=True)),
                ('allow_existing', models.BooleanField(default=False, verbose_name='Предыдущая запись проверена координатором')),
                ('learner', models.ForeignKey(null=True, on_delete=django.db.models.deletion.CASCADE, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('run', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='robbo_hiring.hiringcourse')),
            ],
            options={
                'verbose_name': 'приглашение',
                'verbose_name_plural': 'Сверка приглашений',
            },
        ),
        migrations.CreateModel(
            name='Change',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('status', models.CharField(choices=[('enrolled', 'Записан'), ('withdrawn', 'Отчислен'), ('updated', 'Обновлён результат')], max_length=10)),
                ('occurred_at', models.DateTimeField()),
                ('invitation', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='robbo_hiring.invitation')),
            ],
        ),
        migrations.AddConstraint(
            model_name='invitation',
            constraint=models.UniqueConstraint(fields=('run', 'candidate_id'), name='hiring_run_candidate'),
        ),
        migrations.AddConstraint(
            model_name='invitation',
            constraint=models.UniqueConstraint(fields=('run', 'email'), name='hiring_run_email'),
        ),
        migrations.AddConstraint(
            model_name='invitation',
            constraint=models.UniqueConstraint(fields=('run', 'learner'), name='hiring_run_learner'),
        ),
        migrations.AddConstraint(
            model_name='hiringcourse',
            constraint=models.UniqueConstraint(fields=('client', 'course_id'), name='hiring_client_course'),
        ),
    ]
