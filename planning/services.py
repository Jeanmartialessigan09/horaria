"""Règles du planning. Les vues ne créent jamais une séance ou un pointage elles-mêmes : elles passent par ici."""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import NOMS_JOURS, Charge, Classe, Enseignant, Pointage, Salle, Seance, minutes

DUREE_MIN = 15  # minutes


def _h(heure):
    return heure.strftime("%H:%M")


def verifier_creneau(etab, jour, debut, fin):
    erreurs = []
    if jour not in dict(etab.jours):
        erreurs.append(f"{NOMS_JOURS.get(jour, 'Ce jour')} n'est pas un jour de cours dans cet établissement.")
    if fin <= debut:
        erreurs.append("L'heure de fin doit être après l'heure de début.")
    elif minutes(fin) - minutes(debut) < DUREE_MIN:
        erreurs.append(f"Une séance dure au moins {DUREE_MIN} minutes.")
    if debut < etab.heure_debut or fin > etab.heure_fin:
        erreurs.append(f"Les cours ont lieu entre {_h(etab.heure_debut)} et {_h(etab.heure_fin)}.")
    if debut.minute % 5 or fin.minute % 5:
        erreurs.append("Les heures se saisissent par tranches de 5 minutes (ex. 07:30, 09:25).")
    if erreurs:
        raise ValidationError(erreurs)


def conflits(charge, jour, debut, fin, salle=None, exclure=None):
    """Séances qui chevauchent ce créneau pour le même enseignant (dans TOUS ses établissements),
    la même classe ou la même salle. Deux séances qui se touchent (10:00-11:00 puis 11:00-12:00) ne se gênent pas."""
    qs = Seance.objects.filter(jour=jour, debut__lt=fin, fin__gt=debut).select_related(
        "charge__classe__etablissement", "charge__matiere", "charge__enseignant", "salle")
    if exclure:
        qs = qs.exclude(pk=exclure)
    cible = Q(charge__enseignant=charge.enseignant) | Q(charge__classe=charge.classe)
    if salle:
        cible |= Q(salle=salle)
    messages = []
    etab = charge.classe.etablissement
    for s in qs.filter(cible):
        creneau = f"de {_h(s.debut)} à {_h(s.fin)}"
        autre = s.charge.classe.etablissement
        if s.charge.enseignant_id == charge.enseignant_id:
            if autre.pk != etab.pk:
                messages.append(f"{charge.enseignant} a déjà cours dans un autre établissement ({autre}) {creneau}.")
            else:
                messages.append(f"{charge.enseignant} a déjà cours avec la {s.charge.classe} {creneau}.")
        if s.charge.classe_id == charge.classe_id:
            messages.append(f"La {charge.classe} a déjà {s.charge.matiere} {creneau}.")
        if salle and s.salle_id == salle.pk:
            messages.append(f"{salle.libelle[:1].upper()}{salle.libelle[1:]} est déjà occupée par la {s.charge.classe} {creneau}.")
    return list(dict.fromkeys(messages))  # sans doublon, dans l'ordre


@transaction.atomic
def enregistrer_seance(charge, jour, debut, fin, salle=None, seance=None):
    """Crée ou modifie une séance après contrôle. Les lignes de l'enseignant, de la classe et de la salle sont
    verrouillées : deux personnes qui saisissent en même temps ne peuvent pas créer un conflit."""
    etab = charge.classe.etablissement
    if salle and salle.etablissement_id != etab.pk:
        raise ValidationError("Cette salle appartient à un autre établissement.")
    verifier_creneau(etab, jour, debut, fin)
    Enseignant.objects.select_for_update().filter(pk=charge.enseignant_id).exists()
    Classe.objects.select_for_update().filter(pk=charge.classe_id).exists()
    if salle:
        Salle.objects.select_for_update().filter(pk=salle.pk).exists()
    problemes = conflits(charge, jour, debut, fin, salle, exclure=seance.pk if seance else None)
    if problemes:
        raise ValidationError(problemes)
    seance = seance or Seance()
    seance.charge, seance.jour, seance.debut, seance.fin, seance.salle = charge, jour, debut, fin, salle
    seance.save()
    return seance


@transaction.atomic
def pointer(seance, date, statut, user, motif=""):
    """Enregistre (ou corrige) ce qui s'est passé pour une séance à une date."""
    if statut not in dict(Pointage.STATUTS):
        raise ValidationError("Statut inconnu.")
    if date.isoweekday() != seance.jour:
        raise ValidationError(f"Cette séance a lieu le {seance.get_jour_display().lower()}, pas le {date:%d/%m/%Y}.")
    if date > timezone.localdate() and statut != Pointage.ANNULE:
        raise ValidationError("On ne peut pas pointer à l'avance un cours fait ou une absence.")
    charge = seance.charge
    pointage, _ = Pointage.objects.select_for_update().update_or_create(
        seance=seance, date=date,
        defaults={"etablissement": charge.classe.etablissement, "enseignant": charge.enseignant,
                  "classe": charge.classe, "matiere": charge.matiere, "debut": seance.debut, "fin": seance.fin,
                  "statut": statut, "motif": motif[:200], "saisi_par": user})
    return pointage


def seances_du_moment(moment, etablissements):
    """Séances en cours à cet instant (date et heure locales)."""
    moment = timezone.localtime(moment)
    t = moment.time().replace(second=0, microsecond=0)
    return (Seance.objects.filter(jour=moment.isoweekday(), debut__lte=t, fin__gt=t,
                                  charge__classe__etablissement__in=etablissements)
            .select_related("charge__classe__etablissement", "charge__matiere", "charge__enseignant", "salle")
            .order_by("charge__classe__etablissement__nom", "charge__classe__nom"))


def compter_jours(debut, fin):
    """Nombre de lundis, mardis… entre deux dates incluses : {1: 4, 2: 4, …}."""
    compte = defaultdict(int)
    jour = debut
    while jour <= fin:
        compte[jour.isoweekday()] += 1
        jour += timedelta(days=1)
    return compte


def suivi_des_heures(etab, debut, fin):
    """Pour chaque service (classe × matière × enseignant) : heures dues, planifiées, prévues sur la période,
    faites, absences et séances passées non pointées. Les heures sont en minutes."""
    aujourd_hui = timezone.localdate()
    jours_periode = compter_jours(debut, fin)
    jours_passes = compter_jours(debut, min(fin, aujourd_hui)) if debut <= aujourd_hui else {}
    pointages = defaultdict(lambda: {"fait": 0, "absent": 0, "annule": 0, "nb": 0})
    for p in Pointage.objects.filter(etablissement=etab, date__range=(debut, fin)):
        cle = (p.classe_id, p.matiere_id, p.enseignant_id)
        pointages[cle][p.statut] += p.duree if p.statut == Pointage.FAIT else 1
        if p.seance_id and p.date <= aujourd_hui:
            pointages[cle]["nb"] += 1
    lignes = []
    charges = (Charge.objects.filter(classe__etablissement=etab)
               .select_related("classe", "matiere", "enseignant").prefetch_related("seances"))
    for c in charges:
        seances = list(c.seances.all())
        p = pointages[(c.classe_id, c.matiere_id, c.enseignant_id)]
        prevues = sum(s.duree * jours_periode.get(s.jour, 0) for s in seances)
        a_pointer = sum(jours_passes.get(s.jour, 0) for s in seances)
        passees = sum(s.duree * jours_passes.get(s.jour, 0) for s in seances)
        lignes.append({
            "charge": c,
            "dues": int(c.heures_hebdo * 60),
            "planifiees": sum(s.duree for s in seances),
            "prevues": prevues,
            "passees": passees,
            "faites": p["fait"],
            "absences": p["absent"],
            "annules": p["annule"],
            "non_pointees": max(a_pointer - p["nb"], 0),
            "taux": round(p["fait"] * 100 / passees) if passees else None,  # sur les jours déjà passés
        })
    return lignes


# ------------------------------------------------------------------ recherche et situation d'un enseignant
def sans_accents(texte):
    """« KOUAMÉ Éric » → « kouame eric » : pour comparer sans se soucier des accents ni des majuscules."""
    import unicodedata
    decompose = unicodedata.normalize("NFKD", str(texte))
    return "".join(c for c in decompose if not unicodedata.combining(c)).casefold()


def correspond(cle, *textes):
    """Vrai si un mot d'un des textes commence par la clé (« kou » trouve « KOUAMÉ », « eri » trouve « Éric »),
    ou si la clé entière est au début du texte (« tle c » trouve « Tle C »)."""
    for texte in textes:
        t = sans_accents(texte)
        if t.startswith(cle) or any(mot.startswith(cle) for mot in t.replace("-", " ").replace("'", " ").split()):
            return True
    return False


def suggestions(q, etablissements, limite=8):
    """Enseignants puis classes dont un mot commence par ce qui est tapé, dans les établissements visibles."""
    cle = sans_accents(q.strip())
    if not cle:
        return [], []
    enseignants = [e for e in Enseignant.objects.filter(etablissements__in=etablissements).distinct()
                   .prefetch_related("etablissements") if correspond(cle, e.nom, e.prenoms, e.matricule)][:limite]
    classes = [c for c in Classe.objects.filter(etablissement__in=etablissements).select_related("etablissement")
               if correspond(cle, c.nom, c.filiere)][:max(0, limite - len(enseignants))]
    return enseignants, classes


def situation(enseignant, moment, visibles):
    """Où est l'enseignant à ce moment : cours actuel, prochain cours du jour, pointage du jour.
    `visibles` : numéros des établissements dont on peut montrer le détail."""
    local = timezone.localtime(moment)
    t = local.time()
    du_jour = list(Seance.objects.filter(charge__enseignant=enseignant, jour=local.isoweekday())
                   .select_related("charge__classe__etablissement", "charge__matiere", "salle").order_by("debut"))
    actuelle = next((s for s in du_jour if s.debut <= t < s.fin), None)
    prochaine = next((s for s in du_jour if s.debut > t), None)
    pointage = (Pointage.objects.filter(seance=actuelle, date=local.date()).first() if actuelle else None)
    return {
        "actuelle": actuelle,
        "actuelle_visible": bool(actuelle and actuelle.charge.classe.etablissement_id in visibles),
        "prochaine": prochaine if prochaine and prochaine.charge.classe.etablissement_id in visibles else None,
        "pointage": pointage,
        "absent_aujourdhui": Pointage.objects.filter(enseignant=enseignant, date=local.date(), statut=Pointage.ABSENT,
                                                     etablissement_id__in=visibles).exists(),
    }


# ------------------------------------------------------------------ saisie simple d'un cours
def _heures(minutes_):
    """Minutes → heures arrondies vers le bas au dixième (au moins 0,5 h), pour le champ heures_hebdo."""
    return max(Decimal("0.5"), Decimal(int(minutes_) // 6) / 10)


def _ajuster_apres_retrait(charge, duree):
    """Un cours a été retiré d'un service : le service disparaît s'il n'a plus de séance, sinon ses heures dues
    baissent d'autant (sans descendre sous les heures déjà placées)."""
    if not charge.seances.exists():
        charge.delete()
        return
    charge.heures_hebdo = max(_heures(charge.minutes_dues - duree), _heures(charge.minutes_planifiees))
    charge.save(update_fields=["heures_hebdo"])


@transaction.atomic
def enregistrer_cours(enseignant, classe, matiere, jour, debut, fin, salle=None, seance=None):
    """Saisie simple : on donne l'enseignant, la classe, la matière et le créneau. Le « service » (qui enseigne
    quoi à quelle classe) est créé ou complété tout seul. Mêmes contrôles de conflits que enregistrer_seance."""
    etab = classe.etablissement
    if matiere.etablissement_id != etab.pk:
        raise ValidationError("Cette matière appartient à un autre établissement.")
    if not enseignant.etablissements.filter(pk=etab.pk).exists():
        raise ValidationError("Cet enseignant n'est pas rattaché à cet établissement.")
    ancienne, ancienne_duree = (seance.charge, seance.duree) if seance else (None, 0)
    duree = minutes(fin) - minutes(debut)
    charge, _ = Charge.objects.get_or_create(classe=classe, matiere=matiere, enseignant=enseignant,
                                             defaults={"heures_hebdo": _heures(max(duree, 30))})
    seance = enregistrer_seance(charge, jour, debut, fin, salle, seance=seance)
    if charge.minutes_dues < charge.minutes_planifiees:
        charge.heures_hebdo = _heures(charge.minutes_planifiees)
        charge.save(update_fields=["heures_hebdo"])
    if ancienne and ancienne.pk != charge.pk:
        _ajuster_apres_retrait(ancienne, ancienne_duree)
    return seance


@transaction.atomic
def supprimer_cours(seance):
    charge, duree = seance.charge, seance.duree
    seance.delete()
    _ajuster_apres_retrait(charge, duree)


@transaction.atomic
def retirer_enseignant(enseignant, etab):
    """Retire un enseignant d'un établissement : ses cours et services y sont supprimés (les pointages déjà faits
    restent). S'il n'est plus dans aucun établissement et n'a aucun pointage, sa fiche est supprimée.
    Renvoie (nombre de cours retirés, fiche supprimée ?)."""
    charges = Charge.objects.filter(enseignant=enseignant, classe__etablissement=etab)
    n = Seance.objects.filter(charge__in=charges).count()
    charges.delete()
    enseignant.etablissements.remove(etab)
    if not enseignant.etablissements.exists() and not enseignant.pointages.exists() and not enseignant.charges.exists():
        enseignant.delete()
        return n, True
    return n, False


# ------------------------------------------------------------------ suppressions
def consequences_suppression(obj):
    """Ce que la suppression entraîne, pour l'écrire sur la page de confirmation."""
    if isinstance(obj, Classe):
        return {"cours": Seance.objects.filter(charge__classe=obj).count(), "pointages": obj.pointages.count()}
    if isinstance(obj, Salle):
        return {"cours_sans_salle": obj.seances.count()}
    if hasattr(obj, "charges") and hasattr(obj, "couleur"):  # matière
        return {"cours": Seance.objects.filter(charge__matiere=obj).count(), "pointages": obj.pointages.count()}
    return {}


@transaction.atomic
def supprimer_objet(obj):
    """Supprime une classe, une matière ou une salle avec ce qui en dépend :
    classe ou matière → ses cours et son historique d'appel ; salle → ses cours restent, sans salle."""
    if isinstance(obj, Salle):
        obj.seances.update(salle=None)
    else:
        obj.pointages.all().delete()
        obj.charges.all().delete()
    obj.delete()


@transaction.atomic
def supprimer_etablissement(etab):
    """Supprime un établissement et tout son contenu. Les enseignants qui travaillent aussi ailleurs sont gardés ;
    les autres sont supprimés s'il ne leur reste rien (aucun cours, aucun pointage)."""
    enseignants = list(etab.enseignants.all())
    Pointage.objects.filter(etablissement=etab).delete()
    Charge.objects.filter(classe__etablissement=etab).delete()
    etab.delete()
    for e in enseignants:
        if not e.etablissements.exists() and not e.pointages.exists() and not e.charges.exists():
            e.delete()
