import os
import django

# Configurar el entorno de Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'chat.settings')
django.setup()

# Importar el modelo después de configurar Django
from app.models import OpenAIConfig

try:
    # Intentar crear una configuración de prueba
    config = OpenAIConfig.objects.create(
        name="Configuración de Prueba",
        personality="Personalidad de prueba",
        system_prompt="Eres un asistente de prueba",
        temperature=0.7,
        max_tokens=2000,
        is_active=True
    )
    print("¡Configuración creada exitosamente!")
    print(f"ID: {config.id}")
    print(f"Nombre: {config.name}")
    print(f"Activa: {config.is_active}")
    
    # Verificar si se puede recuperar la configuración activa
    active_config = OpenAIConfig.objects.filter(is_active=True).first()
    if active_config:
        print("\nConfiguración activa encontrada:")
        print(f"ID: {active_config.id}")
        print(f"Nombre: {active_config.name}")
    else:
        print("\nNo se encontró ninguna configuración activa.")
        
except Exception as e:
    print(f"Error al crear o recuperar la configuración: {str(e)}")
