from datetime import date, datetime, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from comptes.acces import (etablissement_requis, etablissements_visibles, peut_gerer, peut_suivre, profil,
                           suivi_requis)

from . import grille, services
from .forms import (ChargeForm, ClasseForm, EnseignantForm, EtablissementForm, MatiereForm, PointageForm,
                    RattacherForm, ReglagesEtablissementForm, SalleForm, SeanceForm)
from .models import Charge, Classe, Enseignant, Etablissement, Matiere, Pointage, Salle, Seance

AVEC_DETAILS = ("charge__classe__etablissement", "charge__matiere", "charge__enseignant", "salle")


def _formulaire(request, form, titre, retour, message, apres=None, aide=""):
    """Affiche un formulaire simple ; s'il est valide, enregistre puis redirige."""
    if request.method == "POST" and form.is_valid():
        obj = form.save()
        messages.success(request, message.format(obj=obj))
        return redirect(apres(obj) if apres else retour)
    return render(request, "planning/formulaire.html", {"form": form, "titre": titre, "retour": retour, "aide": aide,
                                                        "etab": getattr(request, "etablissement", None)})


def _date(texte, defaut):
    try:
        return date.fromisoformat(texte)
    except (TypeError, ValueError):
        return defaut


# ------------------------------------------------------------------ accueil
@login_required
def accueil(request):
    p = profil(request.user)
    if p and p.role == "enseignant" and not request.user.is_superuser:
        if p.enseignant_id:
            return redirect("enseignant_grille", pk=p.enseignant_id)
        return render(request, "planning/sans_acces.html")
    etabs = etablissements_visibles(request.user).annotate(
        nb_classes=Count("classes", distinct=True), nb_enseignants=Count("enseignants", distinct=True))
    maintenant = timezone.now()
    en_cours = services.seances_du_moment(maintenant, etabs)
    absents = Pointage.objects.filter(etablissement__in=etabs, date=timezone.localdate(), statut=Pointage.ABSENT)
    cartes = []
    for e in etabs:
        cartes.append({"etab": e, "en_cours": sum(1 for s in en_cours if s.charge.classe.etablissement_id == e.pk),
                       "absents": sum(1 for a in absents if a.etablissement_id == e.pk),
                       "seances": Seance.objects.filter(charge__classe__etablissement=e).count()})
    return render(request, "planning/accueil.html", {"cartes": cartes, "maintenant": maintenant,
                                                     "total_en_cours": len(en_cours)})


@user_passes_test(lambda u: u.is_superuser)
def etablissement_nouveau(request):
    form = EtablissementForm(request.POST or None)
    return _formulaire(request, form, "Nouvel établissement", reverse("accueil"), "Établissement « {obj} » créé.",
                       apres=lambda e: reverse("etablissement", args=[e.code]))


# ------------------------------------------------------------------ « Où sont-ils maintenant ? »
@suivi_requis
def maintenant(request):
    etabs = etablissements_visibles(request.user)
    code = request.GET.get("etab", "")
    if code:
        etabs = etabs.filter(code=code)
    try:
        moment = timezone.make_aware(datetime.fromisoformat(request.GET["moment"]))
        choisi = True
    except (KeyError, ValueError):
        moment, choisi = timezone.now(), False
    local = timezone.localtime(moment)
    en_cours = list(services.seances_du_moment(moment, etabs))
    pointages = {p.seance_id: p for p in Pointage.objects.filter(seance__in=en_cours, date=local.date())}
    q = request.GET.get("q", "").strip()
    resultats = []
    if q:
        # SQLite ne met en minuscules que les lettres sans accent : on cherche aussi « KOUAMÉ » et « Éric ».
        formes = {q, q.upper(), q.title()}
        filtre = Q(matricule__iexact=q)
        for f in formes:
            filtre |= Q(nom__icontains=f) | Q(prenoms__icontains=f)
        trouves = Enseignant.objects.filter(etablissements__in=etabs).filter(filtre).distinct().order_by("nom")[:10]
        cle = q.casefold()
        en_cours = [s for s in en_cours if cle in f"{s.charge.classe} {s.charge.enseignant} {s.charge.matiere}".casefold()]
        t = local.time()
        for ens in trouves:
            du_jour = list(Seance.objects.filter(charge__enseignant=ens, jour=local.isoweekday())
                           .select_related(*AVEC_DETAILS).order_by("debut"))
            actuelle = next((s for s in du_jour if s.debut <= t < s.fin), None)
            prochaine = next((s for s in du_jour if s.debut > t), None)
            visible = {e.pk for e in etabs}
            resultats.append({
                "enseignant": ens,
                "actuelle": actuelle,
                "actuelle_visible": actuelle and actuelle.charge.classe.etablissement_id in visible,
                "prochaine": prochaine if prochaine and prochaine.charge.classe.etablissement_id in visible else None,
                "pointage": pointages.get(actuelle.pk) if actuelle else None,
            })
        en_cours = [s for s in en_cours if q.lower() in f"{s.charge.enseignant} {s.charge.classe}".lower()]
    lignes = [{"seance": s, "pointage": pointages.get(s.pk)} for s in en_cours]
    return render(request, "planning/maintenant.html", {
        "lignes": lignes, "moment": local, "choisi": choisi, "q": q, "code": code, "resultats": resultats,
        "etabs": etablissements_visibles(request.user)})


# ------------------------------------------------------------------ établissement
@etablissement_requis()
def etablissement(request, etab):
    classes = etab.classes.annotate(nb_seances=Count("charges__seances"))
    return render(request, "planning/etablissement.html", {
        "etab": etab, "classes": classes, "peut_gerer": peut_gerer(request.user, etab),
        "nb_enseignants": etab.enseignants.count(), "nb_salles": etab.salles.count(),
        "nb_matieres": etab.matieres.count(), "nb_services": Charge.objects.filter(classe__etablissement=etab).count()})


@etablissement_requis(gerer=True)
def reglages(request, etab):
    form = ReglagesEtablissementForm(request.POST or None, instance=etab)
    return _formulaire(request, form, "Réglages de l'établissement", reverse("etablissement", args=[etab.code]),
                       "Réglages enregistrés.")


# Listes simples : classes, matières, salles, enseignants
@etablissement_requis()
def liste(request, etab, quoi):
    objets = {"matieres": etab.matieres.annotate(nb=Count("charges")),
              "salles": etab.salles.annotate(nb=Count("seances")),
              "enseignants": etab.enseignants.annotate(
                  nb=Count("charges", filter=Q(charges__classe__etablissement=etab), distinct=True),
                  nb_etabs=Count("etablissements", distinct=True))}[quoi]
    return render(request, f"planning/{quoi}.html", {"etab": etab, "objets": objets,
                                                     "peut_gerer": peut_gerer(request.user, etab)})


FORMULAIRES = {"classes": (ClasseForm, Classe, "la classe"), "matieres": (MatiereForm, Matiere, "la matière"),
               "salles": (SalleForm, Salle, "la salle")}


@etablissement_requis(gerer=True)
def objet_form(request, etab, quoi, pk=None):
    Form, Modele, nom = FORMULAIRES[quoi]
    instance = get_object_or_404(Modele, pk=pk, etablissement=etab) if pk else None
    form = Form(request.POST or None, instance=instance, etablissement=etab)
    retour = reverse("etablissement", args=[etab.code]) if quoi == "classes" else reverse(quoi, args=[etab.code])
    titre = f"Modifier {nom}" if instance else f"Ajouter {nom}"
    return _formulaire(request, form, titre, retour, "« {obj} » enregistré.")


@etablissement_requis(gerer=True)
def enseignant_nouveau(request, etab):
    form = EnseignantForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        ens = form.save()
        ens.etablissements.add(etab)
        messages.success(request, f"{ens} ajouté à {etab}.")
        return redirect("enseignants", code=etab.code)
    return render(request, "planning/formulaire.html", {"form": form, "titre": "Nouvel enseignant", "etab": etab,
                                                        "retour": reverse("enseignants", args=[etab.code])})


@etablissement_requis(gerer=True)
def enseignant_rattacher(request, etab):
    form = RattacherForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.enseignant.etablissements.add(etab)
        messages.success(request, f"{form.enseignant} est maintenant rattaché à {etab}.")
        return redirect("enseignants", code=etab.code)
    return render(request, "planning/formulaire.html", {
        "form": form, "titre": "Rattacher un enseignant existant", "etab": etab,
        "retour": reverse("enseignants", args=[etab.code]),
        "aide": "Pour un enseignant qui travaille déjà dans un autre établissement : ses cours des deux écoles "
                "seront contrôlés ensemble, il ne pourra pas être placé à deux endroits à la fois."})


# ------------------------------------------------------------------ services (qui enseigne quoi)
@etablissement_requis()
def services_liste(request, etab):
    charges = (Charge.objects.filter(classe__etablissement=etab).select_related("classe", "matiere", "enseignant")
               .prefetch_related("seances"))
    return render(request, "planning/services.html", {"etab": etab, "charges": charges,
                                                      "peut_gerer": peut_gerer(request.user, etab)})


@etablissement_requis(gerer=True)
def service_form(request, etab, pk=None):
    instance = get_object_or_404(Charge, pk=pk, classe__etablissement=etab) if pk else None
    form = ChargeForm(request.POST or None, instance=instance, etablissement=etab,
                      initial={"classe": request.GET.get("classe")})
    return _formulaire(request, form, "Modifier le service" if instance else "Nouveau service",
                       reverse("services", args=[etab.code]), "Service enregistré : {obj}.",
                       aide="Un service dit qui enseigne quelle matière à quelle classe, et combien d'heures par semaine.")


@require_POST
@etablissement_requis(gerer=True)
def service_supprimer(request, etab, pk):
    charge = get_object_or_404(Charge, pk=pk, classe__etablissement=etab)
    n = charge.seances.count()
    charge.delete()
    messages.success(request, f"Service supprimé, avec ses {n} séance(s) dans l'emploi du temps. "
                              "Les pointages déjà faits sont conservés.")
    return redirect("services", code=etab.code)


# ------------------------------------------------------------------ grilles
@etablissement_requis()
def classe_grille(request, etab, pk):
    classe = get_object_or_404(Classe, pk=pk, etablissement=etab)
    seances = Seance.objects.filter(charge__classe=classe).select_related(*AVEC_DETAILS)
    g = grille.construire(seances, etab.heure_debut, etab.heure_fin, etab.samedi, titre_bloc="enseignant")
    charges = classe.charges.select_related("matiere", "enseignant").prefetch_related("seances")
    return render(request, "planning/grille.html", {
        "etab": etab, "grille": g, "titre": f"Classe {classe}", "sous_titre": " · ".join(
            x for x in [classe.niveau, classe.filiere, f"{classe.effectif} élèves" if classe.effectif else ""] if x),
        "classe": classe, "charges": charges, "peut_gerer": peut_gerer(request.user, etab),
        "modifier": reverse("objet_modifier", args=[etab.code, "classes", classe.pk])})


@etablissement_requis()
def salle_grille(request, etab, pk):
    salle = get_object_or_404(Salle, pk=pk, etablissement=etab)
    seances = Seance.objects.filter(salle=salle).select_related(*AVEC_DETAILS)
    g = grille.construire(seances, etab.heure_debut, etab.heure_fin, etab.samedi, titre_bloc="tout")
    return render(request, "planning/grille.html", {
        "etab": etab, "grille": g, "titre": f"Salle {salle}",
        "sous_titre": f"{salle.capacite} places" if salle.capacite else "", "peut_gerer": peut_gerer(request.user, etab),
        "modifier": reverse("objet_modifier", args=[etab.code, "salles", salle.pk])})


@login_required
def enseignant_grille(request, pk):
    ens = get_object_or_404(Enseignant, pk=pk)
    p = profil(request.user)
    lui_meme = bool(p and p.enseignant_id == ens.pk)
    visibles = set(etablissements_visibles(request.user).values_list("pk", flat=True))
    if not (lui_meme or request.user.is_superuser or (peut_suivre(request.user) and
                                                       ens.etablissements.filter(pk__in=visibles).exists())):
        raise Http404
    seances = Seance.objects.filter(charge__enseignant=ens).select_related(*AVEC_DETAILS)

    def masquer(s):  # cours dans un établissement que l'on ne suit pas : « occupé », sans détail
        return not (lui_meme or request.user.is_superuser or s.charge.classe.etablissement_id in visibles)

    g = grille.construire(seances, titre_bloc="classe", masquer=masquer)
    total = sum(s.duree for s in seances)
    etabs = ", ".join(e.nom for e in ens.etablissements.all())
    return render(request, "planning/grille.html", {
        "grille": g, "titre": "Mon emploi du temps" if lui_meme else str(ens),
        "sous_titre": f"Matricule {ens.matricule} · {etabs} · {total // 60} h{total % 60:02d} par semaine",
        "plusieurs_etabs": ens.etablissements.count() > 1})


# ------------------------------------------------------------------ séances
@etablissement_requis(gerer=True)
def seance_form(request, etab, pk=None):
    seance = get_object_or_404(Seance, pk=pk, charge__classe__etablissement=etab) if pk else None
    classe = seance.charge.classe if seance else None
    if not classe and request.GET.get("classe"):
        classe = get_object_or_404(Classe, pk=request.GET["classe"], etablissement=etab)
    initial = {"jour": request.GET.get("jour"), "debut": request.GET.get("debut")}
    if seance:
        initial = {"charge": seance.charge, "jour": seance.jour, "debut": seance.debut, "fin": seance.fin,
                   "salle": seance.salle}
    form = SeanceForm(request.POST or None, etablissement=etab, classe=classe, initial=initial)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            s = services.enregistrer_seance(d["charge"], d["jour"], d["debut"], d["fin"], d["salle"], seance=seance)
        except ValidationError as e:
            for m in e.messages:
                form.add_error(None, m)
        else:
            messages.success(request, f"Séance enregistrée : {s.get_jour_display()} {s.debut:%H:%M}-{s.fin:%H:%M}, "
                                      f"{s.charge.matiere}.")
            return redirect("classe_grille", code=etab.code, pk=s.charge.classe_id)
    retour = reverse("classe_grille", args=[etab.code, classe.pk]) if classe else reverse("etablissement", args=[etab.code])
    return render(request, "planning/seance_form.html", {"form": form, "etab": etab, "seance": seance,
                                                         "classe": classe, "retour": retour})


@require_POST
@etablissement_requis(gerer=True)
def seance_supprimer(request, etab, pk):
    seance = get_object_or_404(Seance, pk=pk, charge__classe__etablissement=etab)
    classe_id = seance.charge.classe_id
    seance.delete()
    messages.success(request, "Séance retirée de l'emploi du temps. Les pointages déjà faits sont conservés.")
    return redirect("classe_grille", code=etab.code, pk=classe_id)


# ------------------------------------------------------------------ appel du jour et suivi des heures
@etablissement_requis(suivre=True)
def appel(request, etab):
    jour = _date(request.GET.get("date"), timezone.localdate())
    seances = (Seance.objects.filter(charge__classe__etablissement=etab, jour=jour.isoweekday())
               .select_related(*AVEC_DETAILS).order_by("debut", "charge__classe__nom"))
    pointages = {p.seance_id: p for p in Pointage.objects.filter(seance__in=seances, date=jour)}
    lignes = [{"seance": s, "pointage": pointages.get(s.pk)} for s in seances]
    return render(request, "planning/appel.html", {
        "etab": etab, "jour": jour, "lignes": lignes, "peut_gerer": peut_gerer(request.user, etab),
        "veille": jour - timedelta(days=1), "lendemain": jour + timedelta(days=1),
        "futur": jour > timezone.localdate(), "jour_de_cours": jour.isoweekday() in dict(etab.jours),
        "nb_pointes": len(pointages), "nb_absents": sum(1 for p in pointages.values() if p.statut == Pointage.ABSENT)})


def _retour_appel(etab, jour):
    return redirect(f"{reverse('appel', args=[etab.code])}?date={jour.isoformat()}")


@require_POST
@etablissement_requis(gerer=True)
def appel_pointer(request, etab, pk):
    seance = get_object_or_404(Seance, pk=pk, charge__classe__etablissement=etab)
    jour = _date(request.POST.get("date"), None)
    form = PointageForm(request.POST)
    if not jour or not form.is_valid():
        messages.error(request, "Pointage incomplet.")
        return _retour_appel(etab, jour or timezone.localdate())
    try:
        p = services.pointer(seance, jour, form.cleaned_data["statut"], request.user, form.cleaned_data["motif"])
    except ValidationError as e:
        messages.error(request, " ".join(e.messages))
    else:
        messages.success(request, f"{p.matiere} · {p.classe} ({p.debut:%H:%M}) : {p.get_statut_display().lower()}.")
    return _retour_appel(etab, jour)


@require_POST
@etablissement_requis(gerer=True)
def appel_tout_fait(request, etab):
    """Marque « cours fait » toutes les séances de la journée qui ne sont pas encore pointées."""
    jour = _date(request.POST.get("date"), None)
    if not jour or jour > timezone.localdate():
        raise PermissionDenied
    deja = Pointage.objects.filter(etablissement=etab, date=jour).values_list("seance_id", flat=True)
    seances = Seance.objects.filter(charge__classe__etablissement=etab, jour=jour.isoweekday()).exclude(pk__in=deja)
    n = 0
    for s in seances.select_related(*AVEC_DETAILS):
        services.pointer(s, jour, Pointage.FAIT, request.user)
        n += 1
    messages.success(request, f"{n} séance(s) marquée(s) comme faites.")
    return _retour_appel(etab, jour)


@etablissement_requis(suivre=True)
def suivi(request, etab):
    aujourd_hui = timezone.localdate()
    du = _date(request.GET.get("du"), aujourd_hui.replace(day=1))
    au = _date(request.GET.get("au"), aujourd_hui)
    if au < du:
        du, au = au, du
    if (au - du).days > 366:
        du = au - timedelta(days=366)
    lignes = services.suivi_des_heures(etab, du, au)
    total = {k: sum(l[k] for l in lignes)
             for k in ("prevues", "passees", "faites", "absences", "non_pointees", "dues", "planifiees")}
    total["taux"] = round(total["faites"] * 100 / total["passees"]) if total["passees"] else None
    return render(request, "planning/suivi.html", {"etab": etab, "lignes": lignes, "total": total, "du": du, "au": au})
