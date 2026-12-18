from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('vault', '0006_credential_review_state'),
    ]

    operations = [
        migrations.AddField(
            model_name='importsource',
            name='destination',
            field=models.CharField(blank=True, max_length=500),
        ),
    ]
