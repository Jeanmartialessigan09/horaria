"""Données de base communes aux tests : deux établissements qui partagent un enseignant."""
from datetime import time
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from comptes.models import Profil

from . import services
from .models import Charge, Classe, Enseignant, Etablissement, Matiere, Salle

MDP = "Essai-Horaria-2026!"


class BaseTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.lycee = Etablissement.objects.create(nom="Lycée A", code="lycee-a", heure_debut=time(7), heure_fin=time(18))
        cls.bts = Etablissement.objects.create(nom="Institut B", code="institut-b", heure_debut=time(7), heure_fin=time(18))
        cls.autre = Etablissement.objects.create(nom="Collège C", code="college-c")
        cls.prof = Enseignant.objects.create(matricule="m-1", nom="KOUAMÉ", prenoms="Éric")  # dans A et B
        cls.prof.etablissements.add(cls.lycee, cls.bts)
        cls.prof2 = Enseignant.objects.create(matricule="M-2", nom="KONÉ", prenoms="Mariam")
        cls.prof2.etablissements.add(cls.lycee)
        cls.maths = Matiere.objects.create(etablissement=cls.lycee, nom="Maths")
        cls.pc = Matiere.objects.create(etablissement=cls.lycee, nom="Physique")
        cls.maths_b = Matiere.objects.create(etablissement=cls.bts, nom="Maths")
        cls.tle = Classe.objects.create(etablissement=cls.lycee, nom="Tle C")
        cls.seconde = Classe.objects.create(etablissement=cls.lycee, nom="2nde C")
        cls.bts1 = Classe.objects.create(etablissement=cls.bts, nom="BTS 1")
        cls.s1 = Salle.objects.create(etablissement=cls.lycee, nom="S1")
        cls.s2 = Salle.objects.create(etablissement=cls.lycee, nom="S2")
        cls.c_tle_maths = Charge.objects.create(classe=cls.tle, matiere=cls.maths, enseignant=cls.prof, heures_hebdo=Decimal(4))
        cls.c_tle_pc = Charge.objects.create(classe=cls.tle, matiere=cls.pc, enseignant=cls.prof2, heures_hebdo=Decimal(3))
        cls.c_sec_maths = Charge.objects.create(classe=cls.seconde, matiere=cls.maths, enseignant=cls.prof, heures_hebdo=Decimal(2))
        cls.c_sec_pc = Charge.objects.create(classe=cls.seconde, matiere=cls.pc, enseignant=cls.prof2, heures_hebdo=Decimal(2))
        cls.c_bts = Charge.objects.create(classe=cls.bts1, matiere=cls.maths_b, enseignant=cls.prof, heures_hebdo=Decimal(4))
        User = get_user_model()
        cls.admin = User.objects.create_superuser("admin", password=MDP)
        cls.direction = cls.compte("direction", Profil.DIRECTION, [cls.lycee])
        cls.direction_b = cls.compte("direction-b", Profil.DIRECTION, [cls.bts])
        cls.inspecteur = cls.compte("inspecteur", Profil.INSPECTEUR, [cls.lycee, cls.bts])
        cls.inspecteur_a = cls.compte("inspecteur-a", Profil.INSPECTEUR, [cls.lycee])
        cls.enseignant = cls.compte("enseignant", Profil.ENSEIGNANT, [], enseignant=cls.prof)
        cls.enseignant2 = cls.compte("enseignant2", Profil.ENSEIGNANT, [], enseignant=cls.prof2)

    @staticmethod
    def compte(nom, role, etabs, enseignant=None):
        u = get_user_model().objects.create_user(nom, password=MDP)
        Profil.objects.create(user=u, role=role, enseignant=enseignant).etablissements.add(*etabs)
        return u

    @staticmethod
    def seance(charge, jour=1, debut=(8, 0), fin=(10, 0), salle=None):
        return services.enregistrer_seance(charge, jour, time(*debut), time(*fin), salle)

    def connecter(self, user):
        self.client.force_login(user)
