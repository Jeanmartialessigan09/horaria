from datetime import date, datetime, time, timedelta
from decimal import Decimal
from unittest import mock

from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from . import services
from .forms import ChargeForm
from .models import Charge, Enseignant, Matiere, Pointage, Seance
from .outils_tests import BaseTest

LUNDI = date(2026, 12, 7)  # un lundi passé, pour des tests indépendants de la date du jour


class Conflits(BaseTest):
    def test_meme_enseignant_meme_heure_refuse(self):
        self.seance(self.c_tle_maths, 1, (8, 0), (10, 0))
        with self.assertRaises(ValidationError) as e:
            self.seance(self.c_sec_maths, 1, (9, 0), (11, 0))
        self.assertIn("a déjà cours avec la Tle C", e.exception.messages[0])

    def test_enseignant_deja_pris_dans_un_autre_etablissement(self):
        self.seance(self.c_bts, 2, (14, 0), (16, 0))
        with self.assertRaises(ValidationError) as e:
            self.seance(self.c_tle_maths, 2, (15, 0), (17, 0))
        self.assertIn("dans un autre établissement (Institut B)", e.exception.messages[0])

    def test_classe_deja_occupee(self):
        self.seance(self.c_tle_maths, 1, (8, 0), (10, 0))
        with self.assertRaises(ValidationError) as e:
            self.seance(self.c_tle_pc, 1, (8, 30), (9, 30))
        self.assertIn("La Tle C a déjà Maths", e.exception.messages[0])

    def test_salle_deja_occupee(self):
        self.seance(self.c_tle_maths, 3, (8, 0), (10, 0), self.s1)
        with self.assertRaises(ValidationError) as e:
            self.seance(self.c_sec_pc, 3, (8, 0), (9, 0), self.s1)
        self.assertIn("Salle S1 est déjà occupée", e.exception.messages[0])
        self.seance(self.c_sec_pc, 3, (8, 0), (9, 0), self.s2)  # une autre salle convient

    def test_seances_qui_se_touchent_acceptees(self):
        self.seance(self.c_tle_maths, 1, (8, 0), (10, 0), self.s1)
        self.seance(self.c_sec_maths, 1, (10, 0), (12, 0), self.s1)
        self.assertEqual(Seance.objects.count(), 2)

    def test_jours_differents_acceptes(self):
        self.seance(self.c_tle_maths, 1)
        self.seance(self.c_sec_maths, 2)
        self.assertEqual(Seance.objects.count(), 2)

    def test_modifier_une_seance_ne_la_compare_pas_a_elle_meme(self):
        s = self.seance(self.c_tle_maths, 1, (8, 0), (10, 0))
        services.enregistrer_seance(self.c_tle_maths, 1, time(8, 30), time(10, 30), seance=s)
        s.refresh_from_db()
        self.assertEqual(s.debut, time(8, 30))
        self.assertEqual(Seance.objects.count(), 1)

    def test_rien_n_est_enregistre_en_cas_de_conflit(self):
        self.seance(self.c_tle_maths, 1)
        with self.assertRaises(ValidationError):
            self.seance(self.c_sec_maths, 1)
        self.assertEqual(Seance.objects.count(), 1)


class Creneaux(BaseTest):
    def erreur(self, **kw):
        args = {"jour": 1, "debut": time(8), "fin": time(10)} | kw
        with self.assertRaises(ValidationError) as e:
            services.enregistrer_seance(self.c_tle_maths, args["jour"], args["debut"], args["fin"])
        return " ".join(e.exception.messages)

    def test_fin_avant_debut(self):
        self.assertIn("après l'heure de début", self.erreur(debut=time(10), fin=time(9)))

    def test_hors_des_heures_de_cours(self):
        self.assertIn("entre 07:00 et 18:00", self.erreur(debut=time(17), fin=time(19)))

    def test_samedi_refuse_si_pas_de_cours(self):
        self.assertIn("Samedi n'est pas un jour de cours", self.erreur(jour=6))
        self.lycee.samedi = True
        self.lycee.save()
        self.c_tle_maths.classe.etablissement.refresh_from_db()
        self.seance(Charge.objects.get(pk=self.c_tle_maths.pk), 6, (8, 0), (10, 0))

    def test_tranches_de_5_minutes_et_duree_minimale(self):
        self.assertIn("tranches de 5 minutes", self.erreur(debut=time(8, 3), fin=time(10)))
        self.assertIn("au moins 15 minutes", self.erreur(debut=time(8), fin=time(8, 10)))

    def test_salle_d_un_autre_etablissement_refusee(self):
        from .models import Salle
        salle_b = Salle.objects.create(etablissement=self.bts, nom="B1")
        with self.assertRaises(ValidationError):
            self.seance(self.c_tle_maths, 1, salle=salle_b)


class Services(BaseTest):
    def test_enseignant_non_rattache_refuse(self):
        etranger = Enseignant.objects.create(matricule="X-9", nom="X", prenoms="Y")
        form = ChargeForm({"classe": self.tle.pk, "matiere": self.maths.pk, "enseignant": etranger.pk,
                           "heures_hebdo": "2"}, etablissement=self.lycee)
        self.assertFalse(form.is_valid())

    def test_matiere_d_un_autre_etablissement_refusee(self):
        form = ChargeForm({"classe": self.tle.pk, "matiere": self.maths_b.pk, "enseignant": self.prof.pk,
                           "heures_hebdo": "2"}, etablissement=self.lycee)
        self.assertFalse(form.is_valid())

    def test_matricule_en_majuscules(self):
        self.assertEqual(Enseignant.objects.get(pk=self.prof.pk).matricule, "M-1")

    def test_heures_placees(self):
        self.seance(self.c_tle_maths, 1, (8, 0), (10, 0))
        self.seance(self.c_tle_maths, 3, (8, 0), (9, 30))
        self.assertEqual(Charge.objects.get(pk=self.c_tle_maths.pk).minutes_planifiees, 210)
        self.assertEqual(self.c_tle_maths.minutes_dues, 240)


class Pointages(BaseTest):
    def test_pointer_puis_corriger(self):
        s = self.seance(self.c_tle_maths, 1)
        services.pointer(s, LUNDI, Pointage.ABSENT, self.direction, "Maladie")
        services.pointer(s, LUNDI, Pointage.FAIT, self.direction)
        p = Pointage.objects.get()
        self.assertEqual((p.statut, p.enseignant, p.classe, p.duree), (Pointage.FAIT, self.prof, self.tle, 120))

    def test_mauvais_jour_refuse(self):
        s = self.seance(self.c_tle_maths, 1)
        with self.assertRaises(ValidationError):
            services.pointer(s, LUNDI + timedelta(days=1), Pointage.FAIT, self.direction)

    def test_pas_de_cours_fait_dans_le_futur(self):
        s = self.seance(self.c_tle_maths, 1)
        futur = timezone.localdate() + timedelta(days=7 - timezone.localdate().weekday())  # lundi prochain
        with self.assertRaises(ValidationError):
            services.pointer(s, futur, Pointage.FAIT, self.direction)
        services.pointer(s, futur, Pointage.ANNULE, self.direction, "Fête nationale")  # annuler à l'avance : permis

    def test_historique_garde_apres_suppression_de_la_seance(self):
        s = self.seance(self.c_tle_maths, 1)
        services.pointer(s, LUNDI, Pointage.FAIT, self.direction)
        s.delete()
        p = Pointage.objects.get()
        self.assertIsNone(p.seance)
        self.assertEqual((p.matiere, p.debut), (self.maths, time(8)))


class SuiviDesHeures(BaseTest):
    def test_calculs(self):
        s1 = self.seance(self.c_tle_maths, 1, (8, 0), (10, 0))  # lundi 2 h
        s2 = self.seance(self.c_tle_maths, 3, (8, 0), (10, 0))  # mercredi 2 h
        services.pointer(s1, LUNDI, Pointage.FAIT, None)
        services.pointer(s2, LUNDI + timedelta(days=2), Pointage.ABSENT, None)
        lignes = {l["charge"].pk: l for l in services.suivi_des_heures(self.lycee, LUNDI, LUNDI + timedelta(days=6))}
        l = lignes[self.c_tle_maths.pk]
        self.assertEqual((l["dues"], l["planifiees"], l["prevues"], l["faites"], l["absences"]), (240, 240, 240, 120, 1))
        self.assertEqual((l["taux"], l["non_pointees"]), (50, 0))
        vide = lignes[self.c_tle_pc.pk]
        self.assertEqual((vide["prevues"], vide["taux"]), (0, None))

    def test_seances_non_pointees(self):
        self.seance(self.c_tle_maths, 1)
        lignes = services.suivi_des_heures(self.lycee, LUNDI - timedelta(days=7), LUNDI + timedelta(days=6))
        l = next(l for l in lignes if l["charge"] == self.c_tle_maths)
        self.assertEqual(l["non_pointees"], 2)  # deux lundis passés sans pointage

    def test_compter_jours(self):
        self.assertEqual(services.compter_jours(LUNDI, LUNDI + timedelta(days=13))[1], 2)


class OuSontIls(BaseTest):
    def test_seance_en_cours(self):
        s = self.seance(self.c_tle_maths, 1, (8, 0), (10, 0))
        moment = timezone.make_aware(datetime(2026, 12, 7, 9, 15))
        self.assertEqual(list(services.seances_du_moment(moment, [self.lycee])), [s])
        fin = timezone.make_aware(datetime(2026, 12, 7, 10, 0))  # la séance est finie à 10 h pile
        self.assertEqual(list(services.seances_du_moment(fin, [self.lycee])), [])

    def test_page_signale_l_absence(self):
        s = self.seance(self.c_tle_maths, 1, (8, 0), (10, 0))
        services.pointer(s, LUNDI, Pointage.ABSENT, None)
        self.connecter(self.inspecteur)
        rep = self.client.get(reverse("maintenant"), {"moment": "2026-12-07T09:00"})
        self.assertContains(rep, "Enseignant absent")
        self.assertContains(rep, "Tle C")

    def test_recherche_enseignant_occupe_ailleurs(self):
        """La direction du seul lycée voit que l'enseignant est occupé ailleurs, sans le détail du cours."""
        self.seance(self.c_bts, 1, (8, 0), (10, 0))
        self.connecter(self.direction)
        rep = self.client.get(reverse("maintenant"), {"moment": "2026-12-07T09:00", "q": "kouamé"})
        self.assertContains(rep, "Occupé dans un autre établissement")
        self.assertNotContains(rep, "BTS 1")

    def test_recherche_prochain_cours(self):
        self.seance(self.c_tle_maths, 1, (14, 0), (16, 0))
        self.connecter(self.inspecteur)
        rep = self.client.get(reverse("maintenant"), {"moment": "2026-12-07T09:00", "q": "M-1"})
        self.assertContains(rep, "Prochain cours à 14:00")

    def test_recherche_d_une_classe_filtre_les_cours(self):
        self.seance(self.c_tle_maths, 1, (8, 0), (10, 0))
        self.seance(self.c_sec_pc, 1, (8, 0), (10, 0))
        self.connecter(self.inspecteur)
        rep = self.client.get(reverse("maintenant"), {"moment": "2026-12-07T09:00", "q": "tle c"})
        self.assertEqual([s.charge.classe for s in (l["seance"] for l in rep.context["lignes"])], [self.tle])


class Pages(BaseTest):
    def test_saisie_d_une_seance_par_le_formulaire(self):
        self.connecter(self.direction)
        url = reverse("seance_nouvelle", args=[self.lycee.code]) + f"?classe={self.tle.pk}"
        rep = self.client.post(url, {"enseignant": self.prof.pk, "classe": self.tle.pk, "matiere": self.maths.pk,
                                     "jour": 2, "debut": "08:00", "fin": "10:00", "salle": self.s1.pk})
        self.assertRedirects(rep, reverse("classe_grille", args=[self.lycee.code, self.tle.pk]))
        self.assertEqual(Seance.objects.get().salle, self.s1)

    def test_conflit_affiche_dans_le_formulaire(self):
        self.seance(self.c_bts, 2, (8, 0), (10, 0))
        self.connecter(self.direction)
        rep = self.client.post(reverse("seance_nouvelle", args=[self.lycee.code]),
                               {"enseignant": self.prof.pk, "classe": self.tle.pk, "matiere": self.maths.pk,
                                "jour": 2, "debut": "09:00", "fin": "11:00"})
        self.assertContains(rep, "Cours non enregistré")
        self.assertContains(rep, "dans un autre établissement")
        self.assertEqual(Seance.objects.count(), 1)

    def test_grilles_et_listes_s_affichent(self):
        self.seance(self.c_tle_maths, 1, (8, 0), (10, 0), self.s1)
        self.connecter(self.direction)
        e = self.lycee.code
        for url in [reverse("accueil"), reverse("etablissement", args=[e]), reverse("classe_grille", args=[e, self.tle.pk]),
                    reverse("salle_grille", args=[e, self.s1.pk]), reverse("enseignants", args=[e]),
                    reverse("matieres", args=[e]), reverse("salles", args=[e]), reverse("services", args=[e]),
                    reverse("appel", args=[e]), reverse("suivi", args=[e]), reverse("enseignant_grille", args=[self.prof.pk]),
                    reverse("maintenant"), reverse("service_nouveau", args=[e]), reverse("reglages", args=[e])]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_appel_du_jour(self):
        s = self.seance(self.c_tle_maths, 1)
        self.connecter(self.direction)
        url = reverse("appel_pointer", args=[self.lycee.code, s.pk])
        self.client.post(url, {"date": LUNDI.isoformat(), "statut": "absent", "motif": "Maladie"})
        p = Pointage.objects.get()
        self.assertEqual((p.statut, p.motif, p.saisi_par), ("absent", "Maladie", self.direction))
        rep = self.client.get(reverse("appel", args=[self.lycee.code]), {"date": LUNDI.isoformat()})
        self.assertContains(rep, "Enseignant absent")

    def test_tout_marquer_fait(self):
        s1 = self.seance(self.c_tle_maths, 1, (8, 0), (10, 0))
        self.seance(self.c_sec_pc, 1, (8, 0), (10, 0))
        services.pointer(s1, LUNDI, Pointage.ABSENT, None)
        self.connecter(self.direction)
        self.client.post(reverse("appel_tout_fait", args=[self.lycee.code]), {"date": LUNDI.isoformat()})
        self.assertEqual(sorted(Pointage.objects.values_list("statut", flat=True)), ["absent", "fait"])

    def test_rattacher_un_enseignant_existant(self):
        self.connecter(self.direction_b)
        self.client.post(reverse("enseignant_rattacher", args=[self.bts.code]), {"matricule": "m-2"})
        self.assertTrue(self.prof2.etablissements.filter(pk=self.bts.pk).exists())

    def test_nouvel_enseignant_matricule_deja_pris(self):
        self.connecter(self.direction)
        rep = self.client.post(reverse("enseignant_nouveau", args=[self.lycee.code]),
                               {"matricule": "M-1", "nom": "Autre", "prenoms": "X"})
        self.assertContains(rep, "rattachez cet enseignant")
        self.assertEqual(Enseignant.objects.filter(matricule="M-1").count(), 1)

    def test_nom_de_matiere_en_double(self):
        self.connecter(self.direction)
        rep = self.client.post(reverse("matiere_nouvelle", args=[self.lycee.code]), {"nom": "maths", "couleur": "vert"})
        self.assertContains(rep, "existe déjà")
        self.assertEqual(Matiere.objects.filter(etablissement=self.lycee).count(), 2)

    def test_supprimer_un_service_garde_les_pointages(self):
        s = self.seance(self.c_tle_pc, 1)
        services.pointer(s, LUNDI, Pointage.FAIT, None)
        self.connecter(self.direction)
        self.client.post(reverse("service_supprimer", args=[self.lycee.code, self.c_tle_pc.pk]))
        self.assertFalse(Charge.objects.filter(pk=self.c_tle_pc.pk).exists())
        self.assertEqual(Pointage.objects.count(), 1)

    def test_grille_de_classe_est_correcte(self):
        self.seance(self.c_tle_maths, 1, (8, 0), (10, 0))
        self.connecter(self.direction)
        rep = self.client.get(reverse("classe_grille", args=[self.lycee.code, self.tle.pk]))
        bloc = rep.context["grille"]["colonnes"][0]["blocs"][0]
        self.assertAlmostEqual(bloc["haut"], 100 / 11)  # 8 h dans une journée 7 h - 18 h
        self.assertAlmostEqual(bloc["hauteur"], 200 / 11)
        self.assertContains(rep, "top:9.091%")  # point décimal, même en français

    def test_duree_affichee(self):
        from .templatetags.horaria import duree
        self.assertEqual((duree(150), duree(120), duree(0)), ("2 h 30", "2 h", "0 h"))


class Reglages(BaseTest):
    def test_heures_incoherentes_refusees(self):
        self.connecter(self.direction)
        rep = self.client.post(reverse("reglages", args=[self.lycee.code]), {
            "nom": "Lycée A", "type": "lycee", "heure_debut": "18:00", "heure_fin": "07:00"})
        self.assertContains(rep, "La fin des cours doit être après le début")

    def test_seul_l_admin_cree_un_etablissement(self):
        self.connecter(self.direction)
        self.assertEqual(self.client.get(reverse("etablissement_nouveau")).status_code, 302)
        self.connecter(self.admin)
        self.client.post(reverse("etablissement_nouveau"), {
            "nom": "Nouveau", "code": "nouveau", "type": "college", "heure_debut": "07:00", "heure_fin": "17:00",
            "dir-choix": "existant", "dir-existant": self.direction.pk})
        self.assertTrue(self.lycee.__class__.objects.filter(code="nouveau").exists())


class Demonstration(BaseTest):
    def test_commande_refuse_une_base_non_vide(self):
        from io import StringIO

        from django.core.management import call_command
        from django.core.management.base import CommandError
        with self.assertRaises(CommandError):
            call_command("donnees_demo", stdout=StringIO())


class DemonstrationVide(__import__("django.test", fromlist=["TestCase"]).TestCase):
    def test_donnees_demo_completes_et_sans_conflit(self):
        from io import StringIO

        from django.core.management import call_command
        with mock.patch.dict("os.environ", {"HORARIA_DEMO_MDP": "Demo-Test-2026!"}):
            call_command("donnees_demo", stdout=StringIO())
        self.assertTrue(all(c.minutes_planifiees == c.minutes_dues for c in Charge.objects.all()))
        for s in Seance.objects.select_related("charge"):  # aucune séance ne chevauche une autre du même enseignant
            self.assertEqual(services.conflits(s.charge, s.jour, s.debut, s.fin, s.salle, exclure=s.pk), [])
        self.assertGreater(Pointage.objects.count(), 100)


class Suggestions(BaseTest):
    """Propositions pendant la frappe : premières lettres, sans tenir compte des accents ni des majuscules."""

    def titres(self, q):
        return [r["titre"] for r in self.client.get(reverse("suggestions"), {"q": q}).json()["resultats"]]

    def test_premieres_lettres_sans_accents(self):
        self.connecter(self.inspecteur)
        self.assertIn("KOUAMÉ Éric", self.titres("kou"))
        self.assertIn("KOUAMÉ Éric", self.titres("eri"))  # « Éric » trouvé avec « eri »
        self.assertIn("KONÉ Mariam", self.titres("ko"))
        self.assertNotIn("KONÉ Mariam", self.titres("kou"))

    def test_classes_proposees(self):
        self.connecter(self.inspecteur)
        rep = self.client.get(reverse("suggestions"), {"q": "tle"}).json()["resultats"]
        self.assertEqual([(r["type"], r["titre"]) for r in rep], [("Classe", "Tle C")])
        self.assertEqual(rep[0]["url"], reverse("classe_grille", args=[self.lycee.code, self.tle.pk]))

    def test_seulement_les_etablissements_visibles(self):
        from .models import Enseignant
        seul_bts = Enseignant.objects.create(matricule="B-7", nom="KOUASSI", prenoms="Yao")
        seul_bts.etablissements.add(self.bts)
        self.connecter(self.direction)  # direction du lycée seulement
        self.assertNotIn("KOUASSI Yao", self.titres("kou"))
        self.assertNotIn("BTS 1", self.titres("bts"))

    def test_reserve_au_suivi(self):
        self.connecter(self.sans_role)
        self.assertEqual(self.client.get(reverse("suggestions"), {"q": "ko"}).status_code, 403)

    def test_vide(self):
        self.connecter(self.inspecteur)
        self.assertEqual(self.titres(""), [])


class PlanningEnseignant(BaseTest):
    def test_liste_de_tous_les_enseignants(self):
        self.seance(self.c_tle_maths, 1, (8, 0), (10, 0))
        self.connecter(self.inspecteur)
        rep = self.client.get(reverse("enseignants_tous"))
        self.assertContains(rep, "KOUAMÉ")
        self.assertContains(rep, "KONÉ")
        self.assertContains(rep, "Sa semaine")
        rep = self.client.get(reverse("enseignants_tous"), {"q": "mari"})
        self.assertContains(rep, "KONÉ")
        self.assertNotContains(rep, "KOUAMÉ")

    def test_liste_limitee_a_ses_etablissements(self):
        self.connecter(self.direction_b)  # BTS : seul KOUAMÉ y travaille
        rep = self.client.get(reverse("enseignants_tous"))
        self.assertContains(rep, "KOUAMÉ")
        self.assertNotContains(rep, "KONÉ")
        self.connecter(self.sans_role)
        self.assertEqual(self.client.get(reverse("enseignants_tous")).status_code, 403)

    def test_semaine_complete_avec_resume(self):
        self.seance(self.c_tle_maths, 1, (8, 0), (10, 0))
        s = self.seance(self.c_bts, 2, (8, 0), (11, 0))
        services.pointer(s, timezone.localdate() - timedelta(days=(timezone.localdate().isoweekday() - 2) % 7 or 7),
                         Pointage.ABSENT, None, "Maladie")
        self.connecter(self.inspecteur)
        rep = self.client.get(reverse("enseignant_grille", args=[self.prof.pk]))
        self.assertContains(rep, "Sa semaine")
        self.assertContains(rep, "En ce moment")
        self.assertEqual(dict(rep.context["par_etab"]), {"Lycée A": 120, "Institut B": 180})
        self.assertContains(rep, "Maladie")

    def test_heures_ailleurs_sans_nom_de_l_etablissement(self):
        self.seance(self.c_bts, 2, (8, 0), (10, 0))
        self.connecter(self.direction)  # ne suit pas l'institut B
        rep = self.client.get(reverse("enseignant_grille", args=[self.prof.pk]))
        self.assertEqual(dict(rep.context["par_etab"]), {"Autre établissement": 120})
        self.assertNotContains(rep, "Institut B")

    def test_situation_du_moment(self):
        s = self.seance(self.c_tle_maths, 1, (8, 0), (10, 0))
        moment = timezone.make_aware(datetime(2026, 12, 7, 9, 0))
        st = services.situation(self.prof, moment, {self.lycee.pk})
        self.assertEqual((st["actuelle"], st["actuelle_visible"]), (s, True))
        st = services.situation(self.prof, moment, {self.bts.pk})
        self.assertFalse(st["actuelle_visible"])


class CreationRapide(BaseTest):
    def creer(self, **donnees):
        self.connecter(self.admin)
        base = {"nom": "Nouvelle école", "type": "college", "ville": "Yopougon", "heure_debut": "07:00",
                "heure_fin": "17:00", "nb_salles": "3", "groupes": "1",
                "dir-choix": "nouveau", "dir-prenoms": "Awa", "dir-nom": "Test"}
        return self.client.post(reverse("etablissement_nouveau"), base | donnees)

    def etab(self, nom="Nouvelle école"):
        from .models import Etablissement
        return Etablissement.objects.get(nom=nom)

    def test_college_avec_plusieurs_classes_par_niveau(self):
        rep = self.creer(**{"college-niveaux": ["6e", "5e", "4e", "3e"], "groupes": "2",
                            "college-matieres": ["Français", "Mathématiques"]})
        e = self.etab()
        self.assertEqual(rep.status_code, 200)
        self.assertContains(rep, "est créé")
        self.assertEqual(sorted(e.classes.values_list("nom", flat=True)),
                         sorted(["6e 1", "6e 2", "5e 1", "5e 2", "4e 1", "4e 2", "3e 1", "3e 2"]))
        self.assertEqual(list(e.matieres.values_list("nom", flat=True)), ["Français", "Mathématiques"])
        self.assertEqual(e.salles.count(), 3)
        self.assertEqual(e.code, "nouvelle-ecole")

    def test_lycee_par_series(self):
        self.creer(type="lycee", **{"lycee-niveaux": ["Seconde", "Terminale"], "lycee-filieres": ["A", "C"],
                                    "autres_filieres": "E"})
        noms = set(self.etab().classes.values_list("nom", flat=True))
        self.assertEqual(noms, {"2nde A", "2nde C", "2nde E", "Tle A", "Tle C", "Tle E"})

    def test_grande_ecole_par_filiere(self):
        self.creer(type="superieur", nb_salles="3", **{"superieur-niveaux": ["1re année", "2e année"],
                                                       "superieur-filieres": ["IDA", "FCGE"],
                                                       "superieur-matieres": ["Algorithmique"]})
        e = self.etab()
        self.assertEqual(set(e.classes.values_list("nom", flat=True)), {"IDA 1", "IDA 2", "FCGE 1", "FCGE 2"})
        self.assertEqual(list(e.salles.values_list("nom", flat=True)), ["Amphi A", "Salle 1", "Salle 2"])
        self.assertFalse(e.classes.filter(nom__startswith="6e").exists())

    def test_cases_d_un_autre_type_ignorees(self):
        self.creer(type="superieur", **{"college-niveaux": ["6e"], "superieur-niveaux": ["Master 1"],
                                        "superieur-filieres": ["IDA"], "superieur-niveaux_inconnu": ["X"]})
        self.assertEqual(list(self.etab().classes.values_list("nom", flat=True)), ["IDA M1"])

    def test_valeurs_inventees_refusees_et_classes_libres(self):
        self.creer(**{"college-niveaux": ["6e", "Licence 9"], "college-matieres": ["Piratage"],
                      "autres_classes": "Prépa concours, prépa CONCOURS", "autres_matieres": "Latin"})
        e = self.etab()
        self.assertEqual(sorted(e.classes.values_list("nom", flat=True)), ["6e", "Prépa concours"])
        self.assertEqual(list(e.matieres.values_list("nom", flat=True)), ["Latin"])

    def test_couleurs_variees(self):
        self.creer(**{"college-matieres": ["Français", "Mathématiques", "Anglais"]})
        self.assertEqual(len(set(self.etab().matieres.values_list("couleur", flat=True))), 3)

    def test_code_unique_fabrique(self):
        self.creer(nom="Lycée A")  # « lycee-a » est déjà pris
        nouveau = self.lycee.__class__.objects.exclude(pk=self.lycee.pk).get(nom="Lycée A")
        self.assertEqual(nouveau.code, "lycee-a-2")

    def test_code_deja_pris_refuse(self):
        rep = self.creer(code="lycee-a")
        self.assertContains(rep, "Ce code est déjà pris")

    def test_reserve_a_l_administrateur(self):
        self.connecter(self.direction)
        rep = self.client.post(reverse("etablissement_nouveau"), {"nom": "X", "type": "college",
                                                                   "heure_debut": "07:00", "heure_fin": "17:00"})
        self.assertEqual(rep.status_code, 302)
        self.assertFalse(self.lycee.__class__.objects.filter(nom="X").exists())

    def test_page_s_affiche(self):
        self.connecter(self.admin)
        rep = self.client.get(reverse("etablissement_nouveau"))
        self.assertContains(rep, "Grande école, université ou BTS")
        self.assertContains(rep, "IDA (informatique")
        self.assertContains(rep, "CM2")


class SaisieSimple(BaseTest):
    """Remplir la semaine d'un enseignant directement : enseignant, classe, matière, jour, heures. Sans « service »."""

    def ajouter(self, depuis="enseignant", **donnees):
        base = {"enseignant": self.prof2.pk, "classe": self.tle.pk, "matiere": self.maths.pk, "jour": 3,
                "debut": "08:00", "fin": "10:00"}
        url = reverse("seance_nouvelle", args=[self.lycee.code]) + f"?depuis={depuis}"
        return self.client.post(url, base | donnees)

    def test_ajout_depuis_la_semaine_de_l_enseignant_sans_service_prealable(self):
        self.connecter(self.direction)
        self.assertFalse(Charge.objects.filter(enseignant=self.prof2, matiere=self.maths).exists())
        rep = self.ajouter()
        self.assertRedirects(rep, reverse("enseignant_grille", args=[self.prof2.pk]))
        charge = Charge.objects.get(enseignant=self.prof2, classe=self.tle, matiere=self.maths)
        self.assertEqual(charge.heures_hebdo, Decimal(2))
        self.ajouter(jour=4, debut="14:00", fin="15:30")
        charge.refresh_from_db()
        self.assertEqual((charge.seances.count(), charge.heures_hebdo), (2, Decimal("3.5")))
        rep = self.client.get(reverse("enseignant_grille", args=[self.prof2.pk]))
        self.assertContains(rep, "Ajouter un cours")
        self.assertContains(rep, "Cliquez sur une case vide")

    def test_service_existant_complete_sans_changer_les_heures_dues(self):
        """KOUAMÉ doit 4 h de maths en Tle C : placer 2 h n'augmente pas les heures dues."""
        self.connecter(self.direction)
        self.ajouter(enseignant=self.prof.pk)
        self.c_tle_maths.refresh_from_db()
        self.assertEqual(self.c_tle_maths.heures_hebdo, Decimal(4))
        self.assertEqual(self.c_tle_maths.seances.count(), 1)

    def test_conflits_toujours_controles(self):
        self.seance(self.c_bts, 3, (8, 0), (10, 0))  # KOUAMÉ est au BTS mercredi 8 h
        self.connecter(self.direction)
        rep = self.ajouter(enseignant=self.prof.pk, debut="09:00", fin="11:00")
        self.assertContains(rep, "dans un autre établissement")
        self.assertEqual(Seance.objects.count(), 1)

    def test_conflit_sans_service_cree_pour_rien(self):
        self.seance(self.c_tle_pc, 3, (8, 0), (10, 0))  # la Tle C a déjà cours
        self.connecter(self.direction)
        rep = self.ajouter(matiere=self.pc.pk, enseignant=self.prof.pk)
        self.assertContains(rep, "Cours non enregistré")
        self.assertFalse(Charge.objects.filter(enseignant=self.prof, matiere=self.pc).exists())

    def test_jour_et_heure_preremplis_par_le_clic(self):
        self.connecter(self.direction)
        rep = self.client.get(reverse("seance_nouvelle", args=[self.lycee.code]),
                              {"depuis": "enseignant", "enseignant": self.prof.pk, "jour": 2, "debut": "09:30"})
        self.assertEqual(rep.context["form"]["jour"].value(), "2")
        self.assertEqual(str(rep.context["form"]["fin"].value()), "10:30:00")
        self.assertContains(rep, "Ajouter ce cours")

    def test_modifier_un_cours_change_de_classe(self):
        self.connecter(self.direction)
        self.ajouter()
        s = Seance.objects.get()
        url = reverse("seance_modifier", args=[self.lycee.code, s.pk]) + "?depuis=enseignant"
        rep = self.client.post(url, {"enseignant": self.prof2.pk, "classe": self.seconde.pk, "matiere": self.maths.pk,
                                     "jour": 3, "debut": "08:00", "fin": "10:00"})
        self.assertRedirects(rep, reverse("enseignant_grille", args=[self.prof2.pk]))
        s.refresh_from_db()
        self.assertEqual(s.charge.classe, self.seconde)
        # Le service de la Tle C, devenu vide, a disparu
        self.assertFalse(Charge.objects.filter(enseignant=self.prof2, classe=self.tle, matiere=self.maths).exists())

    def test_supprimer_un_cours(self):
        self.connecter(self.direction)
        self.ajouter()
        self.ajouter(jour=4)
        s1, s2 = Seance.objects.order_by("jour")
        rep = self.client.post(reverse("seance_supprimer", args=[self.lycee.code, s1.pk]), {"depuis": "enseignant"})
        self.assertRedirects(rep, reverse("enseignant_grille", args=[self.prof2.pk]))
        charge = Charge.objects.get(enseignant=self.prof2, classe=self.tle, matiere=self.maths)
        self.assertEqual(charge.heures_hebdo, Decimal(2))
        self.client.post(reverse("seance_supprimer", args=[self.lycee.code, s2.pk]))
        self.assertFalse(Charge.objects.filter(pk=charge.pk).exists())

    def test_clic_sur_un_cours_de_la_semaine_ouvre_sa_modification(self):
        s = self.seance(self.c_tle_maths, 1, (8, 0), (10, 0))
        b = self.seance(self.c_bts, 2, (8, 0), (10, 0))
        self.connecter(self.direction)
        rep = self.client.get(reverse("enseignant_grille", args=[self.prof.pk]))
        self.assertContains(rep, reverse("seance_modifier", args=[self.lycee.code, s.pk]) + "?depuis=enseignant")
        self.assertNotContains(rep, reverse("seance_modifier", args=[self.bts.code, b.pk]))

    def test_inspection_ne_peut_pas_ajouter(self):
        self.connecter(self.inspecteur)
        rep = self.client.get(reverse("enseignant_grille", args=[self.prof.pk]))
        self.assertNotContains(rep, "Ajouter un cours")
        self.assertEqual(self.ajouter().status_code, 403)
        self.assertFalse(Seance.objects.exists())

    def test_matiere_ou_enseignant_d_un_autre_etablissement_refuses(self):
        self.connecter(self.direction)
        rep = self.ajouter(matiere=self.maths_b.pk)
        self.assertEqual(rep.status_code, 200)
        from .models import Enseignant
        etranger = Enseignant.objects.create(matricule="X-9", nom="X", prenoms="Y")
        etranger.etablissements.add(self.bts)
        self.ajouter(enseignant=etranger.pk)
        self.assertFalse(Seance.objects.exists())

    def test_nouvel_enseignant_amene_sur_sa_semaine(self):
        from .models import Enseignant
        self.connecter(self.direction)
        rep = self.client.post(reverse("enseignant_nouveau", args=[self.lycee.code]),
                               {"matricule": "n-5", "nom": "BAMBA", "prenoms": "Awa"})
        ens = Enseignant.objects.get(matricule="N-5")
        self.assertRedirects(rep, reverse("enseignant_grille", args=[ens.pk]))


class GestionEnseignants(BaseTest):
    def test_modifier_la_fiche(self):
        self.connecter(self.direction)
        rep = self.client.post(reverse("enseignant_modifier", args=[self.lycee.code, self.prof2.pk]),
                               {"matricule": "M-2", "nom": "KONÉ", "prenoms": "Mariam Awa", "telephone": "0707"})
        self.assertRedirects(rep, reverse("enseignant_grille", args=[self.prof2.pk]))
        self.prof2.refresh_from_db()
        self.assertEqual(self.prof2.prenoms, "Mariam Awa")

    def test_retirer_un_enseignant_de_son_seul_etablissement(self):
        from .models import Enseignant
        self.seance(self.c_tle_pc, 1, (8, 0), (10, 0))
        self.connecter(self.direction)
        rep = self.client.post(reverse("enseignant_retirer", args=[self.lycee.code, self.prof2.pk]))
        self.assertRedirects(rep, reverse("enseignants", args=[self.lycee.code]))
        self.assertFalse(Enseignant.objects.filter(pk=self.prof2.pk).exists())
        self.assertFalse(Seance.objects.exists())

    def test_retirer_un_enseignant_partage_garde_ses_autres_cours(self):
        self.seance(self.c_tle_maths, 1, (8, 0), (10, 0))
        b = self.seance(self.c_bts, 2, (8, 0), (10, 0))
        self.connecter(self.direction)
        self.client.post(reverse("enseignant_retirer", args=[self.lycee.code, self.prof.pk]))
        self.prof.refresh_from_db()
        self.assertEqual(list(self.prof.etablissements.all()), [self.bts])
        self.assertEqual(list(Seance.objects.all()), [b])

    def test_retirer_garde_l_historique_des_pointages(self):
        from .models import Enseignant
        s = self.seance(self.c_tle_pc, 1, (8, 0), (10, 0))
        services.pointer(s, LUNDI, Pointage.FAIT, None)
        self.connecter(self.direction)
        self.client.post(reverse("enseignant_retirer", args=[self.lycee.code, self.prof2.pk]))
        self.assertTrue(Enseignant.objects.filter(pk=self.prof2.pk).exists())
        self.assertEqual(Pointage.objects.count(), 1)

    def test_retirer_reserve_a_la_direction_de_l_etablissement(self):
        self.connecter(self.direction_b)
        rep = self.client.post(reverse("enseignant_retirer", args=[self.lycee.code, self.prof2.pk]))
        self.assertEqual(rep.status_code, 404)
        self.connecter(self.inspecteur)
        self.assertEqual(self.client.post(reverse("enseignant_retirer", args=[self.lycee.code, self.prof2.pk])).status_code, 403)
        self.connecter(self.direction)
        self.assertEqual(self.client.get(reverse("enseignant_retirer", args=[self.lycee.code, self.prof2.pk])).status_code, 405)
        self.assertTrue(self.prof2.etablissements.filter(pk=self.lycee.pk).exists())


class ListeEnseignants(BaseTest):
    def test_nombre_d_etablissements_de_chaque_enseignant(self):
        self.connecter(self.direction)
        rep = self.client.get(reverse("enseignants", args=[self.lycee.code]))
        nb = {e.pk: e.nb_etabs for e in rep.context["objets"]}
        self.assertEqual(nb, {self.prof.pk: 2, self.prof2.pk: 1})
        self.assertContains(rep, "2 établissements")


class Suppressions(BaseTest):
    """Tout ce qu'on peut ajouter peut être supprimé, après une page de confirmation qui dit ce qui disparaît."""

    def test_supprimer_une_classe_avec_ses_cours_et_son_historique(self):
        from .models import Classe
        s = self.seance(self.c_tle_maths, 1, (8, 0), (10, 0))
        services.pointer(s, LUNDI, Pointage.FAIT, None)
        self.connecter(self.direction)
        url = reverse("objet_supprimer", args=[self.lycee.code, "classes", self.tle.pk])
        rep = self.client.get(url)
        self.assertContains(rep, "Supprimer la classe « Tle C » ?")
        self.assertContains(rep, "ses 1 cours")
        self.assertTrue(Classe.objects.filter(pk=self.tle.pk).exists())  # rien n'est supprimé par la page
        rep = self.client.post(url)
        self.assertRedirects(rep, reverse("etablissement", args=[self.lycee.code]))
        self.assertFalse(Classe.objects.filter(pk=self.tle.pk).exists())
        self.assertFalse(Seance.objects.exists())
        self.assertFalse(Pointage.objects.exists())
        self.assertFalse(Charge.objects.filter(classe_id=self.tle.pk).exists())

    def test_supprimer_une_matiere(self):
        self.seance(self.c_tle_pc, 1, (8, 0), (10, 0))
        self.seance(self.c_tle_maths, 2, (8, 0), (10, 0))
        self.connecter(self.direction)
        self.client.post(reverse("objet_supprimer", args=[self.lycee.code, "matieres", self.pc.pk]))
        self.assertFalse(Matiere.objects.filter(pk=self.pc.pk).exists())
        self.assertEqual([s.charge.matiere for s in Seance.objects.all()], [self.maths])

    def test_supprimer_une_salle_garde_les_cours_sans_salle(self):
        from .models import Salle
        s = self.seance(self.c_tle_maths, 1, (8, 0), (10, 0), self.s1)
        self.connecter(self.direction)
        self.assertContains(self.client.get(reverse("objet_supprimer", args=[self.lycee.code, "salles", self.s1.pk])),
                            "restent dans l'emploi du temps, mais sans salle")
        self.client.post(reverse("objet_supprimer", args=[self.lycee.code, "salles", self.s1.pk]))
        self.assertFalse(Salle.objects.filter(pk=self.s1.pk).exists())
        s.refresh_from_db()
        self.assertIsNone(s.salle)

    def test_boutons_supprimer_presents(self):
        self.connecter(self.direction)
        e = self.lycee.code
        self.assertContains(self.client.get(reverse("etablissement", args=[e])),
                            reverse("objet_supprimer", args=[e, "classes", self.tle.pk]))
        self.assertContains(self.client.get(reverse("matieres", args=[e])),
                            reverse("objet_supprimer", args=[e, "matieres", self.maths.pk]))
        self.assertContains(self.client.get(reverse("salles", args=[e])),
                            reverse("objet_supprimer", args=[e, "salles", self.s1.pk]))
        self.assertContains(self.client.get(reverse("objet_modifier", args=[e, "classes", self.tle.pk])), "🗑 Supprimer")

    def test_suppression_reservee_a_la_direction_de_l_etablissement(self):
        from .models import Classe
        url = reverse("objet_supprimer", args=[self.lycee.code, "classes", self.tle.pk])
        self.connecter(self.inspecteur)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.connecter(self.direction_b)
        self.assertEqual(self.client.post(url).status_code, 404)
        self.connecter(self.direction)  # la classe du BTS sous l'adresse du lycée
        self.assertEqual(self.client.post(reverse("objet_supprimer", args=[self.lycee.code, "classes", self.bts1.pk])).status_code, 404)
        self.assertTrue(Classe.objects.filter(pk=self.tle.pk).exists())

    def test_supprimer_un_etablissement_en_retapant_son_nom(self):
        from .models import Enseignant, Etablissement
        self.seance(self.c_tle_maths, 1, (8, 0), (10, 0))
        b = self.seance(self.c_bts, 2, (8, 0), (10, 0))
        url = reverse("etablissement_supprimer", args=[self.lycee.code])
        self.connecter(self.direction)
        self.assertEqual(self.client.post(url, {"nom": "Lycée A"}).status_code, 302)  # pas l'administrateur
        self.assertTrue(Etablissement.objects.filter(pk=self.lycee.pk).exists())
        self.connecter(self.admin)
        rep = self.client.post(url, {"nom": "Lycée"})
        self.assertContains(rep, "Le nom tapé ne correspond pas")
        self.assertTrue(Etablissement.objects.filter(pk=self.lycee.pk).exists())
        rep = self.client.post(url, {"nom": "lycée a"})
        self.assertRedirects(rep, reverse("accueil"))
        self.assertFalse(Etablissement.objects.filter(pk=self.lycee.pk).exists())
        self.assertEqual(list(Seance.objects.all()), [b])  # le BTS ne bouge pas
        self.assertTrue(Enseignant.objects.filter(pk=self.prof.pk).exists())  # aussi au BTS : gardé
        self.assertFalse(Enseignant.objects.filter(pk=self.prof2.pk).exists())  # seulement au lycée : supprimé
        self.direction.refresh_from_db()
        self.assertFalse(self.direction.profil.etablissements.exists())

    def test_bandeau_lecture_seule_pour_l_inspection(self):
        self.connecter(self.inspecteur)
        self.assertContains(self.client.get(reverse("accueil")), "Compte Inspection")
        self.connecter(self.direction)
        self.assertNotContains(self.client.get(reverse("accueil")), "Compte Inspection")
