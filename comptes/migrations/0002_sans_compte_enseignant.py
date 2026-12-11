"""Le rôle « Enseignant » disparaît : les comptes enseignants existants sont désactivés (rien n'est supprimé)."""
from django.db import migrations, models


def desactiver_comptes_enseignants(apps, schema_editor):
    Profil = apps.get_model("comptes", "Profil")
    User = apps.get_model("auth", "User")
    User.objects.filter(profil__role="enseignant").update(is_active=False)


class Migration(migrations.Migration):

    dependencies = [
        ("comptes", "0001_initial"),
        ("auth", "0012_alter_user_first_name_max_length"),
    ]

    operations = [
        migrations.RunPython(desactiver_comptes_enseignants, migrations.RunPython.noop),
        migrations.RemoveField(model_name="profil", name="enseignant"),
        migrations.AlterField(
            model_name="profil", name="role",
            field=models.CharField(choices=[("direction", "Direction d'établissement"), ("inspecteur", "Inspection")],
                                   max_length=12, verbose_name="Rôle")),
        migrations.AlterField(
            model_name="profil", name="etablissements",
            field=models.ManyToManyField(
                blank=True, related_name="profils", to="planning.etablissement",
                help_text="Direction : établissements qu'elle gère (un même directeur peut en avoir plusieurs). "
                          "L'inspection voit toujours tous les établissements.")),
    ]
