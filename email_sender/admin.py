from django.contrib import admin
from .models import EmailSettings, EmailLog
from app.custom_admin import custom_admin_site
import json
from django.utils.html import format_html

class EmailSettingsAdmin(admin.ModelAdmin):
    list_display = ('name', 'from_name', 'email_host', 'email_host_user', 'recipient_address')
    fieldsets = (
        (None, {
            'fields': ('name', 'from_name', 'recipient_address')
        }),
        ('SMTP Server Configuration', {
            'fields': ('email_host', 'email_port', 'email_host_user', 'email_host_password', 'email_use_tls', 'email_use_ssl')
        }),
    )

class EmailLogAdmin(admin.ModelAdmin):
    list_display = ('subject', 'user_display', 'sent_to', 'sent_at', 'status', 'resolution_status')
    list_filter = ('status', 'resolution_status', 'sent_at', 'user__username')
    search_fields = ('subject', 'sent_to', 'user__username', 'summary')
    list_editable = ('resolution_status',)
    date_hierarchy = 'sent_at'
    list_per_page = 25
    
    readonly_fields = ('user_display', 'subject', 'sent_to', 'sent_at', 'status', 'summary_formatted', 'details_formatted', 'error_message')
    
    fieldsets = (
        ('Información General', {
            'fields': ('status', 'resolution_status', 'user_display', 'subject', 'sent_to', 'sent_at')
        }),
        ('Contenido del Email', {
            'fields': ('summary_formatted', 'details_formatted')
        }),
        ('Información de Error (si aplica)', {
            'fields': ('error_message',),
            'classes': ('collapse',)
        }),
    )
    
    def get_queryset(self, request):
        return super().get_queryset(request).select_related('user')

    def user_display(self, obj):
        return obj.user.get_full_name() if obj.user else "N/A"
    user_display.short_description = "Usuario"

    def summary_formatted(self, obj):
        return format_html("<pre>{}</pre>", obj.summary)
    summary_formatted.short_description = "Resumen Generado por IA"

    def details_formatted(self, obj):
        details = obj.details_json
        if isinstance(details, str):
            try:
                details = json.loads(details)
            except json.JSONDecodeError:
                return "JSON inválido"
        
        html = "<ul>"
        for key, value in details.items():
            html += f"<li><b>{key.replace('_', ' ').capitalize()}:</b> {value}</li>"
        html += "</ul>"
        return format_html(html)
    details_formatted.short_description = "Detalles del Requerimiento"

# Registrar los modelos en el sitio de administración personalizado
custom_admin_site.register(EmailSettings, EmailSettingsAdmin)
custom_admin_site.register(EmailLog, EmailLogAdmin)
