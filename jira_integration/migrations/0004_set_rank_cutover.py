import datetime

from django.db import migrations

CUTOVER_KEY = 'jira_rank_cutover'


def set_cutover(apps, schema_editor):
    """The rank order starts on the day this is applied (the deploy day), unless staff already chose a date."""
    AppSetting = apps.get_model('settings_hub', 'AppSetting')
    AppSetting.objects.get_or_create(
        key=CUTOVER_KEY, defaults={'value': datetime.date.today().isoformat()},
    )


class Migration(migrations.Migration):

    dependencies = [
        ('jira_integration', '0003_jiraticket_rank'),
        ('settings_hub', '0002_seed_jira_status_defaults'),
    ]

    operations = [
        migrations.RunPython(set_cutover, migrations.RunPython.noop),
    ]
