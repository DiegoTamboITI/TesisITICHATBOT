from django.db import models
from django.core.exceptions import ValidationError

# Create your models here.

class Customization(models.Model):
    favicon = models.ImageField(verbose_name="Favicon", upload_to='customization/', blank=True, null=True, help_text="Sube un favicon para la web.")
    logo_light = models.ImageField(verbose_name="Logo (modo claro)", upload_to='customization/', blank=True, null=True, help_text="Logo para el modo claro (fondo claro).")
    logo_dark = models.ImageField(verbose_name="Logo (modo oscuro)", upload_to='customization/', blank=True, null=True, help_text="Logo para el modo oscuro (fondo oscuro).")
    site_description = models.CharField(verbose_name="Descripción del sitio", max_length=255, blank=True, help_text="Descripción corta de la web para mostrar en el navegador.")
    meta_description = models.TextField(verbose_name="Meta descripción (SEO)", blank=True, help_text="Meta descripción para SEO.")
    allow_indexing = models.BooleanField(verbose_name="Permitir indexación de motores de búsqueda", default=True, help_text="Permitir a los motores de búsqueda indexar la web.")
    footer_text = models.CharField(verbose_name="Texto del pie de página", max_length=255, blank=True, help_text="Texto que aparecerá en el footer de la web.")
    login_welcome_text = models.CharField(verbose_name="Texto de bienvenida en login", max_length=100, blank=True, default="Bienvenido", help_text="Texto de bienvenida en la página de login.")
    login_subtitle_text = models.CharField(verbose_name="Subtítulo en login", max_length=255, blank=True, default="Inicia sesión para continuar", help_text="Subtítulo en la página de login.")
    chatbot_header_title = models.CharField(verbose_name="Título en cabecera del chat", max_length=100, blank=True, default="Asistente IA", help_text="Título en la cabecera del chat.")
    chatbot_initial_title = models.CharField(verbose_name="Título inicial en ventana de chat", max_length=100, blank=True, default="Asistente de IA", help_text="Título inicial dentro de la ventana de chat.")
    chatbot_initial_subtitle = models.CharField(verbose_name="Subtítulo inicial en ventana de chat", max_length=255, blank=True, default="Escribe un mensaje para empezar la conversación.", help_text="Subtítulo inicial dentro de la ventana de chat.")
    chatbot_new_chat_button_text = models.CharField(verbose_name="Texto del botón 'Nuevo Chat'", max_length=50, blank=True, default="Nuevo Chat", help_text="Texto del botón para iniciar un nuevo chat.")
    sidebar_title = models.CharField(verbose_name="Título de la barra lateral", max_length=50, blank=True, default="Menú Principal", help_text="Título que aparecerá en la parte superior de la barra lateral.")

    def __str__(self):
        return "Configuración del Sitio"

    def save(self, *args, **kwargs):
        if not self.pk and Customization.objects.exists():
            raise ValidationError('Solo puede existir una instancia de configuración del sitio.')
        return super(Customization, self).save(*args, **kwargs)

    class Meta:
        verbose_name = "Personalización y SEO"
        verbose_name_plural = "Personalización y SEO"
