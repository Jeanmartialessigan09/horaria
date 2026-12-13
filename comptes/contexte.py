from .acces import est_admin, etablissements_visibles, nom_role, peut_suivre


def horaria(request):
    from planning.models import Apparence  # le nom, le logo et les couleurs de cette installation
    donnees = {"apparence": Apparence.actuelle()}
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return donnees
    admin = est_admin(user)
    donnees.update({
        "mon_role": nom_role(user),
        "je_suis_admin": admin,
        "je_peux_suivre": peut_suivre(user),
        "lecture_seule": not admin and getattr(getattr(user, "profil", None), "role", "") == "inspecteur",
        "mes_etablissements": etablissements_visibles(user),
    })
    return donnees
