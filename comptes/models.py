from django.conf import settings
from django.db import models


class Profil(models.Model):
    """Rôle d'un compte.

    - Administrateur : tout, dans tous les établissements (créer un établissement, donner des accès, personnaliser).
      Le superutilisateur de Django est aussi administrateur.
    - Direction : saisit les emplois du temps de ses établissements.
    - Inspection : voit tout, ne modifie rien.
    Il n'y a pas de compte enseignant.
    """
    ADMIN, DIRECTION, INSPECTEUR = "admin", "direction", "inspecteur"
    ROLES = [(ADMIN, "Administrateur"), (DIRECTION, "Direction d'établissement"), (INSPECTEUR, "Inspection")]

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profil")
    role = models.CharField("Rôle", max_length=12, choices=ROLES)
    etablissements = models.ManyToManyField(
        "planning.Etablissement", blank=True, related_name="profils",
        help_text="Direction : établissements qu'elle gère (un même directeur peut en avoir plusieurs). "
                  "L'administrateur et l'inspection voient toujours tous les établissements.")

    class Meta:
        verbose_name = "profil"

    def __str__(self):
        return f"{self.user} · {self.get_role_display()}"
