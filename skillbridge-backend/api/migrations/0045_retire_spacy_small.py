from django.db import migrations, models


def switch_retired_model_to_medium(apps, schema_editor):
    configuration = apps.get_model('api', 'RecommendationConfiguration')
    configuration.objects.using(schema_editor.connection.alias).filter(
        pk=1, active_model='spacy_sm',
    ).update(active_model='spacy_md')


class Migration(migrations.Migration):
    dependencies = [('api', '0044_nlp_comparison_job')]

    operations = [
        migrations.RunPython(switch_retired_model_to_medium, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='recommendationconfiguration',
            name='active_model',
            field=models.CharField(choices=[('spacy_md', 'spaCy Medium (en_core_web_md)'),
                                           ('stanza_en', 'Stanza English')], default='spacy_md', max_length=20),
        ),
    ]
