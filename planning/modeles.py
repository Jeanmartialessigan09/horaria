"""Modèles prêts à l'emploi pour créer vite un établissement selon son type.

Chaque type propose ses horaires, ses niveaux (et séries ou filières), ses matières et ses salles.
On ne parle pas de 6e à l'université, ni de Licence au collège.
"""
import re
import unicodedata

from django.db import transaction
from django.utils.text import slugify

from .models import COULEURS, Classe, Etablissement, Matiere, Salle

MODELES = {
    "primaire": {
        "horaires": ("07:30", "16:30"), "samedi": False, "salles": 6,
        "niveaux": ["CP1", "CP2", "CE1", "CE2", "CM1", "CM2"],
        "groupes": True, "filieres": [], "titre_filieres": "",
        "matieres": ["Français", "Mathématiques", "Sciences et technologie", "Histoire-Géographie", "EDHC",
                     "Anglais", "EPS", "Arts et musique"],
    },
    "college": {
        "horaires": ("07:00", "17:00"), "samedi": False, "salles": 8,
        "niveaux": ["6e", "5e", "4e", "3e"],
        "groupes": True, "filieres": [], "titre_filieres": "",
        "matieres": ["Français", "Mathématiques", "Anglais", "Histoire-Géographie", "SVT", "Physique-Chimie",
                     "EDHC", "EPS", "Espagnol", "Allemand", "Arts plastiques"],
    },
    "lycee": {
        "horaires": ("07:00", "18:00"), "samedi": True, "salles": 10,
        "niveaux": ["Seconde", "Première", "Terminale"],
        "groupes": False, "titre_filieres": "Séries",
        "filieres": [("A", "A (littéraire)", True), ("C", "C (mathématiques)", True), ("D", "D (sciences expérimentales)", True)],
        "matieres": ["Français", "Mathématiques", "Anglais", "Histoire-Géographie", "Philosophie", "SVT",
                     "Physique-Chimie", "EDHC", "EPS", "Espagnol", "Allemand"],
    },
    "technique": {
        "horaires": ("07:00", "18:00"), "samedi": True, "salles": 10,
        "niveaux": ["Seconde", "Première", "Terminale"],
        "groupes": False, "titre_filieres": "Séries",
        "filieres": [("F1", "F1 (construction mécanique)", False), ("F2", "F2 (électronique)", True),
                     ("F3", "F3 (électrotechnique)", True), ("F4", "F4 (génie civil)", False),
                     ("G1", "G1 (techniques administratives)", True), ("G2", "G2 (gestion et comptabilité)", True)],
        "matieres": ["Mathématiques", "Français", "Anglais", "Physique appliquée", "Dessin technique",
                     "Technologie", "Travaux pratiques (atelier)", "Comptabilité", "Informatique", "EPS"],
    },
    "superieur": {
        "horaires": ("08:00", "18:00"), "samedi": True, "salles": 8,
        "niveaux": ["1re année", "2e année", "3e année (Licence)", "Master 1", "Master 2"],
        "niveaux_coches": ["1re année", "2e année"],
        "groupes": False, "titre_filieres": "Filières",
        "filieres": [("IDA", "IDA (informatique, développeur d'applications)", True),
                     ("FCGE", "FCGE (finance, comptabilité, gestion)", True),
                     ("RHCOM", "RHCOM (ressources humaines, communication)", False),
                     ("LOG", "Logistique", False), ("GEC", "Gestion commerciale", False),
                     ("RIT", "RIT (réseaux informatiques et télécoms)", False)],
        "matieres": ["Algorithmique", "Programmation", "Bases de données", "Réseaux", "Mathématiques",
                     "Statistiques", "Comptabilité", "Droit", "Économie", "Anglais", "Techniques d'expression",
                     "Gestion de projet"],
    },
    "autre": {
        "horaires": ("07:00", "18:00"), "samedi": False, "salles": 4,
        "niveaux": [], "groupes": False, "filieres": [], "titre_filieres": "", "matieres": [],
    },
}

ABREGES = {"Seconde": "2nde", "Première": "1ère", "Terminale": "Tle",
           "1re année": "1", "2e année": "2", "3e année (Licence)": "3", "Master 1": "M1", "Master 2": "M2"}


def noms_des_classes(type_, niveaux, filieres=(), groupes=1):
    """Liste de (nom, niveau, filière) à créer.
    collège : 6e 1, 6e 2… · lycée : 2nde A, Tle C… · supérieur : IDA 1, FCGE 2…"""
    modele = MODELES[type_]
    noms = []
    for niveau in niveaux:
        if modele["filieres"] and filieres:
            for f in filieres:
                nom = f"{f} {ABREGES[niveau]}" if type_ == "superieur" else f"{ABREGES.get(niveau, niveau)} {f}"
                noms.append((nom, niveau, f))
        elif groupes > 1:
            noms += [(f"{niveau} {g}", niveau, "") for g in range(1, groupes + 1)]
        else:
            noms.append((niveau, niveau, ""))
    return noms


def liste_libre(texte):
    """« Tle F3, Tle E ; 2nde F » → ["Tle F3", "Tle E", "2nde F"] (sans doublons, dans l'ordre)."""
    vus, resultat = set(), []
    for morceau in re.split(r"[,;\n]", texte or ""):
        m = " ".join(morceau.split())[:40]
        if m and m.casefold() not in vus:
            vus.add(m.casefold())
            resultat.append(m)
    return resultat


def code_libre(nom):
    """Code court à partir du nom, rendu unique : « Lycée de Cocody » → lycee-de-cocody(-2…)."""
    base = slugify(unicodedata.normalize("NFKD", nom))[:34].strip("-") or "etablissement"
    code, n = base, 2
    while Etablissement.objects.filter(code=code).exists():
        code, n = f"{base}-{n}", n + 1
    return code


@transaction.atomic
def creer_etablissement(donnees, classes, matieres, nb_salles):
    """Crée l'établissement, ses classes, ses matières (couleurs variées) et ses salles en une seule fois."""
    etab = Etablissement.objects.create(**donnees)
    vus = set()
    for nom, niveau, filiere in classes:
        if nom.casefold() not in vus:
            vus.add(nom.casefold())
            Classe.objects.create(etablissement=etab, nom=nom, niveau=niveau, filiere=filiere)
    couleurs = [c for c, _ in COULEURS if c != "gris"]
    uniques = {}
    for m in matieres:
        uniques.setdefault(m.casefold(), m)  # sans doublons, dans l'ordre
    for i, nom in enumerate(uniques.values()):
        Matiere.objects.create(etablissement=etab, nom=nom, couleur=couleurs[i % len(couleurs)])
    noms_salles = [f"Salle {i}" for i in range(1, nb_salles + 1)]
    if etab.type == "superieur" and noms_salles:
        noms_salles = ["Amphi A"] + noms_salles[:-1]
    for nom in noms_salles:
        Salle.objects.create(etablissement=etab, nom=nom)
    return etab
