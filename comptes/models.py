from django.conf import settings
from django.db import models


class Profil(models.Model):
    """Rôle d'un compte. Le superutilisateur est l'administrateur de la plateforme (tous les droits)."""
    DIRECTION, INSPECTEUR, ENSEIGNANT = "direction", "inspecteur", "enseignant"
    ROLES = [(DIRECTION, "Direction d'établissement"), (INSPECTEUR, "Inspection"), (ENSEIGNANT, "Enseignant")]

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profil")
    role = models.CharField("Rôle", max_length=12, choices=ROLES)
    etablissements = models.ManyToManyField(
        "planning.Etablissement", blank=True, related_name="profils",
        help_text="Direction : établissements qu'elle gère. Inspection : établissements qu'elle suit.")
    enseignant = models.OneToOneField("planning.Enseignant", on_delete=models.SET_NULL, null=True, blank=True,
                                      related_name="compte", help_text="Pour un compte enseignant seulement.")

    class Meta:
        verbose_name = "profil"

    def __str__(self):
        return f"{self.user} · {self.get_role_display()}"
