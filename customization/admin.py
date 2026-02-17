from django.contrib import admin
from .models import Customization
from app.custom_admin import custom_admin_site
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.contrib.admin.models import LogEntry

class CustomizationAdmin(admin.ModelAdmin):
    list_display = ('__str__',)

    def has_add_permission(self, request):
        # Permitir agregar solo si no existen objetos.
        return not Customization.objects.exists()

    def has_delete_permission(self, request, obj=None):
        # No permitir borrar la configuración.
        return False

    def changelist_view(self, request, extra_context=None):
        obj = Customization.objects.first()
        if obj:
            return HttpResponseRedirect(
                reverse(f'{self.admin_site.name}:customization_customization_change', args=(obj.pk,))
            )
        return HttpResponseRedirect(
            reverse(f'{self.admin_site.name}:customization_customization_add')
        )

custom_admin_site.register(Customization, CustomizationAdmin)
