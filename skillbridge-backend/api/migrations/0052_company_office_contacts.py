from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('api', '0051_assessment_templates')]
    operations = [
        migrations.AddField(
            model_name='company', name='office_email',
            field=models.EmailField(blank=True, max_length=254, null=True),
        ),
        migrations.AddField(
            model_name='company', name='office_phone',
            field=models.CharField(blank=True, max_length=32, null=True),
        ),
    ]
