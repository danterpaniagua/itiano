import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def set_baseline(apps, schema_editor):
    """Cut-over: every live credential starts pending review, soft-deleted ones start valid.

    Two bulk updates, so every existing document carries the field explicitly (MongoDB does not backfill a
    default into old documents). Check the vault_credential row count before running this in production.
    """
    Credential = apps.get_model('vault', 'Credential')
    Credential.objects.filter(is_deleted=False).update(review_state='pending')
    Credential.objects.filter(is_deleted=True).update(review_state='valid')


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('vault', '0005_importsource_metadata'),
    ]

    operations = [
        migrations.AddField(
            model_name='credential',
            name='review_state',
            field=models.CharField(choices=[('pending', 'Pending review'), ('valid', 'Valid')], default='valid', max_length=10),
        ),
        migrations.AddField(
            model_name='credential',
            name='validated_by',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='credential',
            name='validated_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.RunPython(set_baseline, migrations.RunPython.noop),
    ]
