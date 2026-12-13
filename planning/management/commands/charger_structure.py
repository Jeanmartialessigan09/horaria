"""Installe la structure d'un client (établissements, salles, matières, classes, administrateur, apparence) à partir
d'un fichier JSON, sur une base VIDE. Rien de propre à un client n'est écrit dans le code : tout est dans son fichier.

    python manage.py migrate
    python manage.py charger_structure chemin\\vers\\client.json            # structure seule, prête à remplir
    python manage.py charger_structure chemin\\vers\\client.json --exemple  # + enseignants et emplois du temps inventés

Le mot de passe de l'administrateur n'est jamais affiché : il est écrit dans ACCES.txt, à côté du fichier JSON
(ou lu dans HORARIA_ADMIN_MDP). Voir docs/exemple-structure.json pour le format.
"""
import base64
import json
import os
import random
from datetime import time
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from comptes.directeurs import mot_de_passe_provisoire
from comptes.models import Profil
from planning import exemple
from planning.forms import LOGO_MAX, type_image
from planning.models import COULEURS, Apparence, Classe, Enseignant, Etablissement, Matiere, Salle


def _heure(texte, defaut):
    if not texte:
        return defaut
    h, m = texte.split(":")
    return time(int(h), int(m))


class Command(BaseCommand):
    help = "Installe la structure d'un client à partir d'un fichier JSON (base vide seulement)."

    def add_arguments(self, parser):
        parser.add_argument("fichier", help="Fichier JSON du client.")
        parser.add_argument("--exemple", action="store_true",
                            help="Ajoute des enseignants et des emplois du temps inventés, pour une démonstration.")

    def handle(self, *args, **options):
        exemple_demande = options["exemple"]
        chemin = Path(options["fichier"])
        try:
            donnees = json.loads(chemin.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise CommandError(f"Fichier illisible : {e}")
        if Etablissement.objects.exists() or Enseignant.objects.exists():
            raise CommandError("La base contient déjà des données : la structure ne se charge que sur une base vide.")
        domaines = donnees.get("domaines", {})
        mdp = os.environ.get("HORARIA_ADMIN_MDP") or mot_de_passe_provisoire()
        random.seed(donnees.get("graine", 2026))
        with transaction.atomic():
            self.apparence(donnees.get("apparence", {}), chemin.parent)
            plans = []
            for e in donnees["etablissements"]:
                etab, classes = self.etablissement(e, domaines)
                plans.append((etab, e, classes))
            compte = self.administrateur(donnees.get("administrateur", {}), mdp)
            if exemple_demande:
                bilan = exemple.remplir(plans, domaines)
        acces = chemin.parent / "ACCES.txt"
        if not os.environ.get("HORARIA_ADMIN_MDP"):
            acces.write_text(f"Compte administrateur ({Apparence.actuelle().nom})\n\nIdentifiant : {compte.username}\n"
                             f"Mot de passe provisoire : {mdp}\n\nÀ changer après la première connexion "
                             "(« Mot de passe », en haut de l'écran).\n", encoding="utf-8")
        resume = ", ".join(f"{etab.nom} ({len(classes)} classes)" for etab, _, classes in plans)
        self.stdout.write(self.style.SUCCESS(f"Structure installée : {resume}."))
        if exemple_demande:
            self.stdout.write(self.style.SUCCESS(f"Exemple : {bilan}."))
        if not os.environ.get("HORARIA_ADMIN_MDP"):
            self.stdout.write(f"Identifiant et mot de passe de l'administrateur : dans {acces}")

    def apparence(self, a, dossier):
        app = Apparence.actuelle()
        app.nom = a.get("nom", app.nom)[:60]
        app.sous_titre = a.get("sous_titre", "")[:120]
        app.couleur = a.get("couleur", app.couleur)
        if a.get("logo"):
            contenu = (dossier / a["logo"]).read_bytes()
            mime = type_image(contenu[:16])
            if not mime or len(contenu) > LOGO_MAX:
                raise CommandError("Logo refusé : PNG, JPEG ou WebP de 300 Ko au plus.")
            app.logo = f"data:{mime};base64,{base64.b64encode(contenu).decode('ascii')}"
        try:
            app.full_clean()
        except ValidationError as e:
            raise CommandError(f"Apparence : {' '.join(e.messages)}")
        app.save()

    def etablissement(self, e, domaines):
        etab = Etablissement(nom=e["nom"], code=e["code"], type=e.get("type", "superieur"), ville=e.get("ville", ""),
                             heure_debut=_heure(e.get("heure_debut"), time(8)),
                             heure_fin=_heure(e.get("heure_fin"), time(18)), samedi=e.get("samedi", False))
        try:
            etab.full_clean()
        except ValidationError as err:
            raise CommandError(f"Établissement « {e['nom']} » : {' '.join(err.messages)}")
        etab.save()
        for nom in e.get("salles", []):
            Salle.objects.create(etablissement=etab, nom=nom)
        noms_matieres = []
        for c in e.get("classes", []):
            if c.get("domaine") and c["domaine"] not in domaines:
                raise CommandError(f"Classe « {c['nom']} » : domaine « {c['domaine']} » inconnu.")
            for m in domaines.get(c.get("domaine"), {}):
                if m not in noms_matieres:
                    noms_matieres.append(m)
        for m in e.get("matieres", []):
            if m not in noms_matieres:
                noms_matieres.append(m)
        for i, m in enumerate(noms_matieres):
            Matiere.objects.create(etablissement=etab, nom=m, couleur=COULEURS[i % len(COULEURS)][0])
        classes = [Classe.objects.create(etablissement=etab, nom=c["nom"], niveau=c.get("niveau", ""),
                                         filiere=c.get("filiere", ""), effectif=c.get("effectif"))
                   for c in e.get("classes", [])]
        return etab, classes

    def administrateur(self, a, mdp):
        User = get_user_model()
        identifiant = a.get("identifiant", "admin")
        if User.objects.filter(username__iexact=identifiant).exists():
            raise CommandError(f"L'identifiant « {identifiant} » existe déjà.")
        compte = User.objects.create_user(identifiant, password=mdp, first_name=a.get("prenoms", ""),
                                          last_name=a.get("nom", "").upper())
        Profil.objects.create(user=compte, role=Profil.ADMIN)
        return compte
