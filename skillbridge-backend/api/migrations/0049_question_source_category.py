from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('api', '0048_account_credentials')]

    operations = [
        migrations.AddField(
            model_name='question',
            name='source_category',
            field=models.CharField(blank=True, max_length=500, null=True),
        ),
    ]
