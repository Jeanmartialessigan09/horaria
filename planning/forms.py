import base64

from django import forms

from .models import (Apparence, Charge, Classe, Enseignant, Etablissement, Matiere, Pointage, Salle,
                     contraste_avec_blanc)

HEURE = forms.TimeInput(attrs={"type": "time", "step": 300}, format="%H:%M")


class EtablissementForm(forms.ModelForm):
    class Meta:
        model = Etablissement
        fields = ["nom", "code", "type", "ville", "heure_debut", "heure_fin", "samedi"]
        widgets = {"heure_debut": HEURE, "heure_fin": HEURE}


class EtablissementRapideForm(forms.ModelForm):
    """Création rapide : l'établissement, plus ce qu'il faut créer avec lui (classes, matières, salles)."""
    code = forms.SlugField(label="Code court", max_length=40, required=False,
                           help_text="Facultatif : laissez vide, il est fabriqué à partir du nom.")
    groupes = forms.IntegerField(label="Classes par niveau", min_value=1, max_value=12, initial=1, required=False,
                                 help_text="Ex. 3 → 6e 1, 6e 2, 6e 3.")
    autres_filieres = forms.CharField(label="Autres séries ou filières", max_length=200, required=False,
                                      help_text="Séparées par des virgules.")
    autres_classes = forms.CharField(label="Autres classes", max_length=500, required=False,
                                     help_text="Noms séparés par des virgules, ex. « Tle E, Prépa concours ».")
    autres_matieres = forms.CharField(label="Autres matières", max_length=500, required=False,
                                      help_text="Séparées par des virgules.")
    nb_salles = forms.IntegerField(label="Nombre de salles", min_value=0, max_value=80, initial=6, required=False)

    class Meta:
        model = Etablissement
        fields = ["nom", "type", "ville", "heure_debut", "heure_fin", "samedi"]
        widgets = {"heure_debut": HEURE, "heure_fin": HEURE, "type": forms.RadioSelect}

    def clean_code(self):
        code = self.cleaned_data.get("code")
        if code and Etablissement.objects.filter(code=code).exists():
            raise forms.ValidationError("Ce code est déjà pris : laissez vide ou choisissez-en un autre.")
        return code


class ReglagesEtablissementForm(EtablissementForm):
    """Ce que la direction peut changer elle-même (pas le code, qui sert dans les adresses)."""
    class Meta(EtablissementForm.Meta):
        fields = ["nom", "type", "ville", "heure_debut", "heure_fin", "samedi"]


class DansEtablissement(forms.ModelForm):
    """Formulaire d'un objet rattaché à un établissement, avec contrôle du nom en double dans cet établissement."""

    def __init__(self, *args, etablissement, **kwargs):
        super().__init__(*args, **kwargs)
        self.etablissement = etablissement
        self.instance.etablissement = etablissement

    def clean_nom(self):
        nom = self.cleaned_data["nom"].strip()
        doublon = type(self.instance).objects.filter(etablissement=self.etablissement, nom__iexact=nom)
        if doublon.exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Ce nom existe déjà dans l'établissement.")
        return nom


class ClasseForm(DansEtablissement):
    class Meta:
        model = Classe
        fields = ["nom", "niveau", "filiere", "effectif"]


class MatiereForm(DansEtablissement):
    class Meta:
        model = Matiere
        fields = ["nom", "couleur"]


class SalleForm(DansEtablissement):
    class Meta:
        model = Salle
        fields = ["nom", "capacite"]


class EnseignantForm(forms.ModelForm):
    class Meta:
        model = Enseignant
        fields = ["matricule", "nom", "prenoms", "telephone", "email"]
        help_texts = {"matricule": "Si l'enseignant existe déjà dans un autre établissement, utilisez plutôt « Rattacher »."}

    def clean_matricule(self):
        m = self.cleaned_data["matricule"].strip().upper()
        if Enseignant.objects.filter(matricule=m).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Ce matricule existe déjà : rattachez cet enseignant au lieu de le recréer.")
        return m


class RattacherForm(forms.Form):
    matricule = forms.CharField(max_length=20, help_text="Matricule d'un enseignant déjà enregistré dans Horaria.")

    def clean_matricule(self):
        m = self.cleaned_data["matricule"].strip().upper()
        try:
            self.enseignant = Enseignant.objects.get(matricule=m)
        except Enseignant.DoesNotExist:
            raise forms.ValidationError("Aucun enseignant avec ce matricule. Créez-le avec « Nouvel enseignant ».")
        return m


class ChargeForm(forms.ModelForm):
    class Meta:
        model = Charge
        fields = ["classe", "matiere", "enseignant", "heures_hebdo"]

    def __init__(self, *args, etablissement, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["classe"].queryset = etablissement.classes.all()
        self.fields["matiere"].queryset = etablissement.matieres.all()
        self.fields["enseignant"].queryset = etablissement.enseignants.all()


class CoursForm(forms.Form):
    """Un cours de la semaine : qui, avec quelle classe, quelle matière, quand et où. Rien d'autre à saisir avant."""
    enseignant = forms.ModelChoiceField(queryset=Enseignant.objects.none(), label="Enseignant")
    classe = forms.ModelChoiceField(queryset=Classe.objects.none(), label="Classe")
    matiere = forms.ModelChoiceField(queryset=Matiere.objects.none(), label="Matière")
    jour = forms.TypedChoiceField(coerce=int, label="Jour")
    debut = forms.TimeField(label="Début", widget=HEURE)
    fin = forms.TimeField(label="Fin", widget=HEURE)
    salle = forms.ModelChoiceField(queryset=Salle.objects.none(), required=False, label="Salle",
                                   empty_label="— Pas de salle précise —")

    def __init__(self, *args, etablissement, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["enseignant"].queryset = etablissement.enseignants.all()
        self.fields["classe"].queryset = etablissement.classes.all()
        self.fields["matiere"].queryset = etablissement.matieres.all()
        self.fields["jour"].choices = etablissement.jours
        self.fields["salle"].queryset = etablissement.salles.all()
        for nom in ("enseignant", "classe", "matiere"):
            self.fields[nom].empty_label = "— Choisir —"


class PointageForm(forms.Form):
    statut = forms.ChoiceField(choices=Pointage.STATUTS)
    motif = forms.CharField(max_length=200, required=False)


LOGO_MAX = 300 * 1024
SIGNATURES_IMAGES = [(b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg")]


def type_image(debut):
    """Type d'une image d'après ses premiers octets (pas d'après son nom) : PNG, JPEG ou WebP, sinon None."""
    for signature, mime in SIGNATURES_IMAGES:
        if debut.startswith(signature):
            return mime
    if debut[:4] == b"RIFF" and debut[8:12] == b"WEBP":
        return "image/webp"
    return None


class ApparenceForm(forms.ModelForm):
    fichier_logo = forms.FileField(label="Logo", required=False,
                                   help_text="PNG, JPEG ou WebP, 300 Ko au plus. De préférence sur fond blanc ou transparent.")
    retirer_logo = forms.BooleanField(label="Retirer le logo actuel", required=False)

    class Meta:
        model = Apparence
        fields = ["nom", "sous_titre", "couleur"]
        widgets = {"couleur": forms.TextInput(attrs={"type": "color"})}

    def clean_couleur(self):
        couleur = self.cleaned_data["couleur"].upper()
        if contraste_avec_blanc(couleur) < 4.5:
            raise forms.ValidationError("Cette couleur est trop claire : le texte blanc des boutons ne se lirait pas. "
                                        "Choisissez une couleur plus foncée.")
        return couleur

    def clean_fichier_logo(self):
        f = self.cleaned_data.get("fichier_logo")
        if not f:
            return None
        if f.size > LOGO_MAX:
            raise forms.ValidationError("Image trop lourde : 300 Ko au plus.")
        contenu = f.read(LOGO_MAX + 1)
        mime = type_image(contenu[:16])
        if not mime:
            raise forms.ValidationError("Format non accepté : PNG, JPEG ou WebP seulement.")
        return f"data:{mime};base64,{base64.b64encode(contenu).decode('ascii')}"

    def save(self, commit=True):
        obj = super().save(commit=False)
        if self.cleaned_data.get("fichier_logo"):
            obj.logo = self.cleaned_data["fichier_logo"]
        elif self.cleaned_data.get("retirer_logo"):
            obj.logo = ""
        if commit:
            obj.save()
        return obj
