from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('vault', '0004_credential_two_factor'),
    ]

    operations = [
        migrations.AddField(
            model_name='importsource',
            name='source_tags',
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AddField(
            model_name='importsource',
            name='file_format',
            field=models.CharField(blank=True, max_length=10),
        ),
        migrations.AddField(
            model_name='importsource',
            name='file_size',
            field=models.BigIntegerField(default=0),
        ),
        migrations.AddField(
            model_name='importsource',
            name='entry_count',
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddField(
            model_name='importsource',
            name='new_count',
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddField(
            model_name='importsource',
            name='identical_count',
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddField(
            model_name='importsource',
            name='review_count',
            field=models.PositiveIntegerField(default=0),
        ),
    ]
