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
                               {"enseignant": self.prof.pk, "classe": self.tle.pk, "matiere": self.maths.pk,
                                "jour": 1, "debut": "08:00", "fin": "10:00"})
        self.assertEqual(rep.status_code, 403)
        self.assertEqual(self.client.get(reverse("classe_nouvelle", args=["lycee-a"])).status_code, 403)
        self.assertFalse(Seance.objects.exists())

    def test_inspection_ne_pointe_pas(self):
        s = self.seance(self.c_tle_maths, 1)
        self.connecter(self.inspecteur)
        rep = self.client.post(reverse("appel_pointer", args=["lycee-a", s.pk]), {"date": "2026-12-07", "statut": "fait"})
        self.assertEqual(rep.status_code, 403)
        self.assertFalse(Pointage.objects.exists())

    def test_compte_sans_role_ne_voit_rien(self):
        self.connecter(self.sans_role)
        self.assertContains(self.client.get(reverse("accueil")), "Compte sans rôle")
        self.assertEqual(self.client.get(reverse("enseignant_grille", args=[self.prof.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("maintenant")).status_code, 403)
        self.assertEqual(self.client.get(reverse("etablissement", args=["lycee-a"])).status_code, 404)

    def test_plus_de_role_enseignant(self):
        from comptes.models import Profil
        # Changé exprès le 13/12/2026 : rôle « Administrateur » ajouté.
        self.assertEqual([r for r, _ in Profil.ROLES], ["admin", "direction", "inspecteur"])
        self.assertFalse(hasattr(Profil, "enseignant"))

    def test_inspection_voit_tous_les_etablissements_meme_nouveaux(self):
        from planning.models import Etablissement
        Etablissement.objects.create(nom="Lycée créé après", code="lycee-apres")
        self.connecter(self.inspecteur)
        rep = self.client.get(reverse("accueil"))
        for nom in ("Lycée A", "Institut B", "Collège C", "Lycée créé après"):
            self.assertContains(rep, nom)
        self.assertEqual(self.client.get(reverse("etablissement", args=["lycee-apres"])).status_code, 200)

    def test_inspection_voit_tous_les_cours_d_un_enseignant(self):
        self.seance(self.c_tle_maths, 1, (8, 0), (10, 0))
        self.seance(self.c_bts, 2, (8, 0), (10, 0))
        self.connecter(self.inspecteur)
        rep = self.client.get(reverse("enseignant_grille", args=[self.prof.pk]))
        self.assertContains(rep, "Tle C")
        self.assertContains(rep, "BTS 1")
        self.assertNotContains(rep, "Occupé (autre établissement)")

    def test_changer_son_mot_de_passe(self):
        self.client.login(username="direction", password=MDP)
        rep = self.client.post(reverse("mot_de_passe"), {"old_password": MDP, "new_password1": "Nouveau-Horaria-77",
                                                          "new_password2": "Nouveau-Horaria-77"})
        self.assertRedirects(rep, reverse("mot_de_passe_fait"))
        self.direction.refresh_from_db()
        self.assertTrue(self.direction.check_password("Nouveau-Horaria-77"))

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


class Directeurs(BaseTest):
    """Chaque établissement est créé avec son directeur ; un même directeur peut en gérer plusieurs."""

    def creer(self, **dir_):
        self.connecter(self.admin)
        donnees = {"nom": "Collège Nouveau", "type": "college", "heure_debut": "07:00", "heure_fin": "17:00",
                   "nb_salles": "2", "groupes": "1", "college-niveaux": ["6e"]}
        donnees.update({f"dir-{k}": v for k, v in dir_.items()})
        return self.client.post(reverse("etablissement_nouveau"), donnees)

    def test_nouveau_directeur_cree_avec_l_etablissement(self):
        from django.contrib.auth import get_user_model
        from planning.models import Etablissement
        rep = self.creer(choix="nouveau", prenoms="Mariam Awa", nom="Koné")
        self.assertEqual(rep.status_code, 200)
        self.assertEqual(rep["Cache-Control"], "no-store")
        compte = get_user_model().objects.get(username="mariam.kone")
        etab = Etablissement.objects.get(nom="Collège Nouveau")
        self.assertEqual((compte.first_name, compte.last_name), ("Mariam Awa", "KONÉ"))
        self.assertEqual(list(compte.profil.etablissements.all()), [etab])
        mdp = rep.context["mdp"]
        self.assertContains(rep, mdp)
        self.assertContains(rep, "mariam.kone")
        self.assertTrue(compte.check_password(mdp))
        self.assertGreaterEqual(len(mdp), 12)
        # Il se connecte et gère seulement son établissement
        self.client.logout()
        self.assertTrue(self.client.login(username="mariam.kone", password=mdp))
        self.assertEqual(self.client.get(reverse("classe_nouvelle", args=[etab.code])).status_code, 200)
        self.assertEqual(self.client.get(reverse("etablissement", args=["lycee-a"])).status_code, 404)
        # Le mot de passe n'est plus jamais affiché
        self.connecter(self.admin)
        self.assertNotContains(self.client.get(reverse("etablissement", args=[etab.code])), mdp)

    def test_identifiant_choisi_et_identifiant_deja_pris(self):
        from django.contrib.auth import get_user_model
        from planning.models import Etablissement
        rep = self.creer(choix="nouveau", prenoms="Yao", nom="Serge", identifiant="Direction")
        self.assertContains(rep, "Cet identifiant est déjà pris")
        self.assertFalse(Etablissement.objects.filter(nom="Collège Nouveau").exists())
        self.creer(choix="nouveau", prenoms="Yao", nom="Serge", identifiant="dir.college")
        self.assertTrue(get_user_model().objects.filter(username="dir.college").exists())

    def test_identifiant_fabrique_unique(self):
        from comptes.directeurs import identifiant_libre
        from django.contrib.auth import get_user_model
        get_user_model().objects.create_user("eric.kouame")
        self.assertEqual(identifiant_libre("Éric Konan", "KOUAMÉ"), "eric.kouame2")

    def test_directeur_obligatoire(self):
        from planning.models import Etablissement
        rep = self.creer(choix="nouveau")
        self.assertContains(rep, "Ce champ est obligatoire")
        rep = self.creer(choix="existant")
        self.assertContains(rep, "Choisissez le directeur dans la liste")
        self.assertFalse(Etablissement.objects.filter(nom="Collège Nouveau").exists())

    def test_meme_directeur_pour_plusieurs_etablissements(self):
        from django.contrib.auth import get_user_model
        from planning.models import Etablissement
        avant = get_user_model().objects.count()
        rep = self.creer(choix="existant", existant=self.direction.pk)
        self.assertEqual(get_user_model().objects.count(), avant)
        self.assertIsNone(rep.context["mdp"])
        etab = Etablissement.objects.get(nom="Collège Nouveau")
        self.assertEqual(set(self.direction.profil.etablissements.all()), {self.lycee, etab})
        self.assertTrue(self.direction.check_password(MDP))  # mot de passe inchangé
        self.connecter(self.direction)
        rep = self.client.get(reverse("accueil"))
        self.assertContains(rep, "Lycée A")
        self.assertContains(rep, "Collège Nouveau")

    def test_un_inspecteur_n_est_pas_propose_comme_directeur(self):
        from planning.models import Etablissement
        rep = self.creer(choix="existant", existant=self.inspecteur.pk)
        self.assertContains(rep, "Choisissez le directeur dans la liste")
        self.assertFalse(Etablissement.objects.filter(nom="Collège Nouveau").exists())

    def test_nouveau_mot_de_passe_par_l_administrateur(self):
        self.connecter(self.admin)
        rep = self.client.post(reverse("directeur_mot_de_passe", args=["lycee-a", self.direction.pk]))
        self.direction.refresh_from_db()
        self.assertFalse(self.direction.check_password(MDP))
        self.assertTrue(self.direction.check_password(rep.context["mdp"]))
        # Pas pour un directeur d'un autre établissement, ni en GET, ni par un directeur
        self.assertEqual(self.client.post(reverse("directeur_mot_de_passe", args=["lycee-a", self.direction_b.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("directeur_mot_de_passe", args=["lycee-a", self.direction.pk])).status_code, 405)
        self.connecter(self.direction)
        self.client.post(reverse("directeur_mot_de_passe", args=["lycee-a", self.direction.pk]))
        self.connecter(self.direction_b)
        rep = self.client.post(reverse("directeur_mot_de_passe", args=["lycee-a", self.direction.pk]))
        self.assertNotEqual(rep.status_code, 200)

    def test_ajouter_et_retirer_un_directeur(self):
        self.connecter(self.admin)
        rep = self.client.post(reverse("directeur_ajouter", args=["college-c"]),
                               {"dir-choix": "existant", "dir-existant": self.direction_b.pk})
        self.assertRedirects(rep, reverse("etablissement", args=["college-c"]))
        self.assertTrue(self.direction_b.profil.etablissements.filter(code="college-c").exists())
        self.assertContains(self.client.get(reverse("etablissement", args=["college-c"])), "direction-b")
        self.client.post(reverse("directeur_retirer", args=["college-c", self.direction_b.pk]))
        self.assertEqual(list(self.direction_b.profil.etablissements.all()), [self.bts])
        self.assertTrue(type(self.direction_b).objects.filter(pk=self.direction_b.pk, is_active=True).exists())

    def test_seul_l_administrateur_gere_les_directeurs(self):
        self.connecter(self.direction)
        rep = self.client.get(reverse("directeur_ajouter", args=["lycee-a"]))
        self.assertEqual(rep.status_code, 302)
        self.assertNotContains(self.client.get(reverse("etablissement", args=["lycee-a"])), "Ajouter un directeur")
