"""Page « Accès » de l'administrateur : qui peut se connecter, avec quel rôle.

L'administrateur donne un compte à une personne (autre administrateur, inspection ou direction), lui redonne un mot de
passe provisoire s'il l'a oublié, ou coupe son accès. On ne supprime jamais un compte : ses pointages gardent leur auteur.
"""
import re

from django import forms
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from planning.models import Etablissement

from .acces import admin_requis, est_admin
from .directeurs import identifiant_libre, mot_de_passe_provisoire
from .models import Profil

DESCRIPTIONS = {
    Profil.ADMIN: "Tout, dans tous les établissements : emplois du temps, appel, suivi, établissements, accès et apparence.",
    Profil.INSPECTEUR: "Voit tous les établissements et le suivi des heures, sans rien pouvoir modifier.",
    Profil.DIRECTION: "Saisit l'emploi du temps et fait l'appel des établissements cochés ci-dessous.",
}


class AccesForm(forms.Form):
    prenoms = forms.CharField(label="Prénom(s)", max_length=100)
    nom = forms.CharField(label="Nom", max_length=100)
    identifiant = forms.CharField(
        label="Identifiant de connexion", max_length=40, required=False,
        help_text="Facultatif : laissez vide, il est fabriqué à partir du nom (ex. « mariam.kone »).")
    role = forms.ChoiceField(label="Rôle", choices=Profil.ROLES, widget=forms.RadioSelect, initial=Profil.INSPECTEUR)
    etablissements = forms.ModelMultipleChoiceField(
        label="Établissements gérés", queryset=Etablissement.objects.all(), required=False,
        widget=forms.CheckboxSelectMultiple, help_text="Seulement pour la direction.")

    def clean_identifiant(self):
        identifiant = self.cleaned_data["identifiant"].strip()
        if identifiant and not re.fullmatch(r"[A-Za-z0-9.@+_-]+", identifiant):
            raise forms.ValidationError("Lettres sans accents, chiffres et . - _ seulement, sans espace.")
        if identifiant and get_user_model().objects.filter(username__iexact=identifiant).exists():
            raise forms.ValidationError("Cet identifiant est déjà pris.")
        return identifiant

    def clean(self):
        d = super().clean()
        if d.get("role") == Profil.DIRECTION and not d.get("etablissements"):
            self.add_error("etablissements", "Cochez au moins un établissement pour la direction.")
        return d

    @transaction.atomic
    def enregistrer(self):
        """Crée le compte et renvoie (compte, mot de passe provisoire). Le mot de passe n'est enregistré que haché."""
        d = self.cleaned_data
        prenoms, nom = d["prenoms"].strip(), d["nom"].strip()
        mdp = mot_de_passe_provisoire()
        compte = get_user_model().objects.create_user(
            d["identifiant"] or identifiant_libre(prenoms, nom), password=mdp, first_name=prenoms, last_name=nom.upper())
        p = Profil.objects.create(user=compte, role=d["role"])
        if d["role"] == Profil.DIRECTION:
            p.etablissements.set(d["etablissements"])
        return compte, mdp


def _comptes():
    return (get_user_model().objects.filter(Q(is_superuser=True) | Q(profil__isnull=False))
            .select_related("profil").prefetch_related("profil__etablissements")
            .order_by("-is_active", "last_name", "first_name", "username"))


def _nb_admins_actifs():
    return get_user_model().objects.filter(Q(is_superuser=True) | Q(profil__role=Profil.ADMIN), is_active=True).count()


def _identifiants(request, compte, mdp, cree):
    rep = render(request, "comptes/identifiants_compte.html", {
        "compte": compte, "mdp": mdp, "cree": cree, "adresse": request.build_absolute_uri(reverse("connexion"))})
    rep["Cache-Control"] = "no-store"  # la page qui montre le mot de passe n'est pas gardée par le navigateur
    return rep


@admin_requis
def acces(request):
    lignes = []
    for u in _comptes():
        p = getattr(u, "profil", None)
        lignes.append({"compte": u, "admin": u.is_superuser or (p and p.role == Profil.ADMIN),
                       "role": "Administrateur" if u.is_superuser else p.get_role_display(),
                       "etabs": list(p.etablissements.all()) if p and p.role == Profil.DIRECTION else [],
                       "moi": u.pk == request.user.pk})
    return render(request, "comptes/acces.html", {"lignes": lignes})


@admin_requis
def acces_ajouter(request):
    form = AccesForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        compte, mdp = form.enregistrer()
        return _identifiants(request, compte, mdp, cree=True)
    return render(request, "comptes/acces_ajouter.html", {"form": form, "descriptions": DESCRIPTIONS})


@admin_requis
@require_POST
def acces_mot_de_passe(request, pk):
    """Nouveau mot de passe provisoire (compte qui a oublié le sien). Jamais pour son propre compte ici."""
    compte = get_object_or_404(_comptes(), pk=pk)
    if compte.pk == request.user.pk:
        messages.error(request, "Pour votre propre compte, utilisez « Mot de passe » en haut de l'écran.")
        return redirect("acces")
    mdp = mot_de_passe_provisoire()
    compte.set_password(mdp)
    compte.save(update_fields=["password"])
    return _identifiants(request, compte, mdp, cree=False)


@admin_requis
@require_POST
def acces_activer(request, pk):
    """Couper ou rendre l'accès d'un compte. On ne peut ni se couper soi-même, ni couper le dernier administrateur."""
    compte = get_object_or_404(_comptes(), pk=pk)
    nom = compte.get_full_name() or compte.username
    if compte.pk == request.user.pk:
        messages.error(request, "Vous ne pouvez pas couper votre propre accès.")
    elif compte.is_active and est_admin(compte) and _nb_admins_actifs() <= 1:
        messages.error(request, "C'est le dernier administrateur : donnez d'abord ce rôle à quelqu'un d'autre.")
    else:
        compte.is_active = not compte.is_active
        compte.save(update_fields=["is_active"])
        messages.success(request, f"Accès de {nom} rendu." if compte.is_active else
                         f"Accès de {nom} coupé : il ne peut plus se connecter. Rien n'est effacé.")
    return redirect("acces")
