from .acces import etablissements_visibles, nom_role, peut_suivre


def horaria(request):
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {}
    return {
        "mon_role": nom_role(user),
        "je_suis_admin": user.is_superuser,
        "je_peux_suivre": peut_suivre(user),
        "lecture_seule": not user.is_superuser and getattr(getattr(user, "profil", None), "role", "") == "inspecteur",
        "mes_etablissements": etablissements_visibles(user),
    }
