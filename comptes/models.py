from django.conf import settings
from django.db import models


class Profil(models.Model):
    """Rôle d'un compte. Le superutilisateur est l'administrateur de la plateforme (tous les droits).

    Il n'y a pas de compte enseignant : la direction saisit les emplois du temps, l'inspection les consulte.
    """
    DIRECTION, INSPECTEUR = "direction", "inspecteur"
    ROLES = [(DIRECTION, "Direction d'établissement"), (INSPECTEUR, "Inspection")]

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profil")
    role = models.CharField("Rôle", max_length=12, choices=ROLES)
    etablissements = models.ManyToManyField(
        "planning.Etablissement", blank=True, related_name="profils",
        help_text="Direction : établissements qu'elle gère (un même directeur peut en avoir plusieurs). "
                  "L'inspection voit toujours tous les établissements.")

    class Meta:
        verbose_name = "profil"

    def __str__(self):
        return f"{self.user} · {self.get_role_display()}"
