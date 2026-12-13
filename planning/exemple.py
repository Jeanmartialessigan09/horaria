"""Remplit des classes déjà créées avec un exemple réaliste, pour une démonstration :
enseignants inventés (numéros 07 00 … fictifs), services, emplois du temps et quatre semaines d'appel.

Chaque cours passe par les mêmes contrôles que la saisie à la main (enseignant, classe et salle jamais en double).
Les enseignants d'une même matière sont partagés entre les établissements, comme dans la réalité.
"""
import random
from datetime import time, timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.utils import timezone

from . import services
from .models import Charge, Enseignant, Matiere, Pointage, Salle, Seance

NOMS = ["KOUAMÉ", "KONÉ", "TRAORÉ", "N'GUESSAN", "BAMBA", "DIALLO", "OUATTARA", "GNAGNE", "TANO", "COULIBALY", "YAPO",
        "AKÉ", "DOUMBIA", "ASSI", "KOFFI", "SORO", "KOUASSI", "YAO", "BROU", "AKA", "DIABATÉ", "TOURÉ", "ESSIS", "KACOU",
        "ADOU", "GNAHORÉ", "SANOGO", "FOFANA", "N'DRI", "AMANI", "DJÉ", "LOBA", "SEKA", "ZADI", "BLÉ", "GOHI"]
PRENOMS = ["Konan Éric", "Mariam", "Ibrahim", "Aya Christelle", "Souleymane", "Fatoumata", "Adama", "Marie-Laure",
           "Kouadio Serge", "Aminata", "Jean-Claude", "N'Dri Patrick", "Salif", "Adjoua Pélagie", "Amenan Rachel",
           "Nanga Moussa", "Yves", "Prisca", "Wilfried", "Grâce", "Franck", "Josiane", "Arnaud", "Awa", "Didier",
           "Estelle", "Hervé", "Nadège", "Olivier", "Ruth", "Thierry", "Vanessa"]
HEURES_MAX = 16  # heures de cours par semaine et par enseignant dans l'exemple


def remplir(plans, domaines):
    """plans : [(établissement, sa description JSON, ses classes)]. Renvoie un petit bilan."""
    reserve = {}  # matière → [[enseignant, minutes déjà données]]
    noms = [(n, p) for n in NOMS for p in PRENOMS]
    random.shuffle(noms)
    compteur = [0]

    def enseignant_pour(matiere, etab, minutes):
        liste = reserve.setdefault(matiere, [])
        libres = [x for x in liste if x[1] + minutes <= HEURES_MAX * 60]
        if libres:
            choix = min(libres, key=lambda x: x[1])
        else:
            compteur[0] += 1
            nom, prenoms = noms[compteur[0] % len(noms)]
            e = Enseignant.objects.create(matricule=f"EX-{compteur[0]:04d}", nom=nom, prenoms=prenoms,
                                          telephone=f"07 00 00 {compteur[0] // 100:02d} {compteur[0] % 100:02d}")
            choix = [e, 0]
            liste.append(choix)
        choix[1] += minutes
        choix[0].etablissements.add(etab)
        return choix[0]

    seances = []
    for etab, description, classes in plans:
        matieres = {m.nom: m for m in Matiere.objects.filter(etablissement=etab)}
        salles = list(Salle.objects.filter(etablissement=etab))
        speciales = {m: s for s in salles for m, nom in description.get("salles_par_matiere", {}).items()
                     if s.nom == nom}
        ordinaires = [s for s in salles if s not in speciales.values()] or salles
        par_nom = {c["nom"]: c for c in description.get("classes", [])}
        for i, classe in enumerate(classes):
            heures = domaines.get(par_nom[classe.nom].get("domaine"), {})
            salle_classe = ordinaires[i % len(ordinaires)] if ordinaires else None
            for matiere, h in heures.items():
                prof = enseignant_pour(matiere, etab, h * 60)
                charge = Charge.objects.create(classe=classe, matiere=matieres[matiere], enseignant=prof,
                                               heures_hebdo=Decimal(h))
                salle = speciales.get(matiere, salle_classe)
                for bloc in [2] * (h // 2) + [1] * (h % 2):
                    seances += placer(charge, bloc, salle, salles, i)
    for etab, _, _ in plans:
        pointer_quatre_semaines(etab, [s for s in seances if s.charge.classe.etablissement_id == etab.pk])
    absence_du_jour(plans[0][0])
    return (f"{Enseignant.objects.count()} enseignants, {len(seances)} cours par semaine, "
            f"{Pointage.objects.count()} séances pointées")


def creneaux(etab, heures, samedi):
    """Débuts possibles d'un bloc de N heures : pas de cours entre 12 h et 14 h, samedi matin seulement."""
    fin_jour = time(12) if samedi else etab.heure_fin
    resultat = []
    for h in range(etab.heure_debut.hour, 20):
        debut, fin = time(h), time(h + heures) if h + heures < 24 else None
        if fin is None or fin > fin_jour or debut < etab.heure_debut:
            continue
        if debut < time(14) and fin > time(12):
            continue
        resultat.append((debut, fin))
    return resultat


def placer(charge, heures, salle, salles, decalage):
    """Premier créneau libre : d'abord les jours où la matière n'est pas encore placée et les jours les moins chargés."""
    etab = charge.classe.etablissement
    jours = [j for j, _ in etab.jours]
    deja = set(Seance.objects.filter(charge=charge).values_list("jour", flat=True))
    charge_jour = {j: 0 for j in jours}
    for s in Seance.objects.filter(charge__classe=charge.classe):
        charge_jour[s.jour] += s.duree
    n = len(jours)
    jours.sort(key=lambda j: (j in deja, charge_jour[j] + (180 if j == 6 else 0), (j + decalage) % n))
    for jour in jours:
        liste = creneaux(etab, heures, jour == 6)
        if decalage % 2:
            liste = liste[len(liste) // 2:] + liste[:len(liste) // 2]
        for debut, fin in liste:
            for s in [salle] + [x for x in salles if x != salle]:
                try:
                    return [services.enregistrer_seance(charge, jour, debut, fin, s)]
                except ValidationError as e:
                    if not any("salle" in m for m in e.messages):
                        break  # enseignant ou classe occupés : inutile d'essayer une autre salle
    return []


def pointer_quatre_semaines(etab, seances):
    """Quatre semaines d'appel : surtout des cours faits, quelques absences et annulations, quelques oublis récents."""
    aujourd_hui = timezone.localdate()
    maintenant = timezone.localtime().time()
    motifs = ["Maladie", "Raison familiale", "Réunion pédagogique", "Sans justificatif"]
    for n in range(28, -1, -1):
        jour = aujourd_hui - timedelta(days=n)
        for s in seances:
            if s.jour != jour.isoweekday() or (n == 0 and s.fin > maintenant):
                continue
            if n < 3 and random.random() < 0.3:
                continue
            tirage = random.random()
            statut = Pointage.ABSENT if tirage < 0.05 else Pointage.ANNULE if tirage < 0.065 else Pointage.FAIT
            motif = random.choice(motifs) if statut == Pointage.ABSENT else "Examen" if statut == Pointage.ANNULE else ""
            services.pointer(s, jour, statut, None, motif)


def absence_du_jour(etab):
    """Un enseignant absent ce matin vers 10 h 30 (dernier jour de cours), pour « Où sont-ils maintenant ? »."""
    jour = timezone.localdate()
    while jour.isoweekday() > 5:
        jour -= timedelta(days=1)
    seance = (Seance.objects.filter(charge__classe__etablissement=etab, jour=jour.isoweekday(), debut__lte=time(10, 30),
                                    fin__gt=time(10, 30)).order_by("charge__classe__nom").first())
    if seance:  # remplace un éventuel « cours fait » déjà noté
        services.pointer(seance, jour, Pointage.ABSENT, None, "Maladie (prévenu par téléphone à 7 h 10)")
