from datetime import date, datetime, time as dtime, timedelta

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required, user_passes_test
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Count, OuterRef, Q, Subquery
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from comptes.directeurs import DirecteurForm, mot_de_passe_provisoire
from comptes.models import Profil
from comptes.acces import (admin_requis, est_admin, etablissement_requis, etablissements_visibles, peut_gerer,
                           peut_suivre, profil,
                           suivi_requis)

from . import grille, modeles, services
from .forms import (ApparenceForm, ChargeForm, ClasseForm, CoursForm, EnseignantForm, EtablissementRapideForm, MatiereForm,
                    PointageForm, RattacherForm, ReglagesEtablissementForm, SalleForm)
from .models import JOURS, NOMS_JOURS, Apparence, Charge, Classe, Enseignant, Etablissement, Matiere, Pointage, Salle, Seance

AVEC_DETAILS = ("charge__classe__etablissement", "charge__matiere", "charge__enseignant", "salle")


def _formulaire(request, form, titre, retour, message, apres=None, aide="", supprimer=""):
    """Affiche un formulaire simple ; s'il est valide, enregistre puis redirige."""
    if request.method == "POST" and form.is_valid():
        obj = form.save()
        messages.success(request, message.format(obj=obj))
        return redirect(apres(obj) if apres else retour)
    return render(request, "planning/formulaire.html", {"form": form, "titre": titre, "retour": retour, "aide": aide,
                                                        "supprimer": supprimer,
                                                        "etab": getattr(request, "etablissement", None)})


def _date(texte, defaut):
    try:
        return date.fromisoformat(texte)
    except (TypeError, ValueError):
        return defaut


# ------------------------------------------------------------------ accueil
@login_required
def accueil(request):
    if not est_admin(request.user) and not profil(request.user):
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


DESCRIPTIONS_TYPES = {"primaire": "CP1 à CM2", "college": "6e à 3e", "lycee": "Seconde à Terminale, séries A, C, D",
                      "technique": "Séries F et G, ateliers", "superieur": "BTS, Licence, Master, par filière",
                      "autre": "Je saisis tout moi-même"}


@admin_requis
def etablissement_nouveau(request):
    """Création rapide : on choisit le type, Horaria propose les classes, matières et salles qui vont avec."""
    form = EtablissementRapideForm(request.POST or None, initial={"type": "lycee", "nb_salles": 10, "groupes": 1})
    dform = DirecteurForm(request.POST or None, prefix="dir")
    envoye = request.method == "POST"
    if envoye and form.is_valid() and dform.is_valid():
        d = form.cleaned_data
        t = d["type"]
        m = modeles.MODELES[t]
        niveaux = [n for n in request.POST.getlist(f"{t}-niveaux") if n in m["niveaux"]]
        filieres = [f for f in request.POST.getlist(f"{t}-filieres") if f in {c for c, _, _ in m["filieres"]}]
        filieres += [f for f in modeles.liste_libre(d["autres_filieres"]) if m["filieres"]]
        classes = modeles.noms_des_classes(t, niveaux, filieres, (d["groupes"] or 1) if m["groupes"] else 1)
        classes += [(n, "", "") for n in modeles.liste_libre(d["autres_classes"])]
        matieres = [x for x in request.POST.getlist(f"{t}-matieres") if x in m["matieres"]]
        matieres += modeles.liste_libre(d["autres_matieres"])
        donnees = {k: d[k] for k in ("nom", "type", "ville", "heure_debut", "heure_fin", "samedi")}
        donnees["code"] = d["code"] or modeles.code_libre(d["nom"])
        with transaction.atomic():
            etab = modeles.creer_etablissement(donnees, classes, matieres, d["nb_salles"] or 0)
            compte, mdp = dform.enregistrer(etab)
        return _identifiants(request, etab, compte, mdp, cree=True)

    def coche(t, champ, valeur, defaut):
        return valeur in request.POST.getlist(f"{t}-{champ}") if envoye else defaut

    types = []
    for t, libelle in Etablissement.TYPES:
        m = modeles.MODELES[t]
        types.append({
            "code": t, "libelle": libelle, "description": DESCRIPTIONS_TYPES[t], "modele": m,
            "niveaux": [(n, coche(t, "niveaux", n, n in m.get("niveaux_coches", m["niveaux"]))) for n in m["niveaux"]],
            "filieres": [(c, lib, coche(t, "filieres", c, defaut)) for c, lib, defaut in m["filieres"]],
            "matieres": [(x, coche(t, "matieres", x, True)) for x in m["matieres"]],
        })
    reglages_js = {t: {"debut": m["horaires"][0], "fin": m["horaires"][1], "samedi": m["samedi"],
                       "salles": m["salles"], "groupes": m["groupes"]} for t, m in modeles.MODELES.items()}
    return render(request, "planning/etablissement_nouveau.html", {
        "form": form, "dform": dform, "types": types, "reglages_js": reglages_js, "abreges": modeles.ABREGES,
        "type_choisi": form["type"].value() or "lycee"})


def _identifiants(request, etab, compte, mdp, cree=False):
    """Page qui montre UNE SEULE FOIS l'identifiant et le mot de passe provisoire du directeur (jamais enregistrés
    en clair, jamais mis dans un message ou un cookie). Elle n'est pas gardée en cache par le navigateur."""
    rep = render(request, "planning/identifiants.html", {
        "etab": etab, "compte": compte, "mdp": mdp, "cree": cree,
        "adresse": request.build_absolute_uri(reverse("connexion"))})
    rep["Cache-Control"] = "no-store"
    return rep


@admin_requis
@etablissement_requis()
def directeur_ajouter(request, etab):
    """L'administrateur ajoute un directeur (nouveau ou existant) à un établissement déjà créé."""
    dform = DirecteurForm(request.POST or None, prefix="dir")
    if request.method == "POST" and dform.is_valid():
        compte, mdp = dform.enregistrer(etab)
        if mdp is None:
            messages.success(request, f"{compte.get_full_name() or compte} gère maintenant aussi « {etab} ».")
            return redirect("etablissement", code=etab.code)
        return _identifiants(request, etab, compte, mdp)
    return render(request, "planning/directeur_ajouter.html", {"etab": etab, "dform": dform})


@admin_requis
@require_POST
@etablissement_requis()
def directeur_mot_de_passe(request, etab, pk):
    """Nouveau mot de passe provisoire pour un directeur de cet établissement (s'il l'a oublié)."""
    compte = get_object_or_404(get_user_model(), pk=pk, is_superuser=False, profil__role=Profil.DIRECTION,
                               profil__etablissements=etab)
    mdp = mot_de_passe_provisoire()
    compte.set_password(mdp)
    compte.save(update_fields=["password"])
    return _identifiants(request, etab, compte, mdp)


@admin_requis
@require_POST
@etablissement_requis()
def directeur_retirer(request, etab, pk):
    """Retire un directeur de cet établissement (son compte et ses autres établissements ne changent pas)."""
    compte = get_object_or_404(get_user_model(), pk=pk, profil__role=Profil.DIRECTION, profil__etablissements=etab)
    compte.profil.etablissements.remove(etab)
    messages.success(request, f"{compte.get_full_name() or compte} ne gère plus « {etab} ».")
    return redirect("etablissement", code=etab.code)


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
        cle = services.sans_accents(q)
        visible = {e.pk for e in etabs}
        trouves = [e for e in Enseignant.objects.filter(etablissements__in=etabs).distinct()
                   if services.correspond(cle, e.nom, e.prenoms, e.matricule)][:10]
        resultats = [{"enseignant": e, **services.situation(e, moment, visible)} for e in trouves]
        en_cours = [s for s in en_cours if services.correspond(
            cle, s.charge.classe.nom, s.charge.enseignant.nom, s.charge.enseignant.prenoms, s.charge.matiere.nom)]
    lignes = [{"seance": s, "pointage": pointages.get(s.pk)} for s in en_cours]
    return render(request, "planning/maintenant.html", {
        "lignes": lignes, "moment": local, "choisi": choisi, "q": q, "code": code, "resultats": resultats,
        "etabs": etablissements_visibles(request.user)})


@suivi_requis
def suggestions(request):
    """Propositions pendant la frappe (enseignants puis classes), seulement dans les établissements visibles."""
    enseignants, classes = services.suggestions(request.GET.get("q", "")[:60], etablissements_visibles(request.user))
    visibles = set(etablissements_visibles(request.user).values_list("pk", flat=True))
    resultats = [{"type": "Enseignant", "titre": str(e),
                  "detail": " · ".join([e.matricule] + [x.nom for x in e.etablissements.all() if x.pk in visibles]),
                  "url": reverse("enseignant_grille", args=[e.pk])} for e in enseignants]
    resultats += [{"type": "Classe", "titre": c.nom, "detail": c.etablissement.nom,
                   "url": reverse("classe_grille", args=[c.etablissement.code, c.pk])} for c in classes]
    return JsonResponse({"resultats": resultats})


@suivi_requis
def enseignants_tous(request):
    """Tous les enseignants des établissements suivis, avec leur situation du moment et un lien vers leur semaine."""
    etabs = etablissements_visibles(request.user)
    visibles = set(etabs.values_list("pk", flat=True))
    q = request.GET.get("q", "").strip()
    cle = services.sans_accents(q)
    tous = Enseignant.objects.filter(etablissements__in=etabs).distinct().prefetch_related("etablissements")
    maintenant_ = timezone.now()
    en_cours = {s.charge.enseignant_id: s for s in services.seances_du_moment(maintenant_, Etablissement.objects.all())}
    absents = set(Pointage.objects.filter(date=timezone.localdate(), statut=Pointage.ABSENT, etablissement__in=etabs)
                  .values_list("enseignant_id", flat=True))
    minutes = {}
    for s in Seance.objects.filter(charge__enseignant__in=tous).select_related("charge"):
        minutes[s.charge.enseignant_id] = minutes.get(s.charge.enseignant_id, 0) + s.duree
    lignes = []
    for e in tous:
        if q and not services.correspond(cle, e.nom, e.prenoms, e.matricule):
            continue
        s = en_cours.get(e.pk)
        lignes.append({"enseignant": e, "minutes": minutes.get(e.pk, 0), "seance": s,
                       "seance_visible": bool(s and s.charge.classe.etablissement_id in visibles),
                       "absent": e.pk in absents,
                       "etabs": [x for x in e.etablissements.all() if x.pk in visibles],
                       "autres": sum(1 for x in e.etablissements.all() if x.pk not in visibles)})
    return render(request, "planning/enseignants_tous.html", {"lignes": lignes, "q": q})


# ------------------------------------------------------------------ établissement
@etablissement_requis()
def etablissement(request, etab):
    classes = etab.classes.annotate(nb_seances=Count("charges__seances"))
    return render(request, "planning/etablissement.html", {
        "etab": etab, "classes": classes, "peut_gerer": peut_gerer(request.user, etab),
        "nb_enseignants": etab.enseignants.count(), "nb_salles": etab.salles.count(),
        "nb_matieres": etab.matieres.count(), "nb_services": Charge.objects.filter(classe__etablissement=etab).count(),
        "nb_seances": Seance.objects.filter(charge__classe__etablissement=etab).count(),
        "directeurs": (get_user_model().objects.filter(profil__role=Profil.DIRECTION, profil__etablissements=etab)
                       .order_by("last_name") if est_admin(request.user) else None)})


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
                  nb=Count("charges__classe", filter=Q(charges__classe__etablissement=etab), distinct=True),
                  nb_etabs=Subquery(Enseignant.etablissements.through.objects.filter(enseignant=OuterRef("pk"))
                                    .values("enseignant").annotate(n=Count("pk")).values("n")))}[quoi]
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
    supprimer = reverse("objet_supprimer", args=[etab.code, quoi, instance.pk]) if instance else ""
    return _formulaire(request, form, titre, retour, "« {obj} » enregistré.", supprimer=supprimer)


NOMS_OBJETS = {"classes": "la classe", "matieres": "la matière", "salles": "la salle"}


@etablissement_requis(gerer=True)
def objet_supprimer(request, etab, quoi, pk):
    """Page de confirmation, puis suppression (POST) d'une classe, d'une matière ou d'une salle."""
    _, Modele, nom = FORMULAIRES[quoi]
    obj = get_object_or_404(Modele, pk=pk, etablissement=etab)
    retour = reverse("etablissement", args=[etab.code]) if quoi == "classes" else reverse(quoi, args=[etab.code])
    if request.method == "POST":
        libelle = str(obj)
        services.supprimer_objet(obj)
        messages.success(request, f"{nom[:1].upper()}{nom[1:]} « {libelle} » est supprimée.")
        return redirect(retour)
    return render(request, "planning/confirmer_suppression.html", {
        "etab": etab, "objet": obj, "nom": nom, "quoi": quoi, "retour": retour,
        "consequences": services.consequences_suppression(obj)})


@admin_requis
@etablissement_requis()
def etablissement_supprimer(request, etab):
    """Supprimer tout un établissement : l'administrateur doit retaper son nom."""
    erreur = ""
    if request.method == "POST":
        if request.POST.get("nom", "").strip().casefold() == etab.nom.strip().casefold():
            nom = etab.nom
            services.supprimer_etablissement(etab)
            messages.success(request, f"L'établissement « {nom} » est supprimé, avec tout son contenu.")
            return redirect("accueil")
        erreur = "Le nom tapé ne correspond pas : rien n'a été supprimé."
    return render(request, "planning/confirmer_suppression.html", {
        "etab": etab, "objet": etab, "nom": "l'établissement", "quoi": "etablissement", "erreur": erreur,
        "retour": reverse("etablissement", args=[etab.code]), "consequences": {
            "classes": etab.classes.count(), "cours": Seance.objects.filter(charge__classe__etablissement=etab).count(),
            "pointages": etab.pointages.count(), "enseignants": etab.enseignants.count()}})


@etablissement_requis(gerer=True)
def enseignant_nouveau(request, etab):
    form = EnseignantForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        ens = form.save()
        ens.etablissements.add(etab)
        messages.success(request, f"{ens} est enregistré. Ajoutez maintenant ses cours : cliquez sur une case vide "
                                  "de sa semaine, ou sur « + Ajouter un cours ».")
        return redirect("enseignant_grille", pk=ens.pk)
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


@etablissement_requis(gerer=True)
def enseignant_modifier(request, etab, pk):
    ens = get_object_or_404(Enseignant, pk=pk, etablissements=etab)
    form = EnseignantForm(request.POST or None, instance=ens)
    return _formulaire(request, form, f"Modifier {ens}", reverse("enseignant_grille", args=[ens.pk]),
                       "Fiche de {obj} enregistrée.", apres=lambda e: reverse("enseignant_grille", args=[e.pk]))


@require_POST
@etablissement_requis(gerer=True)
def enseignant_retirer(request, etab, pk):
    ens = get_object_or_404(Enseignant, pk=pk, etablissements=etab)
    nom = str(ens)
    n, supprime = services.retirer_enseignant(ens, etab)
    suite = "Sa fiche est supprimée." if supprime else "Sa fiche est gardée (autre établissement ou historique des pointages)."
    avec = f", avec ses {n} cours" if n else ""
    messages.success(request, f"{nom} est retiré de {etab}{avec}. {suite}")
    return redirect("enseignants", code=etab.code)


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
        "classe": classe, "charges": charges, "peut_gerer": peut_gerer(request.user, etab), "mode": "classe",
        "ajout": reverse("seance_nouvelle", args=[etab.code]) + f"?classe={classe.pk}" if peut_gerer(request.user, etab) else "",
        "modifier": reverse("objet_modifier", args=[etab.code, "classes", classe.pk])})


@etablissement_requis()
def salle_grille(request, etab, pk):
    salle = get_object_or_404(Salle, pk=pk, etablissement=etab)
    seances = Seance.objects.filter(salle=salle).select_related(*AVEC_DETAILS)
    g = grille.construire(seances, etab.heure_debut, etab.heure_fin, etab.samedi, titre_bloc="tout")
    return render(request, "planning/grille.html", {
        "etab": etab, "grille": g, "titre": f"Salle {salle}",
        "sous_titre": f"{salle.capacite} places" if salle.capacite else "", "peut_gerer": peut_gerer(request.user, etab),
        "mode": "salle",
        "modifier": reverse("objet_modifier", args=[etab.code, "salles", salle.pk])})


@login_required
def enseignant_grille(request, pk):
    ens = get_object_or_404(Enseignant, pk=pk)
    visibles = set(etablissements_visibles(request.user).values_list("pk", flat=True))
    if not (peut_suivre(request.user) and ens.etablissements.filter(pk__in=visibles).exists()):
        raise Http404
    seances = Seance.objects.filter(charge__enseignant=ens).select_related(*AVEC_DETAILS)

    def masquer(s):  # cours dans un établissement que l'on ne suit pas : « occupé », sans détail
        return s.charge.classe.etablissement_id not in visibles

    etabs_ens = list(ens.etablissements.all())
    geres = [e for e in etabs_ens if e.pk in visibles and peut_gerer(request.user, e)]
    g = grille.construire(seances, min((e.heure_debut for e in geres), default=dtime(7)),
                          max((e.heure_fin for e in geres), default=dtime(18)),
                          any(e.samedi for e in geres), titre_bloc="classe", masquer=masquer)
    montrables = visibles

    # Résumé de la semaine : heures par établissement et par jour
    par_etab, par_jour = {}, {n: 0 for n, _ in JOURS}
    for s in seances:
        nom = s.charge.classe.etablissement.nom if s.charge.classe.etablissement_id in montrables else "Autre établissement"
        par_etab[nom] = par_etab.get(nom, 0) + s.duree
        par_jour[s.jour] += s.duree
    aujourd_hui = timezone.localdate()
    pointages = Pointage.objects.filter(enseignant=ens, etablissement_id__in=montrables)
    absences = (pointages.filter(statut=Pointage.ABSENT, date__gte=aujourd_hui - timedelta(days=30))
                .select_related("classe", "matiere", "etablissement").order_by("-date", "-debut"))
    faites_mois = sum(p.duree for p in pointages.filter(statut=Pointage.FAIT, date__gte=aujourd_hui.replace(day=1)))
    total = sum(s.duree for s in seances)
    return render(request, "planning/grille.html", {
        "grille": g, "titre": str(ens), "enseignant": ens, "mode": "enseignant",
        "sous_titre": f"Matricule {ens.matricule}" + (f" · {ens.telephone}" if ens.telephone else ""),
        "plusieurs_etabs": ens.etablissements.count() > 1,
        "etabs_caches": ens.etablissements.exclude(pk__in=montrables).exists(),
        "situation": services.situation(ens, timezone.now(), montrables), "total": total,
        "par_etab": sorted(par_etab.items(), key=lambda x: -x[1]),
        "par_jour": [(NOMS_JOURS[n], m) for n, m in par_jour.items() if m],
        "absences": absences[:10], "nb_absences": absences.count(), "faites_mois": faites_mois,
        "geres": geres, "geres_ids": {e.pk for e in geres},
        "ajout": (reverse("seance_nouvelle", args=[geres[0].code]) + f"?depuis=enseignant&enseignant={ens.pk}"
                  if len(geres) == 1 else "")})


# ------------------------------------------------------------------ séances
def _retour_cours(etab, depuis, enseignant_id, classe_id):
    if depuis == "enseignant" and enseignant_id:
        return reverse("enseignant_grille", args=[enseignant_id])
    if classe_id:
        return reverse("classe_grille", args=[etab.code, classe_id])
    return reverse("etablissement", args=[etab.code])


def _heure(texte):
    try:
        return datetime.strptime(texte, "%H:%M").time()
    except (TypeError, ValueError):
        return None


@etablissement_requis(gerer=True)
def seance_form(request, etab, pk=None):
    """Ajouter ou modifier un cours : enseignant, classe, matière, jour, heures, salle. Depuis la semaine d'un
    enseignant (?depuis=enseignant) ou l'emploi du temps d'une classe."""
    seance = get_object_or_404(Seance.objects.select_related("charge"), pk=pk, charge__classe__etablissement=etab) if pk else None
    depuis = "enseignant" if request.GET.get("depuis") == "enseignant" else "classe"
    if seance:
        c = seance.charge
        initial = {"enseignant": c.enseignant_id, "classe": c.classe_id, "matiere": c.matiere_id, "jour": seance.jour,
                   "debut": seance.debut, "fin": seance.fin, "salle": seance.salle_id}
    else:
        initial = {k: request.GET.get(k) for k in ("enseignant", "classe", "jour")}
        debut = _heure(request.GET.get("debut"))
        if debut:
            fin = min((datetime.combine(date.min, debut) + timedelta(hours=1)).time(), etab.heure_fin)
            initial.update(debut=debut, fin=fin if fin > debut else None)
    form = CoursForm(request.POST or None, etablissement=etab, initial=initial)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            s = services.enregistrer_cours(d["enseignant"], d["classe"], d["matiere"], d["jour"], d["debut"], d["fin"],
                                           d["salle"], seance=seance)
        except ValidationError as e:
            for m in e.messages:
                form.add_error(None, m)
        else:
            messages.success(request, f"Cours enregistré : {s.get_jour_display()} {s.debut:%H:%M}-{s.fin:%H:%M}, "
                                      f"{s.charge.matiere} avec la {s.charge.classe} ({s.charge.enseignant}).")
            return redirect(_retour_cours(etab, depuis, s.charge.enseignant_id, s.charge.classe_id))
    ens_id = seance.charge.enseignant_id if seance else (form["enseignant"].value() or None)
    classe_id = seance.charge.classe_id if seance else (form["classe"].value() or None)
    try:
        retour = _retour_cours(etab, depuis, int(ens_id or 0), int(classe_id or 0))
    except (TypeError, ValueError):
        retour = reverse("etablissement", args=[etab.code])
    vide = not (etab.enseignants.exists() and etab.classes.exists() and etab.matieres.exists())
    return render(request, "planning/seance_form.html", {"form": form, "etab": etab, "seance": seance,
                                                         "retour": retour, "depuis": depuis, "vide": vide})


@require_POST
@etablissement_requis(gerer=True)
def seance_supprimer(request, etab, pk):
    seance = get_object_or_404(Seance.objects.select_related("charge"), pk=pk, charge__classe__etablissement=etab)
    ens_id, classe_id = seance.charge.enseignant_id, seance.charge.classe_id
    services.supprimer_cours(seance)
    messages.success(request, "Cours retiré de l'emploi du temps. Les pointages déjà faits sont conservés.")
    return redirect(_retour_cours(etab, request.POST.get("depuis"), ens_id, classe_id))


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


# ------------------------------------------------------------------ apparence de l'installation
@admin_requis
def apparence(request):
    """Nom, logo et couleur affichés partout (chaque école a sa propre installation)."""
    form = ApparenceForm(request.POST or None, request.FILES or None, instance=Apparence.actuelle())
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Apparence enregistrée.")
        return redirect("apparence")
    return render(request, "planning/apparence.html", {"form": form})
