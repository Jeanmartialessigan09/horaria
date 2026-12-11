from .acces import etablissements_visibles, nom_role, peut_suivre, profil


def horaria(request):
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {}
    p = profil(user)
    return {
        "mon_role": nom_role(user),
        "je_suis_admin": user.is_superuser,
        "je_suis_enseignant": bool(p and p.role == "enseignant" and not user.is_superuser),
        "mon_enseignant": p.enseignant if p else None,
        "je_peux_suivre": peut_suivre(user),
        "mes_etablissements": etablissements_visibles(user),
    }
