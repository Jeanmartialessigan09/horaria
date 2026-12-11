"""Le directeur d'un établissement : créé en même temps que l'établissement, ou choisi parmi les directeurs
existants (un même directeur peut gérer plusieurs établissements)."""
import re
import secrets

from django import forms
from django.contrib.auth import get_user_model
from django.db import transaction

from planning.services import sans_accents

from .models import Profil

# Sans les caractères qu'on confond à l'écrit (0/O, 1/l/I)
ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def mot_de_passe_provisoire():
    """12 caractères au hasard, en 3 groupes faciles à recopier : « Kx7m-Pq2r-9Tz4 »."""
    return "-".join("".join(secrets.choice(ALPHABET) for _ in range(4)) for _ in range(3))


def identifiant_libre(prenoms, nom):
    """« Mariam KONÉ » → « mariam.kone » (puis « mariam.kone2 »… si l'identifiant est déjà pris)."""
    premier = (prenoms.split() or [""])[0]
    base = re.sub(r"[^a-z0-9.]", "", sans_accents(f"{premier}.{nom}".replace(" ", ""))).strip(".")[:30] or "directeur"
    User = get_user_model()
    identifiant, n = base, 1
    while User.objects.filter(username__iexact=identifiant).exists():
        n += 1
        identifiant = f"{base}{n}"
    return identifiant


def directeurs():
    return (get_user_model().objects.filter(profil__role=Profil.DIRECTION, is_active=True)
            .prefetch_related("profil__etablissements").order_by("last_name", "first_name", "username"))


class ChoixDirecteur(forms.ModelChoiceField):
    def label_from_instance(self, u):
        etabs = ", ".join(e.nom for e in u.profil.etablissements.all())
        nom = u.get_full_name() or u.username
        return f"{nom} ({u.username})" + (f" · déjà directeur de : {etabs}" if etabs else "")


class DirecteurForm(forms.Form):
    NOUVEAU, EXISTANT = "nouveau", "existant"
    choix = forms.ChoiceField(label="Directeur", widget=forms.RadioSelect, initial=NOUVEAU, choices=[
        (NOUVEAU, "Créer un nouveau directeur"), (EXISTANT, "Choisir un directeur qui a déjà un compte")])
    prenoms = forms.CharField(label="Prénom(s)", max_length=100, required=False)
    nom = forms.CharField(label="Nom", max_length=100, required=False)
    identifiant = forms.CharField(
        label="Identifiant de connexion", max_length=40, required=False,
        help_text="Facultatif : laissez vide, il est fabriqué à partir du nom (ex. « mariam.kone »).")
    existant = ChoixDirecteur(label="Directeur existant", queryset=None, required=False,
                              empty_label="— Choisir —")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["existant"].queryset = directeurs()
        if not self.fields["existant"].queryset.exists():
            self.fields["choix"].choices = self.fields["choix"].choices[:1]

    def clean_identifiant(self):
        identifiant = self.cleaned_data["identifiant"].strip()
        if identifiant and not re.fullmatch(r"[A-Za-z0-9.@+_-]+", identifiant):
            raise forms.ValidationError("Lettres sans accents, chiffres et . - _ seulement, sans espace.")
        if identifiant and get_user_model().objects.filter(username__iexact=identifiant).exists():
            raise forms.ValidationError("Cet identifiant est déjà pris.")
        return identifiant

    def clean(self):
        d = super().clean()
        if d.get("choix") == self.EXISTANT:
            if not d.get("existant"):
                self.add_error("existant", "Choisissez le directeur dans la liste.")
        else:
            for champ in ("prenoms", "nom"):
                if not (d.get(champ) or "").strip():
                    self.add_error(champ, "Ce champ est obligatoire.")
        return d

    @transaction.atomic
    def enregistrer(self, etablissement):
        """Rattache le directeur à l'établissement. Renvoie (compte, mot de passe provisoire ou None)."""
        d = self.cleaned_data
        if d["choix"] == self.EXISTANT:
            compte = d["existant"]
            compte.profil.etablissements.add(etablissement)
            return compte, None
        mdp = mot_de_passe_provisoire()
        prenoms, nom = d["prenoms"].strip(), d["nom"].strip()
        compte = get_user_model().objects.create_user(
            d["identifiant"] or identifiant_libre(prenoms, nom), password=mdp, first_name=prenoms, last_name=nom.upper())
        Profil.objects.create(user=compte, role=Profil.DIRECTION).etablissements.add(etablissement)
        return compte, mdp
