from django import forms

from .models import Charge, Classe, Enseignant, Etablissement, Matiere, Pointage, Salle

HEURE = forms.TimeInput(attrs={"type": "time", "step": 300}, format="%H:%M")


class EtablissementForm(forms.ModelForm):
    class Meta:
        model = Etablissement
        fields = ["nom", "code", "type", "ville", "heure_debut", "heure_fin", "samedi"]
        widgets = {"heure_debut": HEURE, "heure_fin": HEURE}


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


class SeanceForm(forms.Form):
    charge = forms.ModelChoiceField(queryset=Charge.objects.none(), label="Cours",
                                    help_text="Matière, classe et enseignant (voir « Services »).")
    jour = forms.TypedChoiceField(coerce=int)
    debut = forms.TimeField(label="Début", widget=HEURE)
    fin = forms.TimeField(label="Fin", widget=HEURE)
    salle = forms.ModelChoiceField(queryset=Salle.objects.none(), required=False)

    def __init__(self, *args, etablissement, classe=None, **kwargs):
        super().__init__(*args, **kwargs)
        charges = Charge.objects.filter(classe__etablissement=etablissement).select_related("classe", "matiere", "enseignant")
        if classe:
            charges = charges.filter(classe=classe)
        self.fields["charge"].queryset = charges
        self.fields["charge"].label_from_instance = lambda c: f"{c.classe} · {c.matiere} · {c.enseignant}"
        self.fields["jour"].choices = etablissement.jours
        self.fields["salle"].queryset = etablissement.salles.all()


class PointageForm(forms.Form):
    statut = forms.ChoiceField(choices=Pointage.STATUTS)
    motif = forms.CharField(max_length=200, required=False)
