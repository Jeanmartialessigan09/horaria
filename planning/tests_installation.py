"""Tests du 13/12/2026 : rôle Administrateur, page « Accès », apparence (nom, logo, couleur), explication des colonnes
du suivi et chargement de la structure d'un client depuis un fichier JSON."""
import json
import tempfile
from io import StringIO
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.urls import reverse

from comptes.acces import est_admin, peut_gerer
from comptes.models import Profil

from .models import Apparence, Charge, Classe, Enseignant, Etablissement, Matiere, Seance
from .outils_tests import MDP, BaseTest

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


class RoleAdministrateur(BaseTest):
    def setUp(self):
        self.chef = self.compte("chef", Profil.ADMIN, [])

    def test_l_administrateur_gere_tout(self):
        self.assertTrue(est_admin(self.chef))
        self.assertTrue(peut_gerer(self.chef, self.autre))
        self.connecter(self.chef)
        self.assertEqual(self.client.get(reverse("etablissement_nouveau")).status_code, 200)
        rep = self.client.get(reverse("accueil"))
        self.assertEqual(len(rep.context["cartes"]), 3)
        self.assertContains(rep, "Administrateur")
        self.assertContains(rep, 'href="/acces/"')
        self.assertEqual(self.client.get(reverse("reglages", args=["college-c"])).status_code, 200)

    def test_un_administrateur_coupe_n_a_plus_aucun_droit(self):
        self.chef.is_active = False
        self.chef.save()
        self.assertFalse(est_admin(self.chef))
        self.assertFalse(self.client.login(username="chef", password=MDP))

    def test_les_autres_roles_n_ont_pas_les_pages_de_l_administrateur(self):
        for compte in (self.direction, self.inspecteur):
            self.connecter(compte)
            for nom in ("acces", "acces_ajouter", "apparence", "etablissement_nouveau"):
                self.assertEqual(self.client.get(reverse(nom)).status_code, 302, (compte, nom))
            self.assertNotContains(self.client.get(reverse("accueil")), 'href="/acces/"')


class PageAcces(BaseTest):
    def setUp(self):
        self.chef = self.compte("chef", Profil.ADMIN, [])
        self.connecter(self.chef)

    def ajouter(self, **donnees):
        base = {"prenoms": "Awa", "nom": "Koné", "identifiant": "", "role": Profil.INSPECTEUR}
        base.update(donnees)
        return self.client.post(reverse("acces_ajouter"), base)

    def test_donner_un_acces_inspection(self):
        rep = self.ajouter()
        compte = get_user_model().objects.get(username="awa.kone")
        self.assertEqual((compte.profil.role, compte.last_name), (Profil.INSPECTEUR, "KONÉ"))
        self.assertEqual(rep["Cache-Control"], "no-store")
        self.assertTrue(compte.check_password(rep.context["mdp"]))
        self.assertContains(rep, rep.context["mdp"])

    def test_donner_un_acces_administrateur(self):
        self.ajouter(role=Profil.ADMIN, identifiant="adjoint")
        self.assertTrue(est_admin(get_user_model().objects.get(username="adjoint")))

    def test_la_direction_doit_avoir_un_etablissement(self):
        rep = self.ajouter(role=Profil.DIRECTION)
        self.assertContains(rep, "Cochez au moins un établissement")
        self.assertFalse(get_user_model().objects.filter(username="awa.kone").exists())
        self.ajouter(role=Profil.DIRECTION, etablissements=[self.bts.pk])
        p = get_user_model().objects.get(username="awa.kone").profil
        self.assertEqual(list(p.etablissements.all()), [self.bts])

    def test_identifiant_deja_pris(self):
        self.assertContains(self.ajouter(identifiant="DIRECTION"), "Cet identifiant est déjà pris.")

    def test_liste_des_acces(self):
        rep = self.client.get(reverse("acces"))
        for nom in ("chef", "direction", "inspecteur", "admin"):
            self.assertContains(rep, f"<code>{nom}</code>")

    def test_nouveau_mot_de_passe(self):
        rep = self.client.post(reverse("acces_mot_de_passe", args=[self.inspecteur.pk]))
        self.inspecteur.refresh_from_db()
        self.assertTrue(self.inspecteur.check_password(rep.context["mdp"]))
        self.assertFalse(self.inspecteur.check_password(MDP))
        rep = self.client.post(reverse("acces_mot_de_passe", args=[self.chef.pk]), follow=True)
        self.assertContains(rep, "utilisez « Mot de passe »")
        self.chef.refresh_from_db()
        self.assertTrue(self.chef.check_password(MDP))

    def test_couper_puis_rendre_l_acces(self):
        self.client.post(reverse("acces_activer", args=[self.direction.pk]))
        self.direction.refresh_from_db()
        self.assertFalse(self.direction.is_active)
        self.assertFalse(self.client.login(username="direction", password=MDP))
        self.connecter(self.chef)
        self.client.post(reverse("acces_activer", args=[self.direction.pk]))
        self.direction.refresh_from_db()
        self.assertTrue(self.direction.is_active)

    def test_on_ne_coupe_ni_soi_meme_ni_le_dernier_administrateur(self):
        self.client.post(reverse("acces_activer", args=[self.chef.pk]))
        self.chef.refresh_from_db()
        self.assertTrue(self.chef.is_active)
        self.client.post(reverse("acces_activer", args=[self.admin.pk]))  # il reste « chef » : autorisé
        self.admin.refresh_from_db()
        self.assertFalse(self.admin.is_active)
        autre_chef = self.compte("chef2", Profil.ADMIN, [])
        self.connecter(autre_chef)
        self.client.post(reverse("acces_activer", args=[self.chef.pk]))  # il reste « chef2 » : autorisé
        self.chef.refresh_from_db()
        self.assertFalse(self.chef.is_active)
        get_user_model().objects.filter(pk=self.admin.pk).update(is_active=True)
        self.connecter(self.admin)
        rep = self.client.post(reverse("acces_activer", args=[autre_chef.pk]), follow=True)
        self.assertNotContains(rep, "dernier administrateur")  # le superutilisateur compte aussi
        get_user_model().objects.filter(pk=autre_chef.pk).update(is_active=True)
        self.admin.is_active = False
        self.admin.save()
        self.connecter(autre_chef)
        rep = self.client.post(reverse("acces_activer", args=[autre_chef.pk]), follow=True)
        self.assertContains(rep, "Vous ne pouvez pas couper votre propre accès.")


class ApparenceDeLInstallation(BaseTest):
    def setUp(self):
        self.connecter(self.admin)

    def envoyer(self, **donnees):
        base = {"nom": "Institut Exemple", "sous_titre": "Deux campus", "couleur": "#0A6B4F"}
        base.update(donnees)
        return self.client.post(reverse("apparence"), base)

    def test_reglages_d_origine(self):
        a = Apparence.actuelle()
        self.assertEqual((a.nom, a.couleur, a.logo, a.est_personnalisee), ("Horaria", "#0F766E", "", False))
        self.assertFalse(Apparence.objects.exists())  # lire ne crée rien
        self.client.logout()
        self.assertNotContains(self.client.get(reverse("connexion")), "Logiciel Horaria")

    def test_nom_couleur_et_logo_partout(self):
        self.envoyer(fichier_logo=SimpleUploadedFile("logo.png", PNG, "image/png"))
        a = Apparence.actuelle()
        self.assertTrue(a.logo.startswith("data:image/png;base64,"))
        rep = self.client.get(reverse("accueil"))
        self.assertContains(rep, "Institut Exemple")
        self.assertContains(rep, "--brand:#0A6B4F")
        self.assertContains(rep, 'src="data:image/png;base64,')
        self.client.logout()
        rep = self.client.get(reverse("connexion"))
        self.assertContains(rep, "<title>Connexion · Institut Exemple</title>", html=False)
        self.assertContains(rep, "Logiciel Horaria")

    def test_couleur_trop_claire_refusee(self):
        rep = self.envoyer(couleur="#FFE066")
        self.assertContains(rep, "trop claire")
        self.assertFalse(Apparence.objects.exists())

    def test_faux_logo_refuse(self):
        rep = self.envoyer(fichier_logo=SimpleUploadedFile("logo.png", b"<svg onload=alert(1)>", "image/png"))
        self.assertContains(rep, "PNG, JPEG ou WebP seulement")
        rep = self.envoyer(fichier_logo=SimpleUploadedFile("gros.png", PNG + b"0" * 310_000, "image/png"))
        self.assertContains(rep, "300 Ko au plus")
        self.assertFalse(Apparence.objects.exists())

    def test_retirer_le_logo(self):
        self.envoyer(fichier_logo=SimpleUploadedFile("logo.png", PNG, "image/png"))
        self.envoyer(retirer_logo="on")
        self.assertEqual(Apparence.actuelle().logo, "")


class ExplicationsDuSuivi(BaseTest):
    def test_chaque_colonne_est_expliquee(self):
        self.connecter(self.inspecteur)
        rep = self.client.get(reverse("suivi", args=["lycee-a"]))
        self.assertContains(rep, "Que veulent dire ces colonnes ?")
        for mot in ("volume horaire du programme", "il manque des cours", "personne n'a fait l'appel"):
            self.assertContains(rep, mot)
        self.assertContains(rep, "<abbr title=", count=7)


STRUCTURE = {
    "apparence": {"nom": "École Test", "sous_titre": "Démo", "couleur": "#0A6B4F", "logo": "logo.png"},
    "administrateur": {"prenoms": "Inspection", "nom": "Test", "identifiant": "inspection"},
    "domaines": {"info": {"Algorithmique": 4, "Anglais": 2, "Mathématiques": 3},
                 "droit": {"Droit civil": 4, "Anglais": 2}},
    "etablissements": [
        {"nom": "Grande École", "code": "ge", "samedi": True, "salles": ["S1", "S2", "Labo"],
         "salles_par_matiere": {"Algorithmique": "Labo"},
         "classes": [{"nom": "BTS IDA 1", "niveau": "BTS 1", "filiere": "IDA", "domaine": "info"},
                     {"nom": "BTS IDA 2", "niveau": "BTS 2", "filiere": "IDA", "domaine": "info"}]},
        {"nom": "Université", "code": "u", "heure_debut": "08:00", "heure_fin": "17:00", "salles": ["Amphi"],
         "classes": [{"nom": "Licence Droit", "domaine": "droit"}]},
    ],
}


class ChargerStructure(TestCase):
    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.addCleanup(self.dossier.cleanup)
        self.chemin = Path(self.dossier.name) / "client.json"
        (Path(self.dossier.name) / "logo.png").write_bytes(PNG)

    def charger(self, structure=STRUCTURE, *options):
        self.chemin.write_text(json.dumps(structure), encoding="utf-8")
        sortie = StringIO()
        call_command("charger_structure", str(self.chemin), *options, stdout=sortie)
        return sortie.getvalue()

    def test_structure_seule(self):
        sortie = self.charger()
        self.assertEqual(list(Etablissement.objects.values_list("code", flat=True)), ["ge", "u"])
        self.assertEqual(Classe.objects.filter(etablissement__code="ge").count(), 2)
        self.assertEqual(sorted(Matiere.objects.filter(etablissement__code="ge").values_list("nom", flat=True)),
                         ["Algorithmique", "Anglais", "Mathématiques"])
        self.assertFalse(Enseignant.objects.exists())
        compte = get_user_model().objects.get(username="inspection")
        self.assertEqual(compte.profil.role, Profil.ADMIN)
        a = Apparence.actuelle()
        self.assertEqual((a.nom, a.couleur), ("École Test", "#0A6B4F"))
        self.assertTrue(a.logo.startswith("data:image/png;base64,"))
        acces = (Path(self.dossier.name) / "ACCES.txt").read_text(encoding="utf-8")
        mdp = acces.split("Mot de passe provisoire : ")[1].split("\n")[0]
        self.assertTrue(compte.check_password(mdp))
        self.assertNotIn(mdp, sortie)  # jamais affiché

    def test_exemple_sans_aucun_conflit(self):
        self.charger(STRUCTURE, "--exemple")
        for c in Charge.objects.all():
            self.assertEqual(c.minutes_planifiees, c.minutes_dues, c)
        seances = list(Seance.objects.select_related("charge"))
        vus = set()
        for s in seances:  # un enseignant n'est jamais à deux endroits à la fois
            for autre in vus:
                if autre.charge.enseignant_id == s.charge.enseignant_id and autre.jour == s.jour:
                    self.assertFalse(autre.debut < s.fin and s.debut < autre.fin, (s, autre))
            vus.add(s)
        self.assertTrue(all(s.salle.nom == "Labo" for s in seances if s.charge.matiere.nom == "Algorithmique"))
        prof_anglais = Enseignant.objects.filter(charges__matiere__nom="Anglais").distinct()
        self.assertEqual(prof_anglais.count(), 1)  # le même enseignant d'anglais dans les deux établissements
        self.assertEqual(prof_anglais[0].etablissements.count(), 2)

    def test_base_non_vide_refusee(self):
        Etablissement.objects.create(nom="Déjà là", code="deja")
        with self.assertRaisesMessage(CommandError, "base vide"):
            self.charger()

    def test_domaine_inconnu_refuse(self):
        mauvais = json.loads(json.dumps(STRUCTURE))
        mauvais["etablissements"][1]["classes"][0]["domaine"] = "medecine"
        with self.assertRaisesMessage(CommandError, "domaine « medecine » inconnu"):
            self.charger(mauvais)
        self.assertFalse(Etablissement.objects.exists())  # tout ou rien
