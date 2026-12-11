"""Droits d'accès : chacun ne voit que ce qui le concerne."""
from django.urls import reverse

from planning.models import Pointage, Seance
from planning.outils_tests import MDP, BaseTest


class Acces(BaseTest):
    def test_connexion_obligatoire(self):
        for url in [reverse("accueil"), reverse("maintenant"), reverse("etablissement", args=["lycee-a"]),
                    reverse("enseignant_grille", args=[self.prof.pk])]:
            with self.subTest(url=url):
                rep = self.client.get(url)
                self.assertEqual(rep.status_code, 302)
                self.assertTrue(rep.url.startswith(reverse("connexion")))

    def test_connexion_reelle(self):
        rep = self.client.post(reverse("connexion"), {"username": "direction", "password": MDP})
        self.assertRedirects(rep, reverse("accueil"))

    def test_direction_ne_voit_pas_un_autre_etablissement(self):
        self.connecter(self.direction)
        self.assertEqual(self.client.get(reverse("etablissement", args=["institut-b"])).status_code, 404)
        self.assertEqual(self.client.get(reverse("classe_grille", args=["institut-b", self.bts1.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("accueil")), "Institut B")

    def test_objet_d_un_autre_etablissement_dans_l_adresse(self):
        """La classe du BTS demandée sous l'adresse du lycée : introuvable."""
        self.connecter(self.direction)
        self.assertEqual(self.client.get(reverse("classe_grille", args=["lycee-a", self.bts1.pk])).status_code, 404)

    def test_inspection_en_lecture_seule(self):
        self.connecter(self.inspecteur)
        self.assertEqual(self.client.get(reverse("etablissement", args=["institut-b"])).status_code, 200)
        self.assertEqual(self.client.get(reverse("suivi", args=["lycee-a"])).status_code, 200)
        rep = self.client.post(reverse("seance_nouvelle", args=["lycee-a"]),
                               {"charge": self.c_tle_maths.pk, "jour": 1, "debut": "08:00", "fin": "10:00"})
        self.assertEqual(rep.status_code, 403)
        self.assertEqual(self.client.get(reverse("classe_nouvelle", args=["lycee-a"])).status_code, 403)
        self.assertFalse(Seance.objects.exists())

    def test_inspection_ne_pointe_pas(self):
        s = self.seance(self.c_tle_maths, 1)
        self.connecter(self.inspecteur)
        rep = self.client.post(reverse("appel_pointer", args=["lycee-a", s.pk]), {"date": "2026-12-07", "statut": "fait"})
        self.assertEqual(rep.status_code, 403)
        self.assertFalse(Pointage.objects.exists())

    def test_enseignant_voit_seulement_son_emploi_du_temps(self):
        self.connecter(self.enseignant)
        self.assertRedirects(self.client.get(reverse("accueil")), reverse("enseignant_grille", args=[self.prof.pk]))
        self.assertEqual(self.client.get(reverse("enseignant_grille", args=[self.prof2.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("maintenant")).status_code, 403)
        self.assertEqual(self.client.get(reverse("appel", args=["lycee-a"])).status_code, 403)
        self.assertEqual(self.client.get(reverse("suivi", args=["lycee-a"])).status_code, 403)

    def test_enseignant_voit_ses_cours_des_deux_etablissements(self):
        self.seance(self.c_tle_maths, 1, (8, 0), (10, 0))
        self.seance(self.c_bts, 2, (8, 0), (10, 0))
        self.connecter(self.enseignant)
        rep = self.client.get(reverse("enseignant_grille", args=[self.prof.pk]))
        self.assertContains(rep, "Tle C")
        self.assertContains(rep, "BTS 1")

    def test_cours_d_un_etablissement_non_suivi_masques(self):
        """La direction du lycée voit que l'enseignant est occupé au BTS, sans savoir avec quelle classe."""
        self.seance(self.c_bts, 2, (8, 0), (10, 0))
        self.connecter(self.direction)
        rep = self.client.get(reverse("enseignant_grille", args=[self.prof.pk]))
        self.assertContains(rep, "Occupé (autre établissement)")
        self.assertNotContains(rep, "BTS 1")

    def test_direction_ne_voit_pas_un_enseignant_d_ailleurs(self):
        from planning.models import Enseignant
        etranger = Enseignant.objects.create(matricule="Z-1", nom="Z", prenoms="Z")
        etranger.etablissements.add(self.bts)
        self.connecter(self.direction)
        self.assertEqual(self.client.get(reverse("enseignant_grille", args=[etranger.pk])).status_code, 404)

    def test_modification_par_get_impossible(self):
        s = self.seance(self.c_tle_maths, 1)
        self.connecter(self.direction)
        self.assertEqual(self.client.get(reverse("seance_supprimer", args=["lycee-a", s.pk])).status_code, 405)
        self.assertTrue(Seance.objects.filter(pk=s.pk).exists())

    def test_seance_d_un_autre_etablissement_non_modifiable(self):
        s = self.seance(self.c_bts, 1)
        self.connecter(self.direction)
        self.assertEqual(self.client.post(reverse("seance_supprimer", args=["lycee-a", s.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("seance_supprimer", args=["institut-b", s.pk])).status_code, 404)
        self.assertTrue(Seance.objects.filter(pk=s.pk).exists())
