from django.db import models
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError

# Create your models here.

class EmailSettings(models.Model):
    """
    Stores the SMTP settings for sending emails.
    Uses a singleton pattern to ensure only one configuration exists.
    """
    name = models.CharField(max_length=255, default="Default Email Settings")
    from_name = models.CharField("Nombre del Remitente", max_length=100, default="Soporte Chatbot", help_text="El nombre que aparecerá en el campo 'De:' del email (ej: Soporte Mi Empresa).")
    email_host = models.CharField(max_length=1024)
    email_port = models.IntegerField(default=587)
    email_host_user = models.CharField(max_length=255)
    email_host_password = models.CharField(max_length=255, help_text="Warning: Password is stored in plain text.")
    email_use_tls = models.BooleanField(default=True, help_text="Use TLS (Transport Layer Security)")
    email_use_ssl = models.BooleanField(default=False, help_text="Use SSL (Secure Sockets Layer)")
    recipient_address = models.EmailField(help_text="The email address to send messages to.")

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.pk and EmailSettings.objects.exists():
            raise ValidationError('There can be only one EmailSettings instance.')
        return super(EmailSettings, self).save(*args, **kwargs)

    class Meta:
        verbose_name = "Ajustes de Email"
        verbose_name_plural = "Ajustes de Email"


class EmailLog(models.Model):
    """
    Logs every email sent through the system for auditing purposes.
    """
    class ResolutionStatus(models.TextChoices):
        PENDIENTE = 'Pendiente', 'Pendiente'
        EN_SEGUIMIENTO = 'En Seguimiento', 'En Seguimiento'
        RESUELTO = 'Resuelto', 'Resuelto'

    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="Usuario")
    subject = models.CharField("Asunto", max_length=255)
    summary = models.TextField("Resumen Generado por IA")
    details_json = models.JSONField("Detalles del Requerimiento (JSON)")
    sent_to = models.EmailField("Enviado a")
    sent_at = models.DateTimeField("Fecha de Envío", auto_now_add=True)
    status = models.CharField("Estado de Envío", max_length=50, help_text="Indica si el email se envió correctamente (Success/Failed).")
    resolution_status = models.CharField(
        "Estado de Resolución",
        max_length=20,
        choices=ResolutionStatus.choices,
        default=ResolutionStatus.PENDIENTE,
        help_text="Estado del caso para seguimiento del administrador."
    )
    error_message = models.TextField("Mensaje de Error", blank=True, null=True)

    def __str__(self):
        return f"Email to {self.sent_to} at {self.sent_at.strftime('%Y-%m-%d %H:%M')}"

    class Meta:
        verbose_name = "Registro de Email"
        verbose_name_plural = "Registros de Emails"
        ordering = ['-sent_at']
