from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import path, re_path

from comptes import gestion_acces as acces
from planning import views as v

E = "e/<slug:code>/"

urlpatterns = [
    path("", v.accueil, name="accueil"),
    path("connexion/", auth_views.LoginView.as_view(template_name="comptes/connexion.html",
                                                    redirect_authenticated_user=True), name="connexion"),
    path("deconnexion/", auth_views.LogoutView.as_view(), name="deconnexion"),
    path("mot-de-passe/", auth_views.PasswordChangeView.as_view(
        template_name="comptes/mot_de_passe.html", success_url="/mot-de-passe/fait/"), name="mot_de_passe"),
    path("mot-de-passe/fait/", auth_views.PasswordChangeDoneView.as_view(
        template_name="comptes/mot_de_passe_fait.html"), name="mot_de_passe_fait"),
    path("acces/", acces.acces, name="acces"),
    path("acces/ajouter/", acces.acces_ajouter, name="acces_ajouter"),
    path("acces/<int:pk>/mot-de-passe/", acces.acces_mot_de_passe, name="acces_mot_de_passe"),
    path("acces/<int:pk>/activer/", acces.acces_activer, name="acces_activer"),
    path("apparence/", v.apparence, name="apparence"),
    path("maintenant/", v.maintenant, name="maintenant"),
    path("etablissements/nouveau/", v.etablissement_nouveau, name="etablissement_nouveau"),
    path("enseignants/", v.enseignants_tous, name="enseignants_tous"),
    path("enseignants/<int:pk>/", v.enseignant_grille, name="enseignant_grille"),
    path("recherche/suggestions/", v.suggestions, name="suggestions"),
    path(E, v.etablissement, name="etablissement"),
    path(E + "reglages/", v.reglages, name="reglages"),
    path(E + "directeurs/ajouter/", v.directeur_ajouter, name="directeur_ajouter"),
    path(E + "directeurs/<int:pk>/mot-de-passe/", v.directeur_mot_de_passe, name="directeur_mot_de_passe"),
    path(E + "directeurs/<int:pk>/retirer/", v.directeur_retirer, name="directeur_retirer"),
    path(E + "classes/nouvelle/", v.objet_form, {"quoi": "classes"}, name="classe_nouvelle"),
    path(E + "classes/<int:pk>/", v.classe_grille, name="classe_grille"),
    path(E + "matieres/", v.liste, {"quoi": "matieres"}, name="matieres"),
    path(E + "matieres/nouvelle/", v.objet_form, {"quoi": "matieres"}, name="matiere_nouvelle"),
    path(E + "salles/", v.liste, {"quoi": "salles"}, name="salles"),
    path(E + "salles/nouvelle/", v.objet_form, {"quoi": "salles"}, name="salle_nouvelle"),
    path(E + "salles/<int:pk>/", v.salle_grille, name="salle_grille"),
    re_path(r"^e/(?P<code>[-\w]+)/(?P<quoi>classes|matieres|salles)/(?P<pk>[0-9]+)/modifier/$", v.objet_form,
            name="objet_modifier"),
    re_path(r"^e/(?P<code>[-\w]+)/(?P<quoi>classes|matieres|salles)/(?P<pk>[0-9]+)/supprimer/$", v.objet_supprimer,
            name="objet_supprimer"),
    path(E + "supprimer/", v.etablissement_supprimer, name="etablissement_supprimer"),
    path(E + "enseignants/", v.liste, {"quoi": "enseignants"}, name="enseignants"),
    path(E + "enseignants/nouveau/", v.enseignant_nouveau, name="enseignant_nouveau"),
    path(E + "enseignants/rattacher/", v.enseignant_rattacher, name="enseignant_rattacher"),
    path(E + "enseignants/<int:pk>/modifier/", v.enseignant_modifier, name="enseignant_modifier"),
    path(E + "enseignants/<int:pk>/retirer/", v.enseignant_retirer, name="enseignant_retirer"),
    path(E + "services/", v.services_liste, name="services"),
    path(E + "services/nouveau/", v.service_form, name="service_nouveau"),
    path(E + "services/<int:pk>/modifier/", v.service_form, name="service_modifier"),
    path(E + "services/<int:pk>/supprimer/", v.service_supprimer, name="service_supprimer"),
    path(E + "seances/nouvelle/", v.seance_form, name="seance_nouvelle"),
    path(E + "seances/<int:pk>/", v.seance_form, name="seance_modifier"),
    path(E + "seances/<int:pk>/supprimer/", v.seance_supprimer, name="seance_supprimer"),
    path(E + "appel/", v.appel, name="appel"),
    path(E + "appel/tout-fait/", v.appel_tout_fait, name="appel_tout_fait"),
    path(E + "appel/<int:pk>/", v.appel_pointer, name="appel_pointer"),
    path(E + "suivi/", v.suivi, name="suivi"),
    path("admin/", admin.site.urls),
]
