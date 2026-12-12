"""Prépare une grille de la semaine (colonnes = jours, position verticale = heure) pour les gabarits."""
from datetime import time

from .models import JOURS, minutes


def construire(seances, debut=time(7, 0), fin=time(18, 0), samedi=False, titre_bloc="classe", masquer=None):
    """seances : séances déjà chargées (avec charge, classe, matière, enseignant, salle).
    titre_bloc : ce qu'on écrit sous la matière (« classe », « enseignant » ou les deux).
    masquer(seance) -> True : la séance s'affiche « Occupé (autre établissement) » sans détail."""
    seances = list(seances)
    if any(s.debut < debut for s in seances):
        debut = min(s.debut for s in seances)
    if any(s.fin > fin for s in seances):
        fin = max(s.fin for s in seances)
    if any(s.jour == 6 for s in seances):
        samedi = True
    d0, d1 = minutes(debut) - minutes(debut) % 60, minutes(fin) + (-minutes(fin)) % 60
    etendue = d1 - d0
    jours = JOURS if samedi else JOURS[:5]
    colonnes = []
    for numero, nom in jours:
        blocs = []
        for s in sorted((s for s in seances if s.jour == numero), key=lambda s: s.debut):
            cache = bool(masquer and masquer(s))
            blocs.append({
                "seance": s,
                "cache": cache,
                "haut": (minutes(s.debut) - d0) * 100 / etendue,
                "hauteur": s.duree * 100 / etendue,
                "couleur": "gris" if cache else s.charge.matiere.couleur,
                "court": s.duree <= 60,
                "detail": "" if cache else _detail(s, titre_bloc),
            })
        colonnes.append({"numero": numero, "nom": nom, "blocs": blocs})
    heures = [{"texte": f"{m // 60:02d}h", "haut": (m - d0) * 100 / etendue} for m in range(d0, d1, 60)]
    return {"colonnes": colonnes, "heures": heures, "hauteur_px": etendue * 1.1, "debut_min": d0, "etendue": etendue}


def _detail(s, titre_bloc):
    morceaux = []
    if titre_bloc in ("classe", "tout"):
        morceaux.append(str(s.charge.classe))
    if titre_bloc in ("enseignant", "tout"):
        morceaux.append(str(s.charge.enseignant))
    if s.salle:
        morceaux.append(s.salle.libelle)
    return " · ".join(morceaux)
