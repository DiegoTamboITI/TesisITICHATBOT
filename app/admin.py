from django.contrib import admin
from django import forms
from django.utils.html import format_html, format_html_join
from django.utils.safestring import mark_safe
from django.urls import reverse, path
from django.contrib import messages
from django.http import HttpResponseRedirect
from django.template.response import TemplateResponse
from django.utils.translation import gettext_lazy as _
from .models import OpenAIConfig, FAQ, ChatMessage, Profile, KnowledgeDocument, UserDocument
import json
from django.contrib.admin.views.main import ChangeList
from django.contrib.auth.models import User
from django.db.models import Count, Q, F, OuterRef, Subquery
from django.core.paginator import Paginator
from django.shortcuts import render, redirect
from .custom_admin import custom_admin_site
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.db import transaction
from django.forms.widgets import PasswordInput
from .metrics_utils import create_metrics_dashboard

# Inline para el Perfil de Usuario
class ProfileInline(admin.StackedInline):
    model = Profile
    can_delete = False
    verbose_name_plural = 'Perfil'
    fk_name = 'user'
    fields = ('photo', 'phone_number',)

class CustomUserCreationForm(forms.ModelForm):
    username = forms.CharField(
        label="Usuario",
        validators=[UnicodeUsernameValidator()],
        help_text="Obligatorio. 150 caracteres o menos. Letras, dígitos y @/./+/-/_ solamente."
    )
    password = forms.CharField(label="Contraseña", widget=PasswordInput)
    password2 = forms.CharField(label="Confirmación de contraseña", widget=PasswordInput)
    phone_number = forms.CharField(max_length=20, required=False, label="Número de Teléfono")
    photo = forms.ImageField(required=False, label="Foto de Perfil")

    class Meta:
        model = User
        fields = ('username', 'first_name', 'last_name', 'email')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['first_name'].required = True
        self.fields['last_name'].required = True

    def clean_password2(self):
        password = self.cleaned_data.get("password")
        password2 = self.cleaned_data.get("password2")
        if password and password2 and password != password2:
            raise forms.ValidationError("Las contraseñas no coinciden.")
        return password2

    @transaction.atomic
    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data["password"])
        if commit:
            user.save()
            profile, created = Profile.objects.get_or_create(user=user)
            profile.phone_number = self.cleaned_data.get('phone_number')
            profile.photo = self.cleaned_data.get('photo')
            profile.save()
        return user

# Definir un nuevo UserAdmin
class CustomUserAdmin(UserAdmin):
    add_form = CustomUserCreationForm
    add_fieldsets = (
        (None, {
            "classes": ("wide",),
            "fields": (
                "username", "first_name", "last_name", "email",
                "phone_number", "photo",
                "password", "password2",
            ),
        }),
    )
    fieldsets = (
        (None, {'fields': ('username', 'password')}),
        ('Información Personal', {'fields': ('first_name', 'last_name', 'email')}),
        ('Permisos', {'fields': ('is_active', 'is_staff', 'is_superuser')}),
        ('📚 Documentos Personales', {
            'fields': ('user_documents_manager',),
            'classes': ('wide',),
            'description': 'Documentos personales del usuario. Estos documentos tienen prioridad sobre los documentos generales del chatbot.'
        }),
    )
    readonly_fields = ('user_documents_manager',)
    inlines = (ProfileInline,)
    list_display = ('username', 'email', 'first_name', 'last_name', 'is_staff')

    def get_inline_instances(self, request, obj=None):
        if not obj:
            return []
        return super().get_inline_instances(request, obj)
    
    def user_documents_manager(self, obj):
        """
        Interfaz AJAX para gestionar documentos personales del usuario
        """
        if not obj or not obj.pk:
            return "Guarda el usuario primero para poder subir documentos."
        
        return format_html('''
            <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
            <div id="user-documents-manager" style="margin-top: 20px;">
                <style>
                    .upload-area {{
                        border: 2px dashed #ccc;
                        border-radius: 8px;
                        padding: 30px;
                        text-align: center;
                        background: #f9f9f9;
                        margin-bottom: 20px;
                        transition: all 0.3s;
                    }}
                    .upload-area:hover {{
                        border-color: #417690;
                        background: #f0f8ff;
                    }}
                    .upload-area.dragover {{
                        border-color: #417690;
                        background: #e3f2fd;
                        transform: scale(1.02);
                    }}
                    .file-input-wrapper {{
                        position: relative;
                        display: inline-block;
                    }}
                    .file-input-label {{
                        background: #417690;
                        color: white;
                        padding: 10px 20px;
                        border-radius: 4px;
                        cursor: pointer;
                        display: inline-block;
                        transition: background 0.3s;
                    }}
                    .file-input-label:hover {{
                        background: #2c5875;
                    }}
                    #user-doc-file-input {{
                        position: absolute;
                        left: -9999px;
                    }}
                    .upload-form {{
                        background: white;
                        padding: 20px;
                        border-radius: 8px;
                        border: 1px solid #ddd;
                        margin-top: 15px;
                        display: none;
                    }}
                    .upload-form.active {{
                        display: block;
                    }}
                    .progress-bar {{
                        width: 100%;
                        height: 30px;
                        background: #f0f0f0;
                        border-radius: 4px;
                        overflow: hidden;
                        margin-top: 10px;
                        display: none;
                    }}
                    .progress-bar.active {{
                        display: block;
                    }}
                    .progress-fill {{
                        height: 100%;
                        background: linear-gradient(90deg, #4CAF50, #8BC34A);
                        width: 0%;
                        transition: width 0.3s;
                        display: flex;
                        align-items: center;
                        justify-content: center;
                        color: white;
                        font-weight: bold;
                    }}
                    .user-documents-list {{
                        margin-top: 30px;
                    }}
                    .user-document-item {{
                        background: white;
                        border: 1px solid #ddd;
                        border-radius: 6px;
                        padding: 15px;
                        margin-bottom: 12px;
                        transition: all 0.3s;
                    }}
                    .user-document-item:hover {{
                        box-shadow: 0 2px 8px rgba(0,0,0,0.1);
                    }}
                    .user-document-item.inactive {{
                        opacity: 0.6;
                        background: #f5f5f5;
                    }}
                </style>
                
                <div class="upload-area" id="user-doc-upload-area">
                    <h3 style="margin-top: 0; color: #417690;">☁️ Subir Documentos Personales</h3>
                    <p style="color: #666; margin: 10px 0;">
                        PDF, Word, Excel, TXT, CSV o Imágenes<br>
                        <small>(máximo 25 MB por archivo)</small>
                    </p>
                    <div class="file-input-wrapper">
                        <label for="user-doc-file-input" class="file-input-label">
                            📁 Seleccionar Archivo
                        </label>
                        <input type="file" id="user-doc-file-input" accept=".pdf,.docx,.doc,.txt,.xlsx,.xls,.csv,.jpg,.jpeg,.png">
                    </div>
                    <p id="user-doc-selected-file" style="margin-top: 15px; color: #417690; font-weight: bold;"></p>
                </div>
                
                <div class="upload-form" id="user-doc-upload-form">
                    <h4 style="margin-top: 0;">Información del Documento</h4>
                    <p style="margin-bottom: 15px;">
                        <label for="user-doc-title"><strong>Título:</strong></label><br>
                        <input type="text" id="user-doc-title" style="width: 100%; padding: 8px; border: 1px solid #ddd; border-radius: 4px; margin-top: 5px;" placeholder="Nombre descriptivo del documento">
                    </p>
                    <p style="margin-bottom: 15px;">
                        <label for="user-doc-description"><strong>Descripción (opcional):</strong></label><br>
                        <textarea id="user-doc-description" rows="3" style="width: 100%; padding: 8px; border: 1px solid #ddd; border-radius: 4px; margin-top: 5px;" placeholder="Breve descripción del contenido"></textarea>
                    </p>
                    <div style="text-align: right;">
                        <button type="button" class="button" onclick="cancelUserDocUpload()" style="background: #999; color: white; padding: 8px 16px; border: none; border-radius: 4px; cursor: pointer; margin-right: 8px;">
                            Cancelar
                        </button>
                        <button type="button" class="button" onclick="uploadUserDocument()" style="background: #417690; color: white; padding: 8px 16px; border: none; border-radius: 4px; cursor: pointer;">
                            📤 Subir Documento
                        </button>
                    </div>
                    <div class="progress-bar" id="user-doc-progress-bar">
                        <div class="progress-fill" id="user-doc-progress-fill">0%</div>
                    </div>
                </div>
                
                <div class="user-documents-list">
                    <h3 style="color: #417690;">
                        📄 Documentos Cargados
                        <span id="user-docs-count" style="background: #417690; color: white; padding: 3px 10px; border-radius: 12px; font-size: 14px; margin-left: 10px;">0</span>
                    </h3>
                    <div id="user-documents-container" style="margin-top: 15px;">
                        <p style="color: #999; text-align: center; padding: 20px;">Cargando documentos...</p>
                    </div>
                </div>
            </div>
            
            <script>
                const userId = {user_id};
                let selectedUserFile = null;
                
                // Cargar documentos al inicio
                document.addEventListener('DOMContentLoaded', function() {{
                    loadUserDocuments();
                }});
                
                // Configurar upload area
                const userUploadArea = document.getElementById('user-doc-upload-area');
                const userFileInput = document.getElementById('user-doc-file-input');
                
                userUploadArea.addEventListener('dragover', (e) => {{
                    e.preventDefault();
                    userUploadArea.classList.add('dragover');
                }});
                
                userUploadArea.addEventListener('dragleave', () => {{
                    userUploadArea.classList.remove('dragover');
                }});
                
                userUploadArea.addEventListener('drop', (e) => {{
                    e.preventDefault();
                    userUploadArea.classList.remove('dragover');
                    const files = e.dataTransfer.files;
                    if (files.length > 0) {{
                        handleUserFileSelect(files[0]);
                    }}
                }});
                
                userFileInput.addEventListener('change', (e) => {{
                    if (e.target.files.length > 0) {{
                        handleUserFileSelect(e.target.files[0]);
                    }}
                }});
                
                function handleUserFileSelect(file) {{
                    selectedUserFile = file;
                    document.getElementById('user-doc-selected-file').textContent = `Archivo seleccionado: ${{file.name}} (${{(file.size / 1024 / 1024).toFixed(2)}} MB)`;
                    document.getElementById('user-doc-upload-form').classList.add('active');
                    
                    // Auto-llenar título con nombre de archivo si está vacío
                    const titleInput = document.getElementById('user-doc-title');
                    if (!titleInput.value) {{
                        titleInput.value = file.name.replace(/\.[^/.]+$/, '');
                    }}
                }}
                
                function cancelUserDocUpload() {{
                    selectedUserFile = null;
                    document.getElementById('user-doc-selected-file').textContent = '';
                    document.getElementById('user-doc-upload-form').classList.remove('active');
                    document.getElementById('user-doc-title').value = '';
                    document.getElementById('user-doc-description').value = '';
                    document.getElementById('user-doc-file-input').value = '';
                }}
                
                function uploadUserDocument() {{
                    if (!selectedUserFile) {{
                        alert('Por favor selecciona un archivo primero');
                        return;
                    }}
                    
                    const title = document.getElementById('user-doc-title').value.trim();
                    if (!title) {{
                        alert('Por favor ingresa un título para el documento');
                        return;
                    }}
                    
                    const description = document.getElementById('user-doc-description').value.trim();
                    
                    const formData = new FormData();
                    formData.append('file', selectedUserFile);
                    formData.append('user_id', userId);
                    formData.append('title', title);
                    formData.append('description', description);
                    
                    // Mostrar barra de progreso
                    const progressBar = document.getElementById('user-doc-progress-bar');
                    const progressFill = document.getElementById('user-doc-progress-fill');
                    progressBar.classList.add('active');
                    progressFill.style.width = '0%';
                    progressFill.textContent = '0%';
                    
                    // Simular progreso
                    let progress = 0;
                    const progressInterval = setInterval(() => {{
                        progress += 5;
                        if (progress <= 90) {{
                            progressFill.style.width = progress + '%';
                            progressFill.textContent = progress + '%';
                        }}
                    }}, 100);
                    
                    fetch('/user-documents/upload/', {{
                        method: 'POST',
                        body: formData,
                        headers: {{
                            'X-CSRFToken': getCookie('csrftoken')
                        }}
                    }})
                    .then(response => response.json())
                    .then(data => {{
                        clearInterval(progressInterval);
                        progressFill.style.width = '100%';
                        progressFill.textContent = '100%';
                        
                        setTimeout(() => {{
                            progressBar.classList.remove('active');
                            if (data.success) {{
                                cancelUserDocUpload();
                                loadUserDocuments();
                                alert('✅ Documento subido correctamente');
                            }} else {{
                                alert('❌ Error: ' + (data.error || 'Error desconocido'));
                            }}
                        }}, 500);
                    }})
                    .catch(error => {{
                        clearInterval(progressInterval);
                        progressBar.classList.remove('active');
                        console.error('Error:', error);
                        alert('❌ Error al subir documento');
                    }});
                }}
                
                function loadUserDocuments() {{
                    fetch(`/user-documents/list/${{userId}}/`)
                        .then(response => response.json())
                        .then(data => {{
                            if (data.success) {{
                                displayUserDocuments(data.documents);
                            }} else {{
                                console.error('Error cargando documentos:', data.error);
                            }}
                        }})
                        .catch(error => {{
                            console.error('Error:', error);
                        }});
                }}
                
                function displayUserDocuments(documents) {{
                    const container = document.getElementById('user-documents-container');
                    const countBadge = document.getElementById('user-docs-count');
                    
                    countBadge.textContent = documents.length;
                    
                    if (documents.length === 0) {{
                        container.innerHTML = '<p style="color: #999; text-align: center; padding: 20px;">No hay documentos cargados aún</p>';
                        return;
                    }}
                    
                    let html = '';
                    documents.forEach(doc => {{
                        const statusColor = doc.processing_status === 'Completado' ? '#4CAF50' : 
                                          doc.processing_status === 'Error' ? '#f44336' : 
                                          doc.processing_status === 'Procesando' ? '#ff9800' : '#999';
                        const activeColor = doc.is_active ? '#4CAF50' : '#999';
                        
                        html += `
                            <div class="user-document-item ${{doc.is_active ? '' : 'inactive'}}" id="user-doc-${{doc.id}}">
                                <div style="display: flex; justify-content: space-between; align-items: flex-start;">
                                    <div style="flex: 1;">
                                        <h4 style="margin: 0 0 8px 0; color: #333;">
                                            <span style="font-size: 18px;">📄</span> ${{doc.title}}
                                        </h4>
                                        <div style="font-size: 13px; color: #666; margin-bottom: 8px;">
                                            <span style="background: ${{statusColor}}; color: white; padding: 2px 8px; border-radius: 3px; margin-right: 8px;">
                                                ${{doc.processing_status}}
                                            </span>
                                            <span style="background: ${{activeColor}}; color: white; padding: 2px 8px; border-radius: 3px; margin-right: 8px;">
                                                ${{doc.is_active ? 'Activo' : 'Inactivo'}}
                                            </span>
                                            <span style="color: #999;">${{doc.file_type}} • ${{doc.file_size}} • ${{doc.uploaded_at}}</span>
                                        </div>
                                        ${{doc.description ? `<p style="margin: 8px 0; color: #666; font-size: 13px;">${{doc.description}}</p>` : ''}}
                                        ${{doc.has_text ? `<div style="margin: 8px 0 0 28px; font-size: 12px; color: #666; background: white; padding: 8px; border-radius: 4px;"><strong>Vista previa:</strong> ${{doc.text_preview}}</div>` : ''}}
                                        ${{doc.error_message ? `<div style="margin: 8px 0 0 28px; font-size: 12px; color: #dc3545; background: #fff5f5; padding: 8px; border-radius: 4px;"><strong>Error:</strong> ${{doc.error_message}}</div>` : ''}}
                                    </div>
                                    <div style="display: flex; gap: 8px; margin-left: 15px;">
                                        <button type="button" onclick="toggleUserDocument(${{doc.id}})" 
                                                class="button" 
                                                style="background: ${{activeColor}}; color: white; padding: 6px 12px; border: none; border-radius: 4px; cursor: pointer; font-size: 12px;"
                                                title="${{doc.is_active ? 'Desactivar' : 'Activar'}}">
                                            <i class="fas fa-${{doc.is_active ? 'eye-slash' : 'eye'}}"></i>
                                        </button>
                                        <a href="/user-documents/download/${{doc.id}}/" 
                                           class="button" 
                                           style="background: #17a2b8; color: white; padding: 6px 12px; border: none; border-radius: 4px; cursor: pointer; font-size: 12px; text-decoration: none; display: inline-block;"
                                           title="Descargar archivo original"
                                           download>
                                            <i class="fas fa-download"></i>
                                        </a>
                                        <button type="button" onclick="deleteUserDocument(${{doc.id}})" 
                                                class="button" 
                                                style="background: #dc3545; color: white; padding: 6px 12px; border: none; border-radius: 4px; cursor: pointer; font-size: 12px;"
                                                title="Eliminar">
                                            <i class="fas fa-trash"></i>
                                        </button>
                                    </div>
                                </div>
                            </div>
                        `;
                    }});
                    
                    container.innerHTML = html;
                }}
                
                function toggleUserDocument(docId) {{
                    if (!confirm('¿Cambiar el estado de este documento?')) return;
                    
                    fetch(`/user-documents/toggle/${{docId}}/`, {{
                        method: 'POST',
                        headers: {{
                            'X-CSRFToken': getCookie('csrftoken')
                        }}
                    }})
                    .then(response => response.json())
                    .then(data => {{
                        if (data.success) {{
                            loadUserDocuments();
                        }} else {{
                            alert('Error: ' + (data.error || 'Error desconocido'));
                        }}
                    }})
                    .catch(error => {{
                        console.error('Error:', error);
                        alert('Error al cambiar estado');
                    }});
                }}
                
                function deleteUserDocument(docId) {{
                    if (!confirm('¿Estás seguro de que quieres eliminar este documento? Esta acción no se puede deshacer.')) return;
                    
                    fetch(`/user-documents/delete/${{docId}}/`, {{
                        method: 'DELETE',
                        headers: {{
                            'X-CSRFToken': getCookie('csrftoken')
                        }}
                    }})
                    .then(response => response.json())
                    .then(data => {{
                        if (data.success) {{
                            loadUserDocuments();
                            alert('✅ Documento eliminado correctamente');
                        }} else {{
                            alert('Error: ' + (data.error || 'Error desconocido'));
                        }}
                    }})
                    .catch(error => {{
                        console.error('Error:', error);
                        alert('Error al eliminar documento');
                    }});
                }}
                
                function getCookie(name) {{
                    let cookieValue = null;
                    if (document.cookie && document.cookie !== '') {{
                        const cookies = document.cookie.split(';');
                        for (let i = 0; i < cookies.length; i++) {{
                            const cookie = cookies[i].trim();
                            if (cookie.substring(0, name.length + 1) === (name + '=')) {{
                                cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
                                break;
                            }}
                        }}
                    }}
                    return cookieValue;
                }}
            </script>
        ''', user_id=obj.pk)
    
    user_documents_manager.short_description = 'Gestión de Documentos'

# Desregistrar el UserAdmin por defecto del sitio personalizado si ya está registrado
try:
    custom_admin_site.unregister(User)
except admin.sites.NotRegistered:
    pass

# Registrar el User con el CustomUserAdmin en el sitio de administración personalizado
custom_admin_site.register(User, CustomUserAdmin)

class OpenAIConfigForm(forms.ModelForm):
    class Meta:
        model = OpenAIConfig
        fields = '__all__'
        widgets = {
            'system_prompt': forms.Textarea(attrs={'rows': 4, 'class': 'vLargeTextField'}),
            'personality': forms.Textarea(attrs={'rows': 3, 'class': 'vLargeTextField'}),
            'forbidden_topics': forms.Textarea(attrs={'rows': 3, 'class': 'vLargeTextField'}),
            'knowledge_base': forms.Textarea(attrs={'rows': 10, 'class': 'vLargeTextField'}),
            'reference_urls': forms.Textarea(attrs={'rows': 3, 'class': 'vLargeTextField'}),
            'training_examples': forms.Textarea(attrs={'rows': 10, 'class': 'vLargeTextField'}),
            'email_instructions': forms.Textarea(attrs={'rows': 4, 'class': 'vLargeTextField'}),
            'faqs_asociadas': forms.CheckboxSelectMultiple,
        }
        help_texts = {
            'temperature': 'Controla la aleatoriedad (0.0 = predecible, 2.0 = creativo)',
            'humor_level': '0 = sin humor, 10 = muy humorístico',
            'detail_level': '1 = conciso, 10 = muy detallado',
            'content_filter_level': '1 = mínimo filtrado, 10 = máximo filtrado',
        }

@admin.register(OpenAIConfig)
class OpenAIConfigAdmin(admin.ModelAdmin):
    form = OpenAIConfigForm
    list_display = ('name', 'is_active_display', 'model', 'response_style', 'language', 'temperature', 'updated_at')
    list_filter = ('is_active', 'model', 'response_style', 'language', 'created_at', 'updated_at')
    search_fields = ('name', 'personality', 'system_prompt', 'knowledge_base')
    readonly_fields = ('created_at', 'updated_at', 'config_preview', 'knowledge_preview', 'knowledge_documents_manager')
    
    fieldsets = (
        ('Identidad', {
            'fields': ('name', 'personality', 'system_prompt')
        }),
        ('🤖 Configuración de OpenAI', {
            'fields': ('model', 'temperature', 'max_tokens', 'top_p', 'frequency_penalty', 'presence_penalty'),
            'description': 'Parámetros técnicos del modelo de IA'
        }),
        ('Comportamiento', {
            'fields': (
                'response_style', 'humor_level', 'detail_level'
            )
        }),
        ('Integración de Email', {
            'fields': ('email_instructions',),
            'classes': ('collapse',)
        }),
        ('Internacionalización', {
            'fields': (
                'language', 'time_zone', 'date_format', 'time_format'
            )
        }),
        ('Seguridad y Filtros', {
            'fields': (
                'safe_mode', 'content_filter_level', 'forbidden_topics'
            ),
            'classes': ('collapse',)
        }),
        ('📚 Documentos de Conocimiento', {
            'fields': ('knowledge_documents_manager',),
            'description': 'Sube documentos (PDF, Word, Excel, imágenes) que la IA consultará para responder preguntas. El texto se extrae automáticamente.'
        }),
        ('Base de Conocimiento (Texto/JSON)', {
            'fields': (
                'knowledge_preview', 'knowledge_base', 'reference_urls', 'faqs_asociadas'
            ),
            'classes': ('collapse',)
        }),
        ('Entrenamiento Avanzado', {
            'fields': ('training_examples',),
            'classes': ('collapse',)
        }),
        ('Estado', {
            'fields': ('is_active', 'created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )
    
    # Campos de solo lectura para vista previa
    def get_readonly_fields(self, request, obj=None):
        # Asegurarse de que los campos de solo lectura incluyan las vistas previas
        return list(super().get_readonly_fields(request, obj)) + ['config_preview', 'knowledge_preview']
    
    def knowledge_preview(self, obj):
        if not obj.knowledge_base:
            return "No hay base de conocimiento configurada"
        try:
            # Intenta formatear el JSON para mostrarlo bonito
            knowledge = json.loads(obj.knowledge_base)
            preview = json.dumps(knowledge, indent=2, ensure_ascii=False)[:500]
            if len(obj.knowledge_base) > 500:
                preview += '...'
            return format_html(
                '<div style="max-height: 200px; overflow-y: auto; background: #f8f9fa; padding: 10px; border: 1px solid #ddd; border-radius: 4px; font-family: monospace; white-space: pre-wrap; word-break: break-all;">'
                f'{preview}'
                '</div>'
            )
        except json.JSONDecodeError:
            return "Formato de conocimiento no válido"
    knowledge_preview.short_description = "Vista previa de la base de conocimiento"

    def is_active_display(self, obj):
        return obj.is_active
    is_active_display.boolean = True
    is_active_display.short_description = 'Activo'

    def config_preview(self, obj):
        if obj.pk:
            # Obtener temas prohibidos formateados
            forbidden_topics = ""
            if obj.forbidden_topics:
                topics = [t.strip() for t in obj.forbidden_topics.split('\n') if t.strip()]
                forbidden_topics = ", ".join(f'"{t}"' for t in topics)
            
            # Obtener URLs de referencia formateadas
            reference_links = ""
            if obj.reference_urls:
                urls = [u.strip() for u in obj.reference_urls.split('\n') if u.strip()]
                reference_links = "<li>" + "</li><li>".join(f'<a href="{u}" target="_blank">{u}</a>' for u in urls) + "</li>"
            
            return format_html(
                """
                <div style='background: #f8f9fa; padding: 15px; border: 1px solid #ddd; border-radius: 4px;'>
                    <h3 style='margin-top: 0;'>Resumen de Configuración</h3>
                    
                    <div style='display: flex; flex-wrap: wrap; gap: 20px;'>
                        <div style='flex: 1; min-width: 300px;'>
                            <h4>Identidad</h4>
                            <p><strong>Nombre:</strong> {name}</p>
                            <p><strong>Idioma:</strong> {language} | <strong>Zona Horaria:</strong> {time_zone}</p>
                            <p><strong>Estilo:</strong> {response_style} | 
                               <strong>Humor:</strong> {humor_level}/10 | 
                               <strong>Detalle:</strong> {detail_level}/10</p>
                        </div>
                        
                        <div style='flex: 1; min-width: 300px;'>
                            <h4>Parámetros Técnicos</h4>
                            <p><strong>Temperatura:</strong> {temperature} | 
                               <strong>Máx. tokens:</strong> {max_tokens}</p>
                            <p><strong>Modo Seguro:</strong> {safe_mode} | 
                               <strong>Filtro:</strong> {content_filter_level}/10</p>
                        </div>
                    </div>
                    
                    <div style='margin-top: 15px;'>
                        <h4>Personalidad</h4>
                        <div style='background: white; padding: 10px; border-radius: 4px;'>{personality}</div>
                    </div>
                    
                    {forbidden_topics_html}
                    {reference_urls_html}
                </div>
                """,
                name=obj.name,
                language=obj.get_language_display(),
                time_zone=obj.time_zone,
                response_style=obj.get_response_style_display(),
                humor_level=obj.humor_level,
                detail_level=obj.detail_level,
                temperature=obj.temperature,
                max_tokens=obj.max_tokens,
                safe_mode='Sí' if obj.safe_mode else 'No',
                content_filter_level=obj.content_filter_level,
                personality=obj.personality,
                forbidden_topics_html=format_html(
                    "<div style='margin-top: 15px;'>"
                    "<h4>Temas Prohibidos</h4>"
                    "<div style='background: white; padding: 10px; border-radius: 4px;'>{}</div>"
                    "</div>", 
                    forbidden_topics or "Ninguno"
                ) if obj.forbidden_topics else "",
                reference_urls_html=format_html(
                    "<div style='margin-top: 15px;'>"
                    "<h4>Referencias</h4>"
                    "<div style='background: white; padding: 10px; border-radius: 4px;'><ul style='margin: 0;'>{}</ul></div>"
                    "</div>", 
                    mark_safe(reference_links) if reference_links else "Ninguna"
                ) if obj.reference_urls else ""
            )
        return "Guarda la configuración para ver una vista previa."
    config_preview.short_description = 'Vista Previa de la Configuración'
    
    def knowledge_documents_manager(self, obj):
        """
        Interfaz personalizada para gestión de documentos de conocimiento
        Con upload AJAX y lista de documentos
        """
        if not obj.pk:
            return mark_safe('<p style="color: #666;">Guarda la configuración primero para poder subir documentos.</p>')
        
        return mark_safe(f'''
            <div id="knowledge-documents-manager" style="background: #f8f9fa; padding: 20px; border-radius: 8px; border: 1px solid #ddd;">
                <!-- Área de upload -->
                <div id="upload-area" style="background: white; padding: 20px; border-radius: 8px; border: 2px dashed #4a90e2; margin-bottom: 20px; text-align: center;">
                    <i class="fas fa-cloud-upload-alt" style="font-size: 48px; color: #4a90e2; margin-bottom: 10px;"></i>
                    <h3 style="margin: 10px 0; color: #333;">Subir Documentos de Conocimiento</h3>
                    <p style="color: #666; margin-bottom: 15px;">PDF, Word, Excel, TXT, CSV o Imágenes (máx. 25 MB)</p>
                    
                    <input type="file" id="document-file-input" 
                           accept=".pdf,.docx,.doc,.txt,.xlsx,.xls,.csv,.jpg,.jpeg,.png"
                           style="display: none;">
                    
                    <button type="button" id="select-file-btn" 
                            class="button" 
                            style="background: #4a90e2; color: white; padding: 10px 20px; border: none; border-radius: 4px; cursor: pointer; font-size: 14px;">
                        <i class="fas fa-folder-open"></i> Seleccionar Archivo
                    </button>
                    
                    <div id="selected-file-info" style="margin-top: 15px; display: none;">
                        <p style="color: #333; margin: 10px 0;">
                            <strong>Archivo seleccionado:</strong> <span id="file-name"></span>
                        </p>
                        <div style="margin: 10px 0;">
                            <input type="text" id="document-title" placeholder="Título del documento" 
                                   style="width: 100%; max-width: 400px; padding: 8px; border: 1px solid #ddd; border-radius: 4px; margin-bottom: 8px;">
                            <textarea id="document-description" placeholder="Descripción opcional" rows="2"
                                   style="width: 100%; max-width: 400px; padding: 8px; border: 1px solid #ddd; border-radius: 4px;"></textarea>
                        </div>
                        <button type="button" id="upload-btn" 
                                class="button" 
                                style="background: #28a745; color: white; padding: 10px 30px; border: none; border-radius: 4px; cursor: pointer; font-size: 14px; margin-right: 10px;">
                            <i class="fas fa-upload"></i> Subir Documento
                        </button>
                        <button type="button" id="cancel-btn" 
                                class="button" 
                                style="background: #6c757d; color: white; padding: 10px 20px; border: none; border-radius: 4px; cursor: pointer; font-size: 14px;">
                            Cancelar
                        </button>
                    </div>
                    
                    <div id="upload-progress" style="margin-top: 15px; display: none;">
                        <div style="background: #e9ecef; border-radius: 10px; height: 30px; position: relative; overflow: hidden;">
                            <div id="progress-bar" style="background: linear-gradient(90deg, #4a90e2, #6ba5e7); height: 100%; width: 0%; transition: width 0.3s ease; display: flex; align-items: center; justify-content: center; color: white; font-weight: bold;">
                                <span id="progress-text">0%</span>
                            </div>
                        </div>
                        <p id="upload-status" style="color: #666; margin-top: 8px; text-align: center;">Subiendo...</p>
                    </div>
                </div>
                
                <!-- Lista de documentos -->
                <div id="documents-list-container">
                    <h3 style="margin: 0 0 15px 0; color: #333; display: flex; align-items: center; justify-content: space-between;">
                        <span><i class="fas fa-file-alt"></i> Documentos Cargados</span>
                        <span id="documents-count" style="background: #4a90e2; color: white; padding: 4px 12px; border-radius: 12px; font-size: 12px;">0</span>
                    </h3>
                    <div id="documents-list" style="background: white; border-radius: 8px; padding: 15px; min-height: 100px;">
                        <div style="text-align: center; padding: 30px; color: #999;">
                            <i class="fas fa-folder-open" style="font-size: 48px; margin-bottom: 10px; opacity: 0.3;"></i>
                            <p>No hay documentos cargados aún</p>
                        </div>
                    </div>
                </div>
            </div>
            
            <script>
            (function() {{
                const configId = {obj.pk};
                const csrfToken = document.querySelector('[name=csrfmiddlewaretoken]').value;
                
                // Referencias a elementos
                const fileInput = document.getElementById('document-file-input');
                const selectFileBtn = document.getElementById('select-file-btn');
                const selectedFileInfo = document.getElementById('selected-file-info');
                const fileName = document.getElementById('file-name');
                const titleInput = document.getElementById('document-title');
                const descriptionInput = document.getElementById('document-description');
                const uploadBtn = document.getElementById('upload-btn');
                const cancelBtn = document.getElementById('cancel-btn');
                const uploadProgress = document.getElementById('upload-progress');
                const progressBar = document.getElementById('progress-bar');
                const progressText = document.getElementById('progress-text');
                const uploadStatus = document.getElementById('upload-status');
                const documentsList = document.getElementById('documents-list');
                const documentsCount = document.getElementById('documents-count');
                
                // Cargar documentos existentes
                loadDocuments();
                
                // Event listeners
                selectFileBtn.addEventListener('click', () => fileInput.click());
                
                fileInput.addEventListener('change', function() {{
                    if (this.files.length > 0) {{
                        const file = this.files[0];
                        fileName.textContent = file.name;
                        titleInput.value = file.name.replace(/\\.[^/.]+$/, ''); // Nombre sin extensión
                        selectedFileInfo.style.display = 'block';
                    }}
                }});
                
                cancelBtn.addEventListener('click', function() {{
                    fileInput.value = '';
                    selectedFileInfo.style.display = 'none';
                    titleInput.value = '';
                    descriptionInput.value = '';
                }});
                
                uploadBtn.addEventListener('click', uploadDocument);
                
                function uploadDocument() {{
                    const file = fileInput.files[0];
                    if (!file) return;
                    
                    const formData = new FormData();
                    formData.append('file', file);
                    formData.append('config_id', configId);
                    formData.append('title', titleInput.value || file.name);
                    formData.append('description', descriptionInput.value);
                    formData.append('csrfmiddlewaretoken', csrfToken);
                    
                    // Mostrar progreso
                    selectedFileInfo.style.display = 'none';
                    uploadProgress.style.display = 'block';
                    uploadBtn.disabled = true;
                    
                    // Simular progreso (sin XMLHttpRequest no podemos tener progreso real)
                    let progress = 0;
                    const progressInterval = setInterval(() => {{
                        progress += 10;
                        if (progress <= 90) {{
                            progressBar.style.width = progress + '%';
                            progressText.textContent = progress + '%';
                        }}
                    }}, 200);
                    
                    fetch('/knowledge/upload/', {{
                        method: 'POST',
                        body: formData,
                        headers: {{
                            'X-CSRFToken': csrfToken
                        }}
                    }})
                    .then(response => response.json())
                    .then(data => {{
                        clearInterval(progressInterval);
                        progressBar.style.width = '100%';
                        progressText.textContent = '100%';
                        
                        if (data.success) {{
                            uploadStatus.textContent = '✓ Documento subido correctamente';
                            uploadStatus.style.color = '#28a745';
                            
                            setTimeout(() => {{
                                uploadProgress.style.display = 'none';
                                progressBar.style.width = '0%';
                                progressText.textContent = '0%';
                                uploadStatus.style.color = '#666';
                                fileInput.value = '';
                                titleInput.value = '';
                                descriptionInput.value = '';
                                uploadBtn.disabled = false;
                                
                                loadDocuments();
                            }}, 1500);
                            
                            if (data.warning) {{
                                alert(data.warning);
                            }}
                        }} else {{
                            uploadStatus.textContent = '✗ Error: ' + data.error;
                            uploadStatus.style.color = '#dc3545';
                            uploadBtn.disabled = false;
                            setTimeout(() => {{
                                uploadProgress.style.display = 'none';
                                progressBar.style.width = '0%';
                                progressText.textContent = '0%';
                                selectedFileInfo.style.display = 'block';
                            }}, 3000);
                        }}
                    }})
                    .catch(error => {{
                        clearInterval(progressInterval);
                        uploadStatus.textContent = '✗ Error de conexión';
                        uploadStatus.style.color = '#dc3545';
                        uploadBtn.disabled = false;
                        console.error('Error:', error);
                        setTimeout(() => {{
                            uploadProgress.style.display = 'none';
                            progressBar.style.width = '0%';
                            selectedFileInfo.style.display = 'block';
                        }}, 3000);
                    }});
                }}
                
                function loadDocuments() {{
                    fetch(`/knowledge/list/${{configId}}/`, {{
                        headers: {{
                            'X-CSRFToken': csrfToken
                        }}
                    }})
                    .then(response => response.json())
                    .then(data => {{
                        if (data.success) {{
                            renderDocuments(data.documents);
                            documentsCount.textContent = data.total;
                        }}
                    }})
                    .catch(error => console.error('Error cargando documentos:', error));
                }}
                
                function renderDocuments(documents) {{
                    if (documents.length === 0) {{
                        documentsList.innerHTML = `
                            <div style="text-align: center; padding: 30px; color: #999;">
                                <i class="fas fa-folder-open" style="font-size: 48px; margin-bottom: 10px; opacity: 0.3;"></i>
                                <p>No hay documentos cargados aún</p>
                            </div>
                        `;
                        return;
                    }}
                    
                    let html = '<div style="display: grid; gap: 12px;">';
                    
                    documents.forEach(doc => {{
                        const statusColor = doc.processing_status === 'Completado' ? '#28a745' : 
                                          doc.processing_status === 'Error' ? '#dc3545' : '#ffc107';
                        const activeColor = doc.is_active ? '#28a745' : '#6c757d';
                        
                        html += `
                            <div class="document-card" style="background: #f8f9fa; border-left: 4px solid ${{statusColor}}; padding: 15px; border-radius: 4px; display: flex; justify-content: space-between; align-items: start;">
                                <div style="flex: 1;">
                                    <div style="display: flex; align-items: center; gap: 10px; margin-bottom: 8px;">
                                        <i class="fas fa-file" style="color: ${{statusColor}};"></i>
                                        <strong style="color: #333;">${{doc.title}}</strong>
                                        <span style="background: ${{statusColor}}; color: white; padding: 2px 8px; border-radius: 10px; font-size: 10px; font-weight: bold;">${{doc.processing_status}}</span>
                                        <span style="background: ${{activeColor}}; color: white; padding: 2px 8px; border-radius: 10px; font-size: 10px;">${{doc.is_active ? 'Activo' : 'Inactivo'}}</span>
                                    </div>
                                    ${{doc.description ? `<p style="color: #666; font-size: 13px; margin: 5px 0 5px 28px;">${{doc.description}}</p>` : ''}}
                                    <div style="font-size: 12px; color: #999; margin: 5px 0 0 28px;">
                                        ${{doc.file_type}} • ${{doc.file_size}} • ${{doc.uploaded_at}}
                                    </div>
                                    ${{doc.has_text ? `<div style="margin: 8px 0 0 28px; font-size: 12px; color: #666; background: white; padding: 8px; border-radius: 4px;"><strong>Vista previa:</strong> ${{doc.text_preview}}</div>` : ''}}
                                    ${{doc.error_message ? `<div style="margin: 8px 0 0 28px; font-size: 12px; color: #dc3545; background: #fff5f5; padding: 8px; border-radius: 4px;"><strong>Error:</strong> ${{doc.error_message}}</div>` : ''}}
                                </div>
                                <div style="display: flex; gap: 8px; margin-left: 15px;">
                                    <button type="button" onclick="toggleDocument(${{doc.id}})" 
                                            class="button" 
                                            style="background: ${{activeColor}}; color: white; padding: 6px 12px; border: none; border-radius: 4px; cursor: pointer; font-size: 12px;"
                                            title="${{doc.is_active ? 'Desactivar' : 'Activar'}}">
                                        <i class="fas fa-${{doc.is_active ? 'eye-slash' : 'eye'}}"></i>
                                    </button>
                                    <a href="/knowledge/download/${{doc.id}}/" 
                                       class="button" 
                                       style="background: #17a2b8; color: white; padding: 6px 12px; border: none; border-radius: 4px; cursor: pointer; font-size: 12px; text-decoration: none; display: inline-block;"
                                       title="Descargar archivo original"
                                       download>
                                        <i class="fas fa-download"></i>
                                    </a>
                                    <button type="button" onclick="deleteDocument(${{doc.id}})" 
                                            class="button" 
                                            style="background: #dc3545; color: white; padding: 6px 12px; border: none; border-radius: 4px; cursor: pointer; font-size: 12px;"
                                            title="Eliminar">
                                        <i class="fas fa-trash"></i>
                                    </button>
                                </div>
                            </div>
                        `;
                    }});
                    
                    html += '</div>';
                    documentsList.innerHTML = html;
                }}
                
                // Funciones globales para botones
                window.toggleDocument = function(docId) {{
                    if (!confirm('¿Cambiar el estado de este documento?')) return;
                    
                    fetch(`/knowledge/toggle/${{docId}}/`, {{
                        method: 'POST',
                        headers: {{
                            'X-CSRFToken': csrfToken,
                            'Content-Type': 'application/json'
                        }}
                    }})
                    .then(response => response.json())
                    .then(data => {{
                        if (data.success) {{
                            loadDocuments();
                        }} else {{
                            alert('Error: ' + data.error);
                        }}
                    }});
                }};
                
                window.deleteDocument = function(docId) {{
                    if (!confirm('¿Estás seguro de eliminar este documento? Esta acción no se puede deshacer.')) return;
                    
                    fetch(`/knowledge/delete/${{docId}}/`, {{
                        method: 'DELETE',
                        headers: {{
                            'X-CSRFToken': csrfToken
                        }}
                    }})
                    .then(response => response.json())
                    .then(data => {{
                        if (data.success) {{
                            loadDocuments();
                        }} else {{
                            alert('Error: ' + data.error);
                        }}
                    }});
                }};
            }})();
            </script>
            
            <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
        ''')
    knowledge_documents_manager.short_description = '📚 Gestión de Documentos'
    
    # Mejora en la visualización de campos booleanos en la lista
    def is_active_display(self, obj):
        return obj.is_active
    is_active_display.boolean = True
    is_active_display.short_description = 'Activo'
    
    # Ordenar por fecha de actualización descendente por defecto
    def get_ordering(self, request):
        return ['-is_active', '-updated_at']
    
    # Agregar acciones personalizadas
    actions = ['activate_config']
    
    def activate_config(self, request, queryset):
        if queryset.count() == 1:
            config = queryset.first()
            config.is_active = True
            config.save()
            self.message_user(request, f'Configuración "{config.name}" activada correctamente')
        else:
            self.message_user(request, 'Selecciona solo una configuración para activar', level='error')
    activate_config.short_description = 'Activar configuración seleccionada'

    def save_model(self, request, obj, form, change):
        # Si se está creando un nuevo registro o actualizando el activo
        if not change or obj.is_active:
            # Desactivar cualquier otra configuración activa
            OpenAIConfig.objects.filter(is_active=True).exclude(pk=obj.pk).update(is_active=False)
        super().save_model(request, obj, form, change)

@admin.register(FAQ)
class FAQAdmin(admin.ModelAdmin):
    list_display = ('pregunta', 'categoria', 'activa_display', 'updated_at')
    list_filter = ('categoria', 'activa', 'created_at', 'updated_at')
    search_fields = ('pregunta', 'respuesta', 'categoria')
    readonly_fields = ('created_at', 'updated_at')
    
    fieldsets = (
        ('Información Principal', {
            'fields': ('pregunta', 'respuesta', 'categoria')
        }),
        ('Estado', {
            'fields': ('activa', 'created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )
    
    def activa_display(self, obj):
        return obj.activa
    activa_display.boolean = True
    activa_display.short_description = 'Activa'

@admin.register(ChatMessage)
class ChatMessageAdmin(admin.ModelAdmin):
    list_filter = ('timestamp', 'feedback', 'user__username', 'is_user_message')
    search_fields = ('message', 'user__username')
    date_hierarchy = 'timestamp'
    actions = None

    user_list_display_fields = ['user_display', 'last_message_date', 'view_conversation_link']

    def changelist_view(self, request, extra_context=None):
        cl = self.get_changelist_instance(request)

        filtered_messages_qs = cl.get_queryset(request)

        user_ids = filtered_messages_qs.values_list('user_id', flat=True).distinct()

        latest_message_subquery = ChatMessage.objects.filter(
            user_id=OuterRef('pk'),
            pk__in=filtered_messages_qs.values('pk')
        ).order_by('-timestamp').values('timestamp')[:1]

        users_qs = User.objects.filter(id__in=user_ids).annotate(
            last_message_date=Subquery(latest_message_subquery)
        ).order_by(F('last_message_date').desc(nulls_last=True), 'username')

        paginator = Paginator(users_qs, self.list_per_page)
        page_number = request.GET.get('p', 1)
        page_obj = paginator.get_page(page_number)

        # Añadir atributos dinámicamente a los objetos User para la plantilla
        for user_obj_in_page in page_obj.object_list:
            user_obj_in_page.display_name_for_admin = self.get_user_display(user_obj_in_page)
            # user_obj_in_page.last_message_date ya está gracias a la anotación
            user_obj_in_page.conversation_link_html = self.get_view_conversation_link(user_obj_in_page)

        context = {
            **self.admin_site.each_context(request),
            'module_name': str(self.opts.verbose_name_plural).capitalize(),
            'title': 'Conversaciones de Usuarios (filtradas por mensajes)',
            'cl': cl,
            'page_obj': page_obj,
            'user_list_display_fields': self.user_list_display_fields,
            'media': self.media,
            'has_add_permission': False,
            'opts': self.opts,
            'view': self,
        }

        request.current_app = self.admin_site.name

        return render(request, 'admin/app/chatmessage/change_list.html', context)

    def get_user_display(self, user_obj):
        full_name = user_obj.get_full_name()
        return full_name if full_name else user_obj.username
    
    def get_last_message_date(self, user_obj):
        return getattr(user_obj, 'last_message_date', 'N/A')

    def get_view_conversation_link(self, user_obj):
        url = reverse('app:admin_user_conversation', args=[user_obj.pk])
        return format_html('<a href="{}">Ver Conversación</a>', url)

    def has_add_permission(self, request):
        return False
    def has_change_permission(self, request, obj=None):
        return False
    def has_delete_permission(self, request, obj=None):
        return False

class CustomAdminSite(admin.AdminSite):
    site_header = "Administración del Chatbot DeepSeek"
    site_title = "Panel de Admin Chatbot"
    index_title = "Bienvenido al Panel de Administración"
    
    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                'metrics-dashboard/',
                self.admin_view(self.metrics_dashboard_view),
                name='metrics-dashboard',
            ),
        ]
        return custom_urls + urls
    
    def metrics_dashboard_view(self, request):
        if not request.user.is_superuser:
            messages.error(request, 'No tienes permisos para ver esta página.')
            return redirect('admin:index')
            
        context = {
            **self.each_context(request),
            'title': 'Métricas del Chatbot',
            'opts': self._registry[ChatMessage].opts,
            'has_permission': self.has_permission(request),
        }
        
        # Obtener fechas del request
        start_date_str = request.GET.get('start_date')
        end_date_str = request.GET.get('end_date')
        
        # Obtener los datos del dashboard con los filtros de fecha
        try:
            from datetime import datetime, timedelta
            
            # Si no se especifican fechas, usar los últimos 30 días
            if not start_date_str or not end_date_str:
                end_date = datetime.now()
                start_date = end_date - timedelta(days=30)
                start_date_str = start_date.strftime('%Y-%m-%d')
                end_date_str = end_date.strftime('%Y-%m-%d')
                
                # Redirigir a la URL con las fechas por defecto
                from django.urls import reverse
                from django.utils.http import urlencode
                params = {'start_date': start_date_str, 'end_date': end_date_str}
                url = f"{reverse('admin:metrics-dashboard')}?{urlencode(params)}"
                return redirect(url)
            
            # Convertir las fechas de string a objetos date
            start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date()
            end_date = datetime.strptime(end_date_str, '%Y-%m-%d').date()
            
            # Validar que la fecha de inicio sea anterior a la de fin
            if start_date > end_date:
                messages.error(request, 'La fecha de inicio debe ser anterior a la fecha de fin')
                start_date, end_date = end_date, start_date
                start_date_str = start_date.strftime('%Y-%m-%d')
                end_date_str = end_date.strftime('%Y-%m-%d')
                
                # Redirigir con las fechas corregidas
                from django.urls import reverse
                from django.utils.http import urlencode
                params = {'start_date': start_date_str, 'end_date': end_date_str}
                url = f"{reverse('admin:metrics-dashboard')}?{urlencode(params)}"
                return redirect(url)
            
            # Obtener métricas con los filtros de fecha
            metrics = create_metrics_dashboard(start_date=start_date, end_date=end_date)
            
            # Agregar las fechas al contexto para mostrarlas en la plantilla
            from django.utils import timezone
            from django.utils.formats import date_format
            
            # Asegurarse de que los campos has_data y message estén presentes
            if 'has_data' not in metrics:
                metrics['has_data'] = False
            if 'message' not in metrics:
                metrics['message'] = 'No hay datos disponibles para el rango de fechas seleccionado.'
            
            context.update({
                'start_date': start_date,
                'end_date': end_date,
                'start_date_formatted': date_format(timezone.make_aware(datetime.combine(start_date, datetime.min.time()))),
                'end_date_formatted': date_format(timezone.make_aware(datetime.combine(end_date, datetime.max.time()))),
                **metrics
            })
            
        except Exception as e:
            import traceback
            logger.error(f"Error al cargar las métricas: {str(e)}\n{traceback.format_exc()}")
            messages.error(request, f'Error al cargar las métricas: {str(e)}')
            return redirect('admin:index')
        
        return TemplateResponse(
            request,
            'admin/metrics_dashboard.html',
            context,
        )

# Reemplazar el admin site por defecto con el personalizado
admin_site = CustomAdminSite(name='myadmin')

# Registrar los modelos en el admin personalizado
admin_site.register(User, CustomUserAdmin)
admin_site.register(OpenAIConfig, OpenAIConfigAdmin)
admin_site.register(FAQ, FAQAdmin)
admin_site.register(ChatMessage, ChatMessageAdmin)

# Configurar el admin por defecto para compatibilidad
admin.site = admin_site

original_get_app_list = admin.site.get_app_list

def custom_get_app_list(request, app_label=None):
    app_list = original_get_app_list(request)
    for app_item in app_list:
        if app_item['app_label'] == 'app':
            app_item['models'] = [model_dict for model_dict in app_item['models'] 
                                  if model_dict['object_name'] not in ['UserConversationListView', 'UserConversations', 'ChatMessageView']]
            
            for model_dict in app_item['models']:
                if model_dict['object_name'] == 'ChatMessage':
                    model_dict['name'] = 'Visor de Chats (con filtros de mensajes)'
                    break
            
            app_item['models'].sort(key=lambda x: x['name'])
            break
    return app_list

admin.site.get_app_list = custom_get_app_list

# --- Admin para KnowledgeDocument ---
@admin.register(KnowledgeDocument)
class KnowledgeDocumentAdmin(admin.ModelAdmin):
    list_display = ('title', 'config', 'file_type', 'file_size_display', 'is_active', 'processing_status', 'uploaded_at')
    list_filter = ('file_type', 'is_active', 'processing_status', 'uploaded_at')
    search_fields = ('title', 'description', 'extracted_text')
    readonly_fields = ('file_type', 'file_size', 'extracted_text', 'processing_status', 'error_message', 'uploaded_at', 'updated_at')
    
    fieldsets = (
        ('Información del Documento', {
            'fields': ('config', 'title', 'description', 'file')
        }),
        ('Estado', {
            'fields': ('is_active', 'processing_status', 'error_message')
        }),
        ('Metadatos', {
            'fields': ('file_type', 'file_size', 'uploaded_at', 'updated_at'),
            'classes': ('collapse',)
        }),
        ('Texto Extraído', {
            'fields': ('extracted_text',),
            'classes': ('collapse',)
        }),
    )
    
    def file_size_display(self, obj):
        return obj.get_file_size_display()
    file_size_display.short_description = 'Tamaño'


# --- Admin para UserDocument ---
@admin.register(UserDocument)
class UserDocumentAdmin(admin.ModelAdmin):
    list_display = ('title', 'user', 'file_type', 'file_size_display', 'is_active', 'processing_status', 'uploaded_at')
    list_filter = ('file_type', 'is_active', 'processing_status', 'uploaded_at', 'user')
    search_fields = ('title', 'description', 'extracted_text', 'user__username', 'user__email')
    readonly_fields = ('file_type', 'file_size', 'extracted_text', 'processing_status', 'error_message', 'uploaded_at', 'updated_at')
    
    fieldsets = (
        ('Información del Documento', {
            'fields': ('user', 'title', 'description', 'file')
        }),
        ('Estado', {
            'fields': ('is_active', 'processing_status', 'error_message')
        }),
        ('Metadatos', {
            'fields': ('file_type', 'file_size', 'uploaded_at', 'updated_at'),
            'classes': ('collapse',)
        }),
        ('Texto Extraído', {
            'fields': ('extracted_text',),
            'classes': ('collapse',)
        }),
    )
    
    def file_size_display(self, obj):
        return obj.get_file_size_display()
    file_size_display.short_description = 'Tamaño'


# --- Custom Admin Site Registration ---

# Register models with the custom admin site
# El registro de User se hace al principio con CustomUserAdmin
# custom_admin_site.register(User, UserAdmin) 
custom_admin_site.register(OpenAIConfig, OpenAIConfigAdmin)
custom_admin_site.register(FAQ, FAQAdmin)
custom_admin_site.register(ChatMessage, ChatMessageAdmin)
custom_admin_site.register(KnowledgeDocument, KnowledgeDocumentAdmin)
custom_admin_site.register(UserDocument, UserDocumentAdmin)
