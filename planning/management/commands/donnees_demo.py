"""Remplit une base VIDE avec deux établissements de démonstration qui partagent des enseignants.

    python manage.py migrate
    python manage.py donnees_demo

Comptes créés : demo-admin, demo-direction, demo-inspecteur, demo-enseignant. Leur mot de passe n'est jamais
écrit dans le code : il est lu dans HORARIA_DEMO_MDP ou tiré au hasard et affiché une seule fois.
L'emploi du temps est placé automatiquement en passant par les mêmes contrôles que la saisie à la main.
"""
import os
import random
import secrets
from datetime import time, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from comptes.models import Profil
from planning import services
from planning.models import Charge, Classe, Enseignant, Etablissement, Matiere, Pointage, Salle, Seance

ENSEIGNANTS = {  # matricule: (nom, prénoms)
    "MEN-10231": ("KOUAMÉ", "Konan Éric"), "MEN-10458": ("KONÉ", "Mariam"), "MEN-10872": ("TRAORÉ", "Ibrahim"),
    "MEN-11025": ("N'GUESSAN", "Aya Christelle"), "MEN-11190": ("BAMBA", "Souleymane"),
    "MEN-11344": ("DIALLO", "Fatoumata"), "MEN-11502": ("OUATTARA", "Adama"), "MEN-11677": ("GNAGNE", "Marie-Laure"),
    "MEN-11803": ("TANO", "Kouadio Serge"), "MEN-11950": ("COULIBALY", "Aminata"), "MEN-12116": ("YAPO", "Jean-Claude"),
    "MEN-12287": ("AKÉ", "N'Dri Patrick"), "MEN-12430": ("DOUMBIA", "Salif"), "MEN-12594": ("ASSI", "Adjoua Pélagie"),
    "MEN-12761": ("KOFFI", "Amenan Rachel"), "MEN-12905": ("SORO", "Nanga Moussa"),
}
LYCEE = {
    "matieres": {"Mathématiques": "bleu", "Physique-Chimie": "violet", "SVT": "vert", "Français": "orange",
                 "Anglais": "rose", "Histoire-Géographie": "jaune", "Philosophie": "cyan", "EPS": "olive"},
    "profs": {"Mathématiques": ["MEN-10231", "MEN-10458"], "Physique-Chimie": ["MEN-10872", "MEN-11025"],
              "SVT": ["MEN-11190"], "Français": ["MEN-11502", "MEN-11677"], "Anglais": ["MEN-11344"],
              "Histoire-Géographie": ["MEN-11803"], "Philosophie": ["MEN-11950"], "EPS": ["MEN-12116"]},
    "classes": [  # nom, niveau, filière, effectif, {matière: heures}
        ("2nde C", "Seconde", "Scientifique", 52, {"Mathématiques": 5, "Physique-Chimie": 4, "SVT": 2, "Français": 4, "Anglais": 3, "Histoire-Géographie": 3, "EPS": 2}),
        ("2nde A", "Seconde", "Littéraire", 58, {"Mathématiques": 3, "Physique-Chimie": 2, "SVT": 2, "Français": 5, "Anglais": 4, "Histoire-Géographie": 4, "EPS": 2}),
        ("1ère D", "Première", "Sciences expérimentales", 49, {"Mathématiques": 4, "Physique-Chimie": 4, "SVT": 4, "Français": 4, "Anglais": 3, "Histoire-Géographie": 2, "EPS": 2}),
        ("Tle C", "Terminale", "Mathématiques et sciences physiques", 41, {"Mathématiques": 6, "Physique-Chimie": 5, "SVT": 2, "Français": 3, "Anglais": 2, "Philosophie": 3, "Histoire-Géographie": 2, "EPS": 2}),
        ("Tle D", "Terminale", "Sciences expérimentales", 47, {"Mathématiques": 4, "Physique-Chimie": 4, "SVT": 5, "Français": 3, "Anglais": 2, "Philosophie": 3, "Histoire-Géographie": 2, "EPS": 2}),
        ("Tle A2", "Terminale", "Lettres et langues", 55, {"Mathématiques": 2, "Français": 5, "Anglais": 4, "Philosophie": 6, "Histoire-Géographie": 4, "EPS": 2}),
    ],
    "salles": ["Salle 1", "Salle 2", "Salle 3", "Salle 4", "Salle 5", "Salle 6", "Labo Physique", "Labo SVT", "Terrain"],
    "salle_matiere": {"EPS": "Terrain"},
}
BTS = {
    "matieres": {"Algorithmique": "bleu", "Bases de données": "violet", "Réseaux": "cyan", "Mathématiques": "vert",
                 "Anglais technique": "rose", "Communication": "orange"},
    "profs": {"Algorithmique": ["MEN-12287"], "Bases de données": ["MEN-12430"], "Réseaux": ["MEN-12594"],
              "Mathématiques": ["MEN-10231"], "Anglais technique": ["MEN-11344"], "Communication": ["MEN-12761"]},
    "classes": [
        ("BTS Info 1", "BTS 1re année", "Informatique développeur d'applications", 34, {"Algorithmique": 6, "Bases de données": 4, "Réseaux": 3, "Mathématiques": 4, "Anglais technique": 2, "Communication": 2}),
        ("BTS Info 2", "BTS 2e année", "Informatique développeur d'applications", 29, {"Algorithmique": 5, "Bases de données": 5, "Réseaux": 4, "Mathématiques": 3, "Anglais technique": 2, "Communication": 2}),
        ("BTS RIT 1", "BTS 1re année", "Réseaux informatiques et télécoms", 31, {"Réseaux": 6, "Algorithmique": 3, "Mathématiques": 4, "Anglais technique": 2, "Communication": 2}),
    ],
    "salles": ["B1", "B2", "B3", "Labo Réseaux", "Salle machines"],
    "salle_matiere": {"Réseaux": "Labo Réseaux", "Algorithmique": "Salle machines"},
}
DEBUTS = [time(7, 0), time(9, 0), time(10, 0), time(14, 0), time(15, 0), time(16, 0)]


class Command(BaseCommand):
    help = "Crée deux établissements de démonstration avec leur emploi du temps et un mois de pointages."

    def handle(self, *args, **options):
        if Etablissement.objects.exists() or Enseignant.objects.exists():
            raise CommandError("La base contient déjà des données : la démonstration ne se lance que sur une base vide.")
        mdp = os.environ.get("HORARIA_DEMO_MDP") or secrets.token_urlsafe(12)
        random.seed(2026)
        with transaction.atomic():
            profs = {m: Enseignant.objects.create(matricule=m, nom=n, prenoms=p,
                                                  telephone=f"07 {random.randint(10, 99)} {random.randint(10, 99)} {random.randint(10, 99)} {random.randint(10, 99)}")
                     for m, (n, p) in ENSEIGNANTS.items()}
            lycee = Etablissement.objects.create(nom="Lycée moderne Les Cocotiers", code="lycee-cocotiers",
                                                 type="lycee", ville="Cocody, Abidjan", heure_debut=time(7, 0),
                                                 heure_fin=time(18, 0), samedi=True)
            ispa = Etablissement.objects.create(nom="Institut Polytechnique d'Abidjan", code="ispa", type="superieur",
                                                ville="Plateau, Abidjan", heure_debut=time(7, 0), heure_fin=time(18, 0))
            places = self.remplir(lycee, LYCEE, profs) + self.remplir(ispa, BTS, profs)
            self.pointages(lycee, places)
            self.pointages(ispa, places)
            self.comptes(mdp, lycee, ispa, profs["MEN-10231"])
            self.absence_du_jour(lycee)
        n = Seance.objects.count()
        self.stdout.write(self.style.SUCCESS(f"Démonstration prête : 2 établissements, {n} séances par semaine, "
                                             f"{Pointage.objects.count()} pointages."))
        if not os.environ.get("HORARIA_DEMO_MDP"):
            self.stdout.write(f"Mot de passe commun des comptes demo-* (affiché une seule fois) : {mdp}")

    def remplir(self, etab, plan, profs):
        matieres = {nom: Matiere.objects.create(etablissement=etab, nom=nom, couleur=c) for nom, c in plan["matieres"].items()}
        salles = {nom: Salle.objects.create(etablissement=etab, nom=nom, capacite=random.choice([40, 50, 60]))
                  for nom in plan["salles"]}
        for liste in plan["profs"].values():
            for m in liste:
                profs[m].etablissements.add(etab)
        tour = {m: 0 for m in plan["profs"]}
        places = []
        salles_classes = [s for n, s in salles.items() if n not in plan["salle_matiere"].values() and "Labo" not in n]
        for i, (nom, niveau, filiere, effectif, heures) in enumerate(plan["classes"]):
            classe = Classe.objects.create(etablissement=etab, nom=nom, niveau=niveau, filiere=filiere, effectif=effectif)
            salle_classe = salles_classes[i % len(salles_classes)]
            for matiere, h in heures.items():
                liste = plan["profs"][matiere]
                prof = profs[liste[tour[matiere] % len(liste)]]
                tour[matiere] += 1
                charge = Charge.objects.create(classe=classe, matiere=matieres[matiere], enseignant=prof,
                                               heures_hebdo=Decimal(h))
                salle = salles.get(plan["salle_matiere"].get(matiere), salle_classe)
                blocs = [2] * (h // 2) + [1] * (h % 2)
                for b in blocs:
                    places += self.placer(charge, b, salle, list(salles.values()), i)
        return places

    @staticmethod
    def placer(charge, heures, salle, toutes_salles, decalage):
        """Cherche le premier créneau libre : jours où la matière n'est pas encore placée d'abord."""
        etab = charge.classe.etablissement
        jours = [j for j, _ in etab.jours]
        deja = set(Seance.objects.filter(charge=charge).values_list("jour", flat=True))
        charge_jour = {j: 0 for j in jours}
        for s in Seance.objects.filter(charge__classe=charge.classe):
            charge_jour[s.jour] += s.duree
        jours = sorted(jours, key=lambda j: (j in deja, charge_jour[j] + (120 if j == 6 else 0), (j + decalage) % len(jours)))
        for jour in jours:
            debuts = DEBUTS if jour != 6 else DEBUTS[:3]  # samedi matin seulement
            for debut in debuts[decalage % 2:] + debuts[:decalage % 2]:
                fin = time(debut.hour + heures, debut.minute)
                if debut < time(12) < fin or fin > etab.heure_fin or (debut.hour < 12 and fin > time(12)):
                    continue  # pas de cours entre 12 h et 14 h
                for s in [salle] + [x for x in toutes_salles if x != salle]:
                    try:
                        return [services.enregistrer_seance(charge, jour, debut, fin, s)]
                    except ValidationError as e:
                        if not any("salle" in m for m in e.messages):
                            break  # enseignant ou classe occupés : inutile d'essayer une autre salle
        return []

    @staticmethod
    def pointages(etab, places):
        """Quatre semaines de pointages : surtout des cours faits, quelques absences et annulations."""
        aujourd_hui = timezone.localdate()
        maintenant = timezone.localtime().time()
        seances = [s for s in places if s.charge.classe.etablissement_id == etab.pk]
        motifs = ["Maladie", "Raison familiale", "Réunion pédagogique à la DRENA", "Sans justificatif"]
        for n in range(28, -1, -1):
            jour = aujourd_hui - timedelta(days=n)
            for s in seances:
                if s.jour != jour.isoweekday() or (n == 0 and s.fin > maintenant):
                    continue
                tirage = random.random()
                statut = Pointage.ABSENT if tirage < 0.05 else Pointage.ANNULE if tirage < 0.065 else Pointage.FAIT
                motif = random.choice(motifs) if statut == Pointage.ABSENT else "Examen blanc" if statut == Pointage.ANNULE else ""
                if n < 3 and random.random() < 0.3:
                    continue  # quelques séances récentes pas encore pointées
                services.pointer(s, jour, statut, None, motif)

    @staticmethod
    def absence_du_jour(etab):
        """Un enseignant absent ce matin à 10 h 30 (dernier jour ouvré), pour la page « Où sont-ils maintenant ? »."""
        jour = timezone.localdate()
        while jour.isoweekday() > 5:
            jour -= timedelta(days=1)
        seance = (Seance.objects.filter(charge__classe__etablissement=etab, jour=jour.isoweekday(),
                                        debut__lte=time(10, 30), fin__gt=time(10, 30)).order_by("charge__classe__nom").first())
        if seance and jour <= timezone.localdate():
            services.pointer(seance, jour, Pointage.ABSENT, None, "Maladie (prévenu par téléphone à 7 h 10)")

    @staticmethod
    def comptes(mdp, lycee, ispa, enseignant):
        User = get_user_model()
        User.objects.create_superuser("demo-admin", password=mdp, first_name="Équipe", last_name="Horaria")
        d = User.objects.create_user("demo-direction", password=mdp, first_name="Clarisse", last_name="Ahoua")
        Profil.objects.create(user=d, role=Profil.DIRECTION).etablissements.add(lycee)
        i = User.objects.create_user("demo-inspecteur", password=mdp, first_name="Bernard", last_name="Kacou")
        Profil.objects.create(user=i, role=Profil.INSPECTEUR).etablissements.add(lycee, ispa)
        e = User.objects.create_user("demo-enseignant", password=mdp, first_name=enseignant.prenoms, last_name=enseignant.nom)
        Profil.objects.create(user=e, role=Profil.ENSEIGNANT, enseignant=enseignant)
