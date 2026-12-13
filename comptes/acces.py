"""Qui voit quoi, qui modifie quoi. Toutes les vues passent par ces fonctions.

- Administrateur (rôle « Administrateur » ou superutilisateur) : tout, dans tous les établissements.
- Direction : voit et gère ses établissements.
- Inspection : voit tous les établissements (même ceux créés après elle), sans rien modifier.
Il n'y a pas de compte enseignant.
"""
from functools import wraps

from django.contrib.auth.decorators import login_required, user_passes_test
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404

from planning.models import Etablissement

from .models import Profil


def profil(user):
    return getattr(user, "profil", None) if user.is_authenticated else None


def est_admin(user):
    if not user.is_authenticated or not user.is_active:
        return False
    if user.is_superuser:
        return True
    p = profil(user)
    return bool(p and p.role == Profil.ADMIN)


def role(user):
    if est_admin(user):
        return "admin"
    p = profil(user)
    return p.role if p else None


def nom_role(user):
    if est_admin(user):
        return "Administrateur"
    p = profil(user)
    return p.get_role_display() if p else "Sans rôle"


def etablissements_visibles(user):
    if est_admin(user):
        return Etablissement.objects.all()
    p = profil(user)
    if not p:
        return Etablissement.objects.none()
    if p.role == Profil.INSPECTEUR:
        return Etablissement.objects.all()
    if p.role == Profil.DIRECTION:
        return p.etablissements.all()
    return Etablissement.objects.none()


def peut_gerer(user, etablissement):
    if est_admin(user):
        return True
    p = profil(user)
    return bool(p and p.role == Profil.DIRECTION and p.etablissements.filter(pk=etablissement.pk).exists())


def peut_suivre(user):
    """Accès aux tableaux de suivi (où sont-ils, enseignants, heures faites)."""
    return role(user) in ("admin", Profil.DIRECTION, Profil.INSPECTEUR)


# Réservé à l'administrateur : les autres sont renvoyés vers la page de connexion.
admin_requis = user_passes_test(est_admin)


def etablissement_requis(gerer=False, suivre=False):
    """Charge l'établissement de l'adresse (/e/<code>/…) et vérifie l'accès.
    Un établissement que l'on ne peut pas voir répond 404 : on ne révèle pas qu'il existe."""
    def decorateur(vue):
        @login_required
        @wraps(vue)
        def enveloppe(request, code, *args, **kwargs):
            etab = get_object_or_404(Etablissement, code=code)
            if not etablissements_visibles(request.user).filter(pk=etab.pk).exists():
                raise Http404
            if gerer and not peut_gerer(request.user, etab):
                raise PermissionDenied
            if suivre and not peut_suivre(request.user):
                raise PermissionDenied
            request.etablissement = etab
            return vue(request, etab, *args, **kwargs)
        return enveloppe
    return decorateur


def suivi_requis(vue):
    @login_required
    @wraps(vue)
    def enveloppe(request, *args, **kwargs):
        if not peut_suivre(request.user):
            raise PermissionDenied
        return vue(request, *args, **kwargs)
    return enveloppe
