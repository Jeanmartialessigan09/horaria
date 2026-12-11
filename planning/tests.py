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
        """L'inspecteur du seul lycée voit que l'enseignant est occupé ailleurs, sans le détail du cours."""
        self.seance(self.c_bts, 1, (8, 0), (10, 0))
        self.connecter(self.inspecteur_a)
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
        rep = self.client.post(url, {"charge": self.c_tle_maths.pk, "jour": 2, "debut": "08:00", "fin": "10:00",
                                     "salle": self.s1.pk})
        self.assertRedirects(rep, reverse("classe_grille", args=[self.lycee.code, self.tle.pk]))
        self.assertEqual(Seance.objects.get().salle, self.s1)

    def test_conflit_affiche_dans_le_formulaire(self):
        self.seance(self.c_bts, 2, (8, 0), (10, 0))
        self.connecter(self.direction)
        rep = self.client.post(reverse("seance_nouvelle", args=[self.lycee.code]),
                               {"charge": self.c_tle_maths.pk, "jour": 2, "debut": "09:00", "fin": "11:00"})
        self.assertContains(rep, "Séance non enregistrée")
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
            "nom": "Nouveau", "code": "nouveau", "type": "college", "heure_debut": "07:00", "heure_fin": "17:00"})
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
