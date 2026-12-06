"""
Replace ``tss`` / ``hr_tss`` with one ``load`` plus the model that scored it.

Existing values are carried over: power TSS wins when both exist (as the app
already preferred), and each row is stamped with the model that produced the
number, version 1, scored at its last sync time.
"""

from django.db import migrations, models
from django.db.models import F


def carry_scores_forward(apps, schema_editor):
    Activity = apps.get_model("integrations", "Activity")
    Activity.objects.filter(tss__isnull=False).update(
        load=F("tss"), load_model="power_np", load_model_version=1, load_scored_at=F("synced_at")
    )
    Activity.objects.filter(tss__isnull=True, hr_tss__isnull=False).update(
        load=F("hr_tss"), load_model="hr_trimp", load_model_version=1, load_scored_at=F("synced_at")
    )


def carry_scores_back(apps, schema_editor):
    Activity = apps.get_model("integrations", "Activity")
    Activity.objects.filter(load_model="hr_trimp").update(hr_tss=F("load"))
    Activity.objects.exclude(load_model="hr_trimp").update(tss=F("load"))


class Migration(migrations.Migration):
    dependencies = [
        ("integrations", "0003_hr_data_and_hr_tss"),
    ]

    operations = [
        migrations.AddField(
            model_name="activity",
            name="load",
            field=models.FloatField(
                blank=True,
                help_text="Training load (TSS scale) used for fitness and fatigue",
                null=True,
            ),
        ),
        migrations.AddField(
            model_name="activity",
            name="load_model",
            field=models.CharField(
                blank=True,
                default="",
                help_text="Name of the engine.load model that scored it",
                max_length=40,
            ),
        ),
        migrations.AddField(
            model_name="activity",
            name="load_model_version",
            field=models.PositiveSmallIntegerField(
                blank=True, help_text="Version of that model at the time", null=True
            ),
        ),
        migrations.AddField(
            model_name="activity",
            name="load_scored_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.RunPython(carry_scores_forward, carry_scores_back),
        migrations.RemoveField(model_name="activity", name="tss"),
        migrations.RemoveField(model_name="activity", name="hr_tss"),
    ]
