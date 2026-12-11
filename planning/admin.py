from django.contrib import admin

from .models import Charge, Classe, Enseignant, Etablissement, Matiere, Pointage, Salle, Seance

admin.site.site_header = "Horaria · administration de la plateforme"


@admin.register(Etablissement)
class EtablissementAdmin(admin.ModelAdmin):
    list_display = ["nom", "code", "type", "ville"]
    prepopulated_fields = {"code": ["nom"]}


@admin.register(Enseignant)
class EnseignantAdmin(admin.ModelAdmin):
    list_display = ["matricule", "nom", "prenoms", "telephone"]
    search_fields = ["matricule", "nom", "prenoms"]
    filter_horizontal = ["etablissements"]


for modele in (Matiere, Classe, Salle):
    admin.site.register(modele, list_display=["nom", "etablissement"], list_filter=["etablissement"])


@admin.register(Charge)
class ChargeAdmin(admin.ModelAdmin):
    list_display = ["classe", "matiere", "enseignant", "heures_hebdo"]
    list_filter = ["classe__etablissement"]


@admin.register(Seance)
class SeanceAdmin(admin.ModelAdmin):
    """Lecture seule : une séance se saisit par l'application, qui contrôle les conflits."""
    list_display = ["jour", "debut", "fin", "charge", "salle"]
    list_filter = ["charge__classe__etablissement", "jour"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(Pointage)
class PointageAdmin(admin.ModelAdmin):
    list_display = ["date", "debut", "classe", "matiere", "enseignant", "statut"]
    list_filter = ["etablissement", "statut"]
    date_hierarchy = "date"
