from django.apps import AppConfig
from django.contrib.auth.apps import AuthConfig


class CustomizationConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'customization'
    verbose_name = 'Personalización y SEO'


class CustomAuthConfig(AuthConfig):
    verbose_name = "Autenticación y Autorización"
