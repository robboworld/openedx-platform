# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
# Part of the Robbo Open edX distribution. See NOTICE at repository root.
"""Change the ORM default only. Existing courses are handled by a separate command."""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('discussions', '0018_auto_20230904_1054'),
    ]

    operations = [
        migrations.AlterField(
            model_name=model,
            name='enabled',
            field=models.BooleanField(
                default=False,
                help_text='If disabled, the discussions in the associated learning context/course will be disabled.',
            ),
        )
        for model in ('discussionsconfiguration', 'historicaldiscussionsconfiguration')
    ]
