from django.db import models
from django.utils import timezone
from django.core.validators import MinValueValidator, MaxValueValidator
from django.core.exceptions import ValidationError
import json
from django.contrib.auth.models import User
from django.db.models.signals import post_save, post_delete
from django.dispatch import receiver
from django.core.cache import cache

def validate_json(value):
    try:
        json.loads(value)
    except json.JSONDecodeError:
        raise ValidationError('Debe ser un JSON válido')

class OpenAIConfig(models.Model):
    """
    Configuración para el modelo OpenAI
    """
    name = models.CharField(
        'Nombre del asistente',
        max_length=100,
        default='Asistente',
        help_text='Nombre que se mostrará como identidad del asistente'
    )
    
    personality = models.TextField(
        'Personalidad',
        default='Eres un asistente útil, amable y profesional.',
        help_text='Describe la personalidad y comportamiento del asistente'
    )
    
    system_prompt = models.TextField(
        'Instrucciones del sistema',
        default='Eres un asistente de IA llamado {name}. {personality}',
        help_text='Instrucciones generales para el modelo. Usa {name} y {personality} como variables.'
    )
    
    # --- Parámetros Básicos ---
    MODEL_CHOICES = [
        ('gpt-3.5-turbo', 'GPT-3.5 Turbo (Rápido y económico)'),
        ('gpt-3.5-turbo-16k', 'GPT-3.5 Turbo 16K (Más contexto)'),
        ('gpt-4', 'GPT-4 (Más inteligente)'),
        ('gpt-4-turbo', 'GPT-4 Turbo (Rápido y poderoso)'),
        ('gpt-4-turbo-preview', 'GPT-4 Turbo Preview (Últimas features)'),
        ('gpt-4o', 'GPT-4o (Optimizado)'),
        ('gpt-4o-mini', 'GPT-4o Mini (Económico y rápido)'),
        ('o1-preview', 'O1 Preview (Razonamiento avanzado)'),
        ('o1-mini', 'O1 Mini (Razonamiento rápido)'),
        ('gpt-5', 'GPT-5 (Próxima generación)'),
        ('gpt-5-turbo', 'GPT-5 Turbo (Rápido y potente)'),
        ('gpt-5o', 'GPT-5o (Optimizado)'),
    ]
    
    model = models.CharField(
        'Modelo de IA',
        max_length=50,
        choices=MODEL_CHOICES,
        default='gpt-3.5-turbo',
        help_text='Modelo de OpenAI a utilizar. GPT-4 es más inteligente pero más caro.'
    )
    
    temperature = models.FloatField(
        'Temperatura',
        default=0.7,
        validators=[MinValueValidator(0.0), MaxValueValidator(2.0)],
        help_text='Controla la aleatoriedad de las respuestas (0.0 = determinista, 2.0 = muy creativo)'
    )
    
    max_tokens = models.PositiveIntegerField(
        'Máximo de tokens',
        default=2000,
        help_text='Número máximo de tokens a generar en la respuesta'
    )
    
    top_p = models.FloatField(
        'Top P (Nucleus Sampling)',
        default=1.0,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
        help_text='Controla diversidad vía nucleus sampling. 1.0 = sin filtrado, 0.1 = muy conservador'
    )
    
    frequency_penalty = models.FloatField(
        'Penalización de Frecuencia',
        default=0.0,
        validators=[MinValueValidator(-2.0), MaxValueValidator(2.0)],
        help_text='Penaliza tokens repetidos. Positivo = menos repetición, negativo = más repetición'
    )
    
    presence_penalty = models.FloatField(
        'Penalización de Presencia',
        default=0.0,
        validators=[MinValueValidator(-2.0), MaxValueValidator(2.0)],
        help_text='Penaliza temas ya mencionados. Positivo = más variedad, negativo = más enfoque'
    )
    
    # --- Personalización de Comportamiento ---
    RESPONSE_STYLE_CHOICES = [
        ('formal', 'Formal'),
        ('casual', 'Casual'),
        ('technical', 'Técnico'),
        ('friendly', 'Amigable'),
        ('professional', 'Profesional'),
    ]
    
    response_style = models.CharField(
        'Estilo de Respuesta',
        max_length=20,
        choices=RESPONSE_STYLE_CHOICES,
        default='friendly',
        help_text='Estilo general de las respuestas del asistente'
    )
    
    humor_level = models.PositiveSmallIntegerField(
        'Nivel de Humor',
        default=0,
        validators=[MaxValueValidator(10)],
        help_text='Nivel de humor en las respuestas (0 = sin humor, 10 = muy humorístico)'
    )
    
    detail_level = models.PositiveSmallIntegerField(
        'Nivel de Detalle',
        default=5,
        validators=[MinValueValidator(1), MaxValueValidator(10)],
        help_text='Nivel de detalle en las respuestas (1 = conciso, 10 = muy detallado)'
    )
    
    # --- Internacionalización ---
    LANGUAGE_CHOICES = [
        ('es', 'Español'),
        ('en', 'English'),
        ('pt', 'Português'),
        ('fr', 'Français'),
        ('de', 'Deutsch'),
    ]
    
    language = models.CharField(
        'Idioma',
        max_length=5,
        choices=LANGUAGE_CHOICES,
        default='es',
        help_text='Idioma principal para las respuestas'
    )
    
    time_zone = models.CharField(
        'Zona Horaria',
        max_length=50,
        default='America/Santiago',
        help_text='Zona horaria para referencias de tiempo (ej: America/Santiago)'
    )
    
    date_format = models.CharField(
        'Formato de Fecha',
        max_length=20,
        default='%d/%m/%Y',
        help_text='Formato de fecha (usar códigos de formato strftime)'
    )
    
    time_format = models.CharField(
        'Formato de Hora',
        max_length=20,
        default='%H:%M',
        help_text='Formato de hora (usar códigos de formato strftime)'
    )
    
    # --- Seguridad y Filtros ---
    content_filter_level = models.PositiveSmallIntegerField(
        'Nivel de Filtro de Contenido',
        default=5,
        validators=[MinValueValidator(1), MaxValueValidator(10)],
        help_text='Nivel de filtrado de contenido (1 = mínimo, 10 = máximo)'
    )
    
    safe_mode = models.BooleanField(
        'Modo Seguro',
        default=True,
        help_text='Activa el filtrado de contenido inapropiado'
    )
    
    forbidden_topics = models.TextField(
        'Temas Prohibidos',
        blank=True,
        help_text='Lista de temas que el asistente debe evitar (uno por línea)'
    )
    
    # --- Integración con Conocimiento ---
    knowledge_base = models.TextField(
        'Base de Conocimiento',
        blank=True,
        help_text='Información de referencia en formato JSON (preguntas y respuestas frecuentes)'
    )
    
    reference_urls = models.TextField(
        'URLs de Referencia',
        blank=True,
        help_text='URLs de referencia (una por línea) que el asistente puede consultar'
    )
    
    email_instructions = models.TextField(
        'Instrucciones para Envío de Email',
        blank=True,
        help_text='Instrucciones para la IA sobre cuándo debe enviar un email. Describe el escenario y el formato a usar. Por ejemplo: "Si el usuario parece necesitar ayuda de un humano, ofrece enviar un email. Para hacerlo, responde con el formato [SEND_EMAIL: \'resumen del problema del usuario\']".'
    )
    
    # --- Personalización Avanzada ---
    training_examples = models.TextField(
        'Ejemplos de Entrenamiento',
        blank=True,
        help_text='Ejemplos de conversación en formato JSON para guiar las respuestas',
        validators=[validate_json]
    )
    
    # --- Estado ---
    is_active = models.BooleanField(
        'Configuración activa',
        default=True,
        help_text='Indica si esta es la configuración activa que se usará'
    )
    
    created_at = models.DateTimeField('Fecha de creación', auto_now_add=True)
    updated_at = models.DateTimeField('Última actualización', auto_now=True)
    
    faqs_asociadas = models.ManyToManyField(
        'FAQ',
        verbose_name='Preguntas Frecuentes Asociadas',
        blank=True,
        related_name='configuraciones_openai',
        help_text='Selecciona las FAQs específicas para esta configuración del asistente.'
    )
    
    def save(self, *args, **kwargs):
        # Si esta configuración se marca como activa, desactivar todas las demás
        if self.is_active:
            OpenAIConfig.objects.filter(is_active=True).exclude(pk=self.pk).update(is_active=False)
        super().save(*args, **kwargs)
    
    def __str__(self):
        return f"Configuración de {self.name} ({'Activa' if self.is_active else 'Inactiva'})"
    
    class Meta:
        verbose_name = 'Ajuste de personalidad (OpenAI)'
        verbose_name_plural = 'Ajustes de personalidad (OpenAI)'
        ordering = ['-is_active', '-updated_at']

@receiver([post_save, post_delete], sender=OpenAIConfig)
def clear_openai_config_cache(sender, instance, **kwargs):
    """Limpia el caché de configuración cuando una instancia se guarda o se borra."""
    cache.delete('active_openai_config')

class FAQ(models.Model):
    """
    Modelo para almacenar preguntas frecuentes que servirán como contexto adicional para OpenAI
    """
    pregunta = models.CharField(
        'Pregunta',
        max_length=255,
        help_text='La pregunta que los usuarios podrían hacer'
    )
    
    respuesta = models.TextField(
        'Respuesta',
        help_text='La respuesta que OpenAI usará como contexto'
    )
    
    categoria = models.CharField(
        'Categoría',
        max_length=100,
        help_text='Categoría para organizar las preguntas (ej: Contacto, Horarios, etc.)'
    )
    
    activa = models.BooleanField(
        'Activa',
        default=True,
        help_text='Indica si esta pregunta debe ser considerada por la IA'
    )
    
    created_at = models.DateTimeField('Fecha de creación', auto_now_add=True)
    updated_at = models.DateTimeField('Última actualización', auto_now=True)
    
    def __str__(self):
        return self.pregunta
    
    class Meta:
        verbose_name = 'Pregunta Frecuente'
        verbose_name_plural = 'Preguntas Frecuentes'
        ordering = ['categoria', 'pregunta']

@receiver([post_save, post_delete], sender=FAQ)
def clear_faq_cache(sender, instance, **kwargs):
    """Limpia el caché de configuración cuando una FAQ se guarda o se borra."""
    cache.delete('active_openai_config')

class Profile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    photo = models.ImageField(upload_to='profile_photos/', null=True, blank=True, verbose_name="Foto de Perfil")
    phone_number = models.CharField(max_length=20, blank=True, verbose_name="Número de Teléfono")

    def __str__(self):
        return f'Perfil de {self.user.username}'

@receiver(post_save, sender=User)
def create_or_update_user_profile(sender, instance, **kwargs):
    Profile.objects.get_or_create(user=instance)

class ChatMessage(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, verbose_name='Usuario')
    message = models.TextField('Mensaje')
    is_user_message = models.BooleanField('Mensaje de Usuario', default=True)
    timestamp = models.DateTimeField('Fecha y Hora', auto_now_add=True)
    feedback = models.BooleanField('Feedback del Usuario', null=True, blank=True, help_text="True para Like, False para Dislike, Null si no hay feedback")
    category = models.CharField('Categoría', max_length=100, blank=True, null=True, help_text="Categoría automática detectada por IA (ej: impresora, mouse, red, etc.)")

    def __str__(self):
        feedback_str = ""
        if self.feedback is True:
            feedback_str = " (Liked)"
        elif self.feedback is False:
            feedback_str = " (Disliked)"
        return f"{self.user.username} - {'Usuario' if self.is_user_message else 'Chatbot'}: {self.message[:30]}...{feedback_str}"

    class Meta:
        verbose_name = 'Mensaje de Chat'
        verbose_name_plural = 'Mensajes de Chat'
        ordering = ['timestamp']


# Constantes compartidas para tipos de archivo
FILE_TYPE_CHOICES = [
    ('pdf', 'PDF'),
    ('docx', 'Word (DOCX)'),
    ('doc', 'Word (DOC)'),
    ('txt', 'Texto'),
    ('xlsx', 'Excel (XLSX)'),
    ('xls', 'Excel (XLS)'),
    ('csv', 'CSV'),
    ('jpg', 'Imagen JPG'),
    ('jpeg', 'Imagen JPEG'),
    ('png', 'Imagen PNG'),
]


class KnowledgeDocument(models.Model):
    """
    Documentos de conocimiento para el chatbot
    Soporta múltiples formatos: PDF, Word, Excel, TXT, imágenes
    """
    
    config = models.ForeignKey(
        OpenAIConfig,
        on_delete=models.CASCADE,
        related_name='knowledge_documents',
        verbose_name='Configuración de IA'
    )
    
    file = models.FileField(
        upload_to='knowledge_documents/',
        verbose_name='Archivo',
        help_text='Documento de conocimiento (PDF, Word, Excel, TXT, Imagen)'
    )
    
    title = models.CharField(
        'Título',
        max_length=200,
        help_text='Nombre descriptivo del documento'
    )
    
    description = models.TextField(
        'Descripción',
        blank=True,
        help_text='Descripción opcional del contenido'
    )
    
    file_type = models.CharField(
        'Tipo de archivo',
        max_length=10,
        choices=FILE_TYPE_CHOICES,
        editable=False
    )
    
    extracted_text = models.TextField(
        'Texto extraído',
        blank=True,
        editable=False,
        help_text='Texto extraído automáticamente del documento'
    )
    
    file_size = models.PositiveIntegerField(
        'Tamaño del archivo',
        default=0,
        editable=False,
        help_text='Tamaño en bytes'
    )
    
    is_active = models.BooleanField(
        'Activo',
        default=True,
        help_text='Si está activo, se usará en las respuestas de la IA'
    )
    
    uploaded_at = models.DateTimeField(
        'Fecha de subida',
        auto_now_add=True
    )
    
    updated_at = models.DateTimeField(
        'Última actualización',
        auto_now=True
    )
    
    processing_status = models.CharField(
        'Estado de procesamiento',
        max_length=20,
        choices=[
            ('pending', 'Pendiente'),
            ('processing', 'Procesando'),
            ('completed', 'Completado'),
            ('error', 'Error'),
        ],
        default='pending',
        editable=False
    )
    
    error_message = models.TextField(
        'Mensaje de error',
        blank=True,
        editable=False
    )
    
    class Meta:
        verbose_name = 'Documento de Conocimiento'
        verbose_name_plural = 'Documentos de Conocimiento'
        ordering = ['-uploaded_at']
    
    def __str__(self):
        return f"{self.title} ({self.get_file_type_display()})"
    
    def save(self, *args, **kwargs):
        # Detectar tipo de archivo por extensión
        if self.file:
            file_name = self.file.name.lower()
            if file_name.endswith('.pdf'):
                self.file_type = 'pdf'
            elif file_name.endswith('.docx'):
                self.file_type = 'docx'
            elif file_name.endswith('.doc'):
                self.file_type = 'doc'
            elif file_name.endswith('.txt'):
                self.file_type = 'txt'
            elif file_name.endswith('.xlsx'):
                self.file_type = 'xlsx'
            elif file_name.endswith('.xls'):
                self.file_type = 'xls'
            elif file_name.endswith('.csv'):
                self.file_type = 'csv'
            elif file_name.endswith(('.jpg', '.jpeg')):
                self.file_type = 'jpeg'
            elif file_name.endswith('.png'):
                self.file_type = 'png'
            
            # Obtener tamaño del archivo
            if hasattr(self.file, 'size'):
                self.file_size = self.file.size
        
        super().save(*args, **kwargs)
    
    def get_file_size_display(self):
        """Retorna el tamaño del archivo en formato legible"""
        size = self.file_size
        if size < 1024:
            return f"{size} bytes"
        elif size < 1024 * 1024:
            return f"{size / 1024:.1f} KB"
        elif size < 1024 * 1024 * 1024:
            return f"{size / (1024 * 1024):.1f} MB"
        else:
            return f"{size / (1024 * 1024 * 1024):.1f} GB"


# Signals para invalidar caché cuando se modifica un documento
@receiver(post_save, sender=KnowledgeDocument)
@receiver(post_delete, sender=KnowledgeDocument)
def invalidate_knowledge_cache(sender, instance, **kwargs):
    """Invalida el caché cuando se modifica un documento de conocimiento"""
    cache.delete('active_openai_config')


class UserDocument(models.Model):
    """
    Modelo para documentos personales de cada usuario
    Estos documentos tienen prioridad sobre los documentos de conocimiento general
    """
    
    PROCESSING_STATUS_CHOICES = [
        ('pending', 'Pendiente'),
        ('processing', 'Procesando'),
        ('completed', 'Completado'),
        ('error', 'Error'),
    ]
    
    user = models.ForeignKey(
        'auth.User',
        on_delete=models.CASCADE,
        related_name='personal_documents',
        verbose_name='Usuario',
        help_text='Usuario propietario del documento'
    )
    
    file = models.FileField(
        'Archivo',
        upload_to='user_documents/%Y/%m/',
        help_text='Documento personal (PDF, Word, Excel, TXT, Imagen)'
    )
    
    title = models.CharField(
        'Título',
        max_length=200,
        help_text='Nombre descriptivo del documento'
    )
    
    description = models.TextField(
        'Descripción',
        blank=True,
        help_text='Descripción opcional del contenido'
    )
    
    file_type = models.CharField(
        'Tipo de archivo',
        max_length=10,
        choices=FILE_TYPE_CHOICES,
        editable=False
    )
    
    extracted_text = models.TextField(
        'Texto extraído',
        blank=True,
        editable=False,
        help_text='Texto extraído automáticamente del documento'
    )
    
    file_size = models.PositiveIntegerField(
        'Tamaño del archivo',
        default=0,
        editable=False,
        help_text='Tamaño en bytes'
    )
    
    is_active = models.BooleanField(
        'Activo',
        default=True,
        help_text='Si está activo, se usará en las respuestas de la IA para este usuario'
    )
    
    uploaded_at = models.DateTimeField(
        'Fecha de subida',
        auto_now_add=True
    )
    
    updated_at = models.DateTimeField(
        'Última actualización',
        auto_now=True
    )
    
    processing_status = models.CharField(
        'Estado del procesamiento',
        max_length=20,
        choices=PROCESSING_STATUS_CHOICES,
        default='pending',
        help_text='Estado del procesamiento del documento'
    )
    
    error_message = models.TextField(
        'Mensaje de error',
        blank=True,
        help_text='Mensaje de error si el procesamiento falló'
    )
    
    class Meta:
        verbose_name = 'Documento Personal'
        verbose_name_plural = 'Documentos Personales'
        ordering = ['-uploaded_at']
        indexes = [
            models.Index(fields=['user', 'is_active']),
        ]
    
    def __str__(self):
        return f"{self.user.username} - {self.title} ({self.get_file_type_display()})"
    
    def save(self, *args, **kwargs):
        # Detectar tipo de archivo por extensión
        if self.file:
            file_name = self.file.name.lower()
            if file_name.endswith('.pdf'):
                self.file_type = 'pdf'
            elif file_name.endswith('.docx'):
                self.file_type = 'docx'
            elif file_name.endswith('.doc'):
                self.file_type = 'doc'
            elif file_name.endswith('.txt'):
                self.file_type = 'txt'
            elif file_name.endswith('.xlsx'):
                self.file_type = 'xlsx'
            elif file_name.endswith('.xls'):
                self.file_type = 'xls'
            elif file_name.endswith('.csv'):
                self.file_type = 'csv'
            elif file_name.endswith(('.jpg', '.jpeg')):
                self.file_type = 'jpeg'
            elif file_name.endswith('.png'):
                self.file_type = 'png'
            
            # Obtener tamaño del archivo
            if hasattr(self.file, 'size'):
                self.file_size = self.file.size
        
        super().save(*args, **kwargs)
    
    def get_file_size_display(self):
        """Retorna el tamaño del archivo en formato legible"""
        size = self.file_size
        if size < 1024:
            return f"{size} bytes"
        elif size < 1024 * 1024:
            return f"{size / 1024:.1f} KB"
        elif size < 1024 * 1024 * 1024:
            return f"{size / (1024 * 1024):.1f} MB"
        else:
            return f"{size / (1024 * 1024 * 1024):.1f} GB"
