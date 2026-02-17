"""
Sistema de detección automática de categorías para consultas de usuarios
La IA analiza el mensaje del usuario y extrae la categoría principal
"""

import logging
import json
import re

logger = logging.getLogger(__name__)


def detect_category_with_ai(user_message, config):
    """
    Detecta la categoría de la consulta del usuario usando la IA
    
    Args:
        user_message (str): Mensaje del usuario
        config: Configuración de OpenAI
    
    Returns:
        str: Categoría detectada (ej: "impresora", "mouse", "red", "software")
    """
    try:
        import openai
        from django.conf import settings
        
        # Configurar OpenAI
        openai.api_key = settings.OPENAI_API_KEY
        
        # Prompt especializado para detección de categorías
        system_prompt = """Eres un clasificador de consultas de soporte técnico.
Tu tarea es identificar la CATEGORÍA PRINCIPAL de la consulta del usuario en UNA SOLA PALABRA o FRASE CORTA (máximo 3 palabras).

REGLAS:
1. Responde SOLO con la categoría, sin explicaciones
2. Usa términos específicos y concisos
3. Usa singular y minúsculas
4. Si no hay categoría clara, responde "consulta general"

EJEMPLOS:
- "Mi impresora no imprime" → impresora
- "El mouse no funciona" → mouse
- "No tengo internet" → red
- "Excel se cierra solo" → excel
- "Necesito instalar un programa" → instalación software
- "¿Cómo hago para...?" → consulta general
- "Tengo un problema con el scanner" → scanner
- "La computadora está lenta" → rendimiento
- "No puedo acceder al sistema" → acceso sistema
- "El monitor no enciende" → monitor
- "Problemas con el teclado" → teclado
- "Error en Windows" → windows
- "Virus o malware" → seguridad
- "Backup de archivos" → respaldo
- "Contraseña olvidada" → contraseña
- "Email no funciona" → email
- "Zoom no se conecta" → videoconferencia
- "Falla la VPN" → vpn
- "Disco duro lleno" → almacenamiento

CATEGORÍA de esta consulta:"""
        
        # Llamada a la API
        response = openai.chat.completions.create(
            model=config.model if config else "gpt-3.5-turbo",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message}
            ],
            temperature=0.3,  # Baja temperatura para respuestas más consistentes
            max_tokens=20,  # Solo necesitamos una palabra o frase corta
            timeout=10
        )
        
        category = response.choices[0].message.content.strip().lower()
        
        # Limpiar la categoría
        category = re.sub(r'[^\w\s-]', '', category)  # Remover caracteres especiales excepto guiones
        category = category[:50]  # Limitar longitud
        
        if not category or category == "":
            category = "consulta general"
        
        logger.info(f"[CATEGORY] Detectada: '{category}' para mensaje: '{user_message[:50]}...'")
        return category
        
    except Exception as e:
        logger.error(f"Error detectando categoría: {str(e)}")
        return "sin categoría"


def detect_category_local(user_message):
    """
    Detección local de categorías usando palabras clave (fallback)
    Se usa si la IA falla o no está disponible
    
    Args:
        user_message (str): Mensaje del usuario
    
    Returns:
        str: Categoría detectada
    """
    message_lower = user_message.lower()
    
    # Diccionario de palabras clave por categoría
    categories = {
        'impresora': ['impresora', 'imprimir', 'scanner', 'escanear', 'toner', 'cartucho', 'papel atascado'],
        'mouse': ['mouse', 'ratón', 'cursor', 'clic', 'doble clic', 'scroll'],
        'teclado': ['teclado', 'tecla', 'typing', 'escribir'],
        'monitor': ['monitor', 'pantalla', 'display', 'resolución', 'brillo'],
        'red': ['internet', 'red', 'wifi', 'conexión', 'ethernet', 'router', 'conectar', 'ip'],
        'email': ['email', 'correo', 'outlook', 'gmail', 'enviar mensaje', 'inbox'],
        'excel': ['excel', 'hoja de cálculo', 'fórmula', 'celda'],
        'word': ['word', 'documento', 'formato de texto'],
        'windows': ['windows', 'sistema operativo', 'actualización windows'],
        'vpn': ['vpn', 'red privada', 'acceso remoto'],
        'videoconferencia': ['zoom', 'teams', 'meet', 'videoconferencia', 'video llamada'],
        'seguridad': ['virus', 'malware', 'antivirus', 'seguridad', 'hackeo'],
        'contraseña': ['contraseña', 'password', 'olvidé', 'resetear', 'cambiar contraseña'],
        'almacenamiento': ['disco duro', 'almacenamiento', 'espacio', 'disco lleno', 'gb', 'archivos'],
        'respaldo': ['backup', 'respaldo', 'copia seguridad', 'recuperar archivos'],
        'rendimiento': ['lento', 'lenta', 'rendimiento', 'velocidad', 'optimizar'],
        'instalación software': ['instalar', 'instalación', 'descargar programa', 'software'],
        'acceso sistema': ['acceder', 'login', 'iniciar sesión', 'no puedo entrar'],
    }
    
    # Contar matches por categoría
    category_scores = {}
    for category, keywords in categories.items():
        score = sum(1 for keyword in keywords if keyword in message_lower)
        if score > 0:
            category_scores[category] = score
    
    # Retornar la categoría con más matches
    if category_scores:
        best_category = max(category_scores, key=category_scores.get)
        logger.info(f"[CATEGORY-LOCAL] Detectada: '{best_category}' para mensaje: '{user_message[:50]}...'")
        return best_category
    
    return "consulta general"


def get_category_for_message(user_message, config=None, use_ai=True):
    """
    Función principal para obtener la categoría de un mensaje
    
    Args:
        user_message (str): Mensaje del usuario
        config: Configuración de OpenAI (opcional)
        use_ai (bool): Si usar IA o detección local
    
    Returns:
        str: Categoría detectada
    """
    if not user_message or not user_message.strip():
        return "sin categoría"
    
    # Intentar con IA primero
    if use_ai and config:
        try:
            category = detect_category_with_ai(user_message, config)
            if category and category != "sin categoría":
                return category
        except Exception as e:
            logger.warning(f"Fallo detección con IA, usando local: {e}")
    
    # Fallback: detección local
    return detect_category_local(user_message)
