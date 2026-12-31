"""
A second invite link per gym, for trainers.

Done in three steps because the code is unique: Django works out a new field's
default once for the whole table, so adding it in one step would give every
gym the same code and fail. Instead: add it empty, give each gym its own code,
then make it required and unique.
"""

from django.db import migrations, models

import gyms.models


def give_each_gym_a_code(apps, schema_editor):
    Gym = apps.get_model("gyms", "Gym")
    for gym in Gym.objects.filter(trainer_invite_code=None):
        gym.trainer_invite_code = gyms.models.new_invite_code()
        gym.save(update_fields=["trainer_invite_code"])


class Migration(migrations.Migration):

    dependencies = [("gyms", "0001_initial")]

    operations = [
        migrations.AddField("gym", "trainer_invite_code", models.CharField(max_length=32, null=True)),
        migrations.AddField("gym", "trainer_invite_enabled", models.BooleanField(default=True)),
        migrations.RunPython(give_each_gym_a_code, migrations.RunPython.noop),
        migrations.AlterField(
            "gym",
            "trainer_invite_code",
            models.CharField(default=gyms.models.new_invite_code, max_length=32, unique=True),
        ),
    ]
