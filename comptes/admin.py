from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.models import Group, User

from .models import Profil


class ProfilInline(admin.StackedInline):
    model = Profil
    can_delete = False
    filter_horizontal = ["etablissements"]
    autocomplete_fields = ["enseignant"]


class CompteAdmin(UserAdmin):
    inlines = [ProfilInline]
    list_display = ["username", "first_name", "last_name", "role", "is_active", "is_superuser"]

    @admin.display(description="Rôle")
    def role(self, obj):
        return "Administrateur" if obj.is_superuser else getattr(getattr(obj, "profil", None), "get_role_display",
                                                                 lambda: "—")()


admin.site.unregister(User)
admin.site.register(User, CompteAdmin)
admin.site.unregister(Group)
