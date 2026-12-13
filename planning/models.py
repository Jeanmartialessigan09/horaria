import re
from datetime import datetime, timedelta
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models

JOURS = [(1, "Lundi"), (2, "Mardi"), (3, "Mercredi"), (4, "Jeudi"), (5, "Vendredi"), (6, "Samedi")]
NOMS_JOURS = dict(JOURS)

# Couleurs douces pour les matières dans les grilles (fond, texte foncé lisible)
COULEURS = [("bleu", "Bleu"), ("vert", "Vert"), ("orange", "Orange"), ("violet", "Violet"), ("rose", "Rose"),
            ("jaune", "Jaune"), ("cyan", "Cyan"), ("rouge", "Rouge"), ("gris", "Gris"), ("olive", "Olive")]


def minutes(heure):
    return heure.hour * 60 + heure.minute


class Etablissement(models.Model):
    TYPES = [("primaire", "École primaire"), ("college", "Collège"), ("lycee", "Lycée"),
             ("technique", "Lycée technique ou professionnel"), ("superieur", "Grande école, université ou BTS"),
             ("autre", "Autre")]
    nom = models.CharField(max_length=120)
    code = models.SlugField("Code court", max_length=40, unique=True,
                            help_text="Utilisé dans les adresses, par ex. « lycee-cocody ».")
    type = models.CharField(max_length=12, choices=TYPES, default="lycee")
    ville = models.CharField(max_length=80, blank=True)
    heure_debut = models.TimeField("Début des cours", default="07:00")
    heure_fin = models.TimeField("Fin des cours", default="18:00")
    samedi = models.BooleanField("Cours le samedi", default=False)

    class Meta:
        ordering = ["nom"]
        verbose_name = "établissement"

    def __str__(self):
        return self.nom

    def clean(self):
        if self.heure_debut and self.heure_fin and self.heure_fin <= self.heure_debut:
            raise ValidationError("La fin des cours doit être après le début.")

    @property
    def jours(self):
        return JOURS if self.samedi else JOURS[:5]


class Enseignant(models.Model):
    """Un enseignant est partagé entre établissements : il peut enseigner dans plusieurs écoles."""
    matricule = models.CharField(max_length=20, unique=True)
    nom = models.CharField(max_length=60)
    prenoms = models.CharField("Prénoms", max_length=80)
    telephone = models.CharField("Téléphone", max_length=30, blank=True)
    email = models.EmailField(blank=True)
    etablissements = models.ManyToManyField(Etablissement, related_name="enseignants", blank=True)

    class Meta:
        ordering = ["nom", "prenoms"]

    def __str__(self):
        return f"{self.nom} {self.prenoms}"

    def save(self, *args, **kwargs):
        self.matricule = self.matricule.strip().upper()
        super().save(*args, **kwargs)


class Matiere(models.Model):
    etablissement = models.ForeignKey(Etablissement, on_delete=models.CASCADE, related_name="matieres")
    nom = models.CharField(max_length=60)
    couleur = models.CharField(max_length=10, choices=COULEURS, default="bleu")

    class Meta:
        ordering = ["nom"]
        verbose_name = "matière"
        constraints = [models.UniqueConstraint(fields=["etablissement", "nom"], name="matiere_unique")]

    def __str__(self):
        return self.nom


class Classe(models.Model):
    etablissement = models.ForeignKey(Etablissement, on_delete=models.CASCADE, related_name="classes")
    nom = models.CharField(max_length=40, help_text="Par ex. « Tle C2 » ou « BTS Info 1 ».")
    niveau = models.CharField(max_length=40, blank=True)
    filiere = models.CharField("Filière", max_length=60, blank=True)
    effectif = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["niveau", "nom"]
        constraints = [models.UniqueConstraint(fields=["etablissement", "nom"], name="classe_unique")]

    def __str__(self):
        return self.nom


class Salle(models.Model):
    etablissement = models.ForeignKey(Etablissement, on_delete=models.CASCADE, related_name="salles")
    nom = models.CharField(max_length=40)
    capacite = models.PositiveSmallIntegerField("Capacité", null=True, blank=True)

    class Meta:
        ordering = ["nom"]
        constraints = [models.UniqueConstraint(fields=["etablissement", "nom"], name="salle_unique")]

    def __str__(self):
        return self.nom

    @property
    def libelle(self):
        """« salle B1 », mais « Labo SVT » ou « Salle 3 » tels quels."""
        return self.nom if self.nom.lower().startswith(("salle", "labo", "terrain", "amphi", "atelier")) else f"salle {self.nom}"


class Charge(models.Model):
    """Qui enseigne quoi à quelle classe, et combien d'heures par semaine."""
    classe = models.ForeignKey(Classe, on_delete=models.CASCADE, related_name="charges")
    matiere = models.ForeignKey(Matiere, on_delete=models.PROTECT, related_name="charges")
    enseignant = models.ForeignKey(Enseignant, on_delete=models.PROTECT, related_name="charges")
    heures_hebdo = models.DecimalField("Heures par semaine", max_digits=4, decimal_places=1,
                                       validators=[MinValueValidator(Decimal("0.5"))])

    class Meta:
        ordering = ["classe", "matiere"]
        verbose_name = "service d'enseignement"
        constraints = [models.UniqueConstraint(fields=["classe", "matiere", "enseignant"], name="charge_unique")]

    def __str__(self):
        return f"{self.matiere} · {self.classe} · {self.enseignant}"

    @property
    def etablissement(self):
        return self.classe.etablissement

    def clean(self):
        if self.classe_id and self.matiere_id and self.matiere.etablissement_id != self.classe.etablissement_id:
            raise ValidationError("Cette matière appartient à un autre établissement.")
        if self.classe_id and self.enseignant_id and \
                not self.enseignant.etablissements.filter(pk=self.classe.etablissement_id).exists():
            raise ValidationError("Cet enseignant n'est pas rattaché à l'établissement de la classe.")

    @property
    def minutes_dues(self):
        return int(self.heures_hebdo * 60)

    @property
    def minutes_planifiees(self):
        return sum(s.duree for s in self.seances.all())


class Seance(models.Model):
    """Une séance qui revient chaque semaine. Se crée et se modifie par planning.services (contrôle des conflits)."""
    charge = models.ForeignKey(Charge, on_delete=models.CASCADE, related_name="seances")
    jour = models.PositiveSmallIntegerField(choices=JOURS)
    debut = models.TimeField()
    fin = models.TimeField()
    salle = models.ForeignKey(Salle, on_delete=models.PROTECT, null=True, blank=True, related_name="seances")

    class Meta:
        ordering = ["jour", "debut"]
        verbose_name = "séance"
        constraints = [models.CheckConstraint(condition=models.Q(fin__gt=models.F("debut")), name="seance_fin_apres_debut")]

    def __str__(self):
        return f"{self.get_jour_display()} {self.debut:%H:%M}-{self.fin:%H:%M} · {self.charge}"

    @property
    def duree(self):
        """Durée en minutes."""
        return minutes(self.fin) - minutes(self.debut)


class Pointage(models.Model):
    """Ce qui s'est réellement passé pour une séance à une date donnée.
    Les informations sont recopiées : l'historique reste juste même si l'emploi du temps change ensuite."""
    FAIT, ABSENT, ANNULE = "fait", "absent", "annule"
    STATUTS = [(FAIT, "Cours fait"), (ABSENT, "Enseignant absent"), (ANNULE, "Cours annulé")]
    date = models.DateField()
    seance = models.ForeignKey(Seance, on_delete=models.SET_NULL, null=True, blank=True, related_name="pointages")
    etablissement = models.ForeignKey(Etablissement, on_delete=models.CASCADE, related_name="pointages")
    enseignant = models.ForeignKey(Enseignant, on_delete=models.PROTECT, related_name="pointages")
    classe = models.ForeignKey(Classe, on_delete=models.PROTECT, related_name="pointages")
    matiere = models.ForeignKey(Matiere, on_delete=models.PROTECT, related_name="pointages")
    debut = models.TimeField()
    fin = models.TimeField()
    statut = models.CharField(max_length=8, choices=STATUTS)
    motif = models.CharField(max_length=200, blank=True)
    saisi_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    saisi_le = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date", "debut"]
        constraints = [models.UniqueConstraint(fields=["seance", "date"], name="un_pointage_par_seance_et_date",
                                               condition=models.Q(seance__isnull=False))]

    def __str__(self):
        return f"{self.date:%d/%m/%Y} {self.debut:%H:%M} · {self.matiere} · {self.get_statut_display()}"

    @property
    def duree(self):
        return minutes(self.fin) - minutes(self.debut)


def lundi_de(jour):
    return jour - timedelta(days=jour.weekday())


def combiner(jour, heure, tz):
    return datetime.combine(jour, heure, tzinfo=tz)


def _rgb(hexa):
    hexa = hexa.lstrip("#")
    return tuple(int(hexa[i:i + 2], 16) for i in (0, 2, 4))


def melange(hexa, autre, part):
    """Mélange deux couleurs : part = 0 → la première, part = 1 → la seconde."""
    a, b = _rgb(hexa), _rgb(autre)
    return "#" + "".join(f"{round(x + (y - x) * part):02X}" for x, y in zip(a, b))


def contraste_avec_blanc(hexa):
    """Rapport de contraste (WCAG) entre la couleur et du texte blanc : 4,5 ou plus se lit bien."""
    def canal(c):
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (canal(c) for c in _rgb(hexa))
    return 1.05 / (0.2126 * r + 0.7152 * g + 0.0722 * b + 0.05)


class Apparence(models.Model):
    """Nom, logo et couleur de CETTE installation (une seule fiche). Chaque client a sa propre installation :
    rien de propre à un client n'est écrit dans le code."""
    COULEUR_DEFAUT = "#0F766E"
    nom = models.CharField("Nom affiché", max_length=60, default="Horaria",
                           help_text="En haut de chaque page et sur la page de connexion.")
    sous_titre = models.CharField("Sous-titre", max_length=120, blank=True,
                                  help_text="Facultatif, par ex. le nom du groupe scolaire.")
    couleur = models.CharField("Couleur principale", max_length=7, default=COULEUR_DEFAUT,
                               validators=[RegexValidator(r"^#[0-9A-Fa-f]{6}$", "Couleur au format #RRVVBB.")])
    logo = models.TextField(blank=True, editable=False)  # image PNG, JPEG ou WebP vérifiée, en « data: » (≤ 300 Ko)

    class Meta:
        verbose_name = "apparence"

    def __str__(self):
        return self.nom

    @classmethod
    def actuelle(cls):
        """La fiche enregistrée, ou les réglages d'origine (sans rien écrire en base)."""
        return cls.objects.filter(pk=1).first() or cls(pk=1)

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @property
    def est_personnalisee(self):
        return self.nom != "Horaria"

    @property
    def variables_css(self):
        c = self.couleur.upper() if re.fullmatch(r"#[0-9A-Fa-f]{6}", self.couleur or "") else self.COULEUR_DEFAUT
        return (f"--brand:{c};--brand-hover:{melange(c, '#000000', .18)};--brand-dark:{melange(c, '#000000', .55)};"
                f"--brand-light:{melange(c, '#FFFFFF', .9)};--barre-texte:{melange(c, '#FFFFFF', .82)}")
