from django.shortcuts import render, get_object_or_404
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django.http import JsonResponse
from django.conf import settings
import json
import requests
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from .models import OpenAIConfig, FAQ, ChatMessage
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth.models import User
from django.contrib.auth.views import LoginView
from django.contrib.auth import logout
from django.shortcuts import redirect
from customization.models import Customization
from email_sender.views import send_email
import re
from django.contrib import messages
from django.core.cache import cache
import tempfile
import os
import json
from openai import OpenAI
import base64
import time
from requests.exceptions import Timeout, ConnectionError, RequestException

# --- Optimizaciones ---
# Compilamos la expresión regular una sola vez para mejorar el rendimiento.
EMAIL_COMMAND_REGEX = re.compile(r'\[SEND_EMAIL_REQUEST:\s*(\{.*?\})\s*\]', re.DOTALL)

# La clave de API ahora se obtiene de la configuración de Django (settings.py)
OPENAI_API_URL = 'https://api.openai.com/v1/chat/completions'

# Configuración de logging
logger = logging.getLogger(__name__)

def get_active_faqs_as_context(config):
    """Obtiene las FAQs activas asociadas a la configuración de OpenAI dada y las formatea como contexto."""
    if not config or not hasattr(config, 'faqs_asociadas'):
        return ""
        
    faqs = config.faqs_asociadas.filter(activa=True)
    if not faqs:
        return ""
    
    context = "\n\nInformación Adicional Importante (Preguntas Frecuentes Específicas de esta Configuración):\n"
    for faq in faqs:
        context += f"- P: {faq.pregunta}\n  R: {faq.respuesta}\n"
    return context

def get_user_documents_context(user, max_tokens=4000):
    """
    Obtiene el texto extraído de los documentos personales del usuario
    y los formatea como contexto PRIORITARIO para la IA.
    
    PRIORIDAD 1: Documentos del usuario (máxima prioridad)
    
    Args:
        user: Usuario de Django
        max_tokens: Máximo de tokens a usar para documentos (default: 4000)
                    Estimación: 1 token ≈ 4 caracteres
    
    Returns:
        str: Contexto formateado con documentos personales (limitado por tokens)
    """
    if not user or not user.is_authenticated:
        return ""
    
    # IMPORTANTE: Consultar documentos directamente desde BD
    from .models import UserDocument
    documents = UserDocument.objects.filter(
        user=user,
        is_active=True,
        processing_status='completed'
    ).exclude(extracted_text='').order_by('-updated_at')
    
    if not documents.exists():
        return ""
    
    # Límite de caracteres basado en tokens (1 token ≈ 4 caracteres)
    max_chars = max_tokens * 4
    current_chars = 0
    
    context = "\n\n🔵 DOCUMENTOS PERSONALES DEL USUARIO (Prioridad Máxima):\n"
    context += f"El usuario {user.username} ha subido los siguientes documentos personales.\n"
    context += "DEBES consultar PRIMERO estos documentos antes que cualquier otra información:\n\n"
    
    header_chars = len(context)
    current_chars += header_chars
    
    documents_added = 0
    total_documents = documents.count()
    
    for doc in documents:
        # Calcular espacio necesario para este documento
        doc_header = f"--- Documento Personal: {doc.title} ---\n"
        if doc.description:
            doc_header += f"Descripción: {doc.description}\n"
        doc_header += "\nContenido:\n"
        doc_footer = "\n\n--- Fin del documento personal ---\n\n"
        
        doc_overhead = len(doc_header) + len(doc_footer)
        
        # Verificar si podemos agregar este documento completo
        if current_chars + doc_overhead + len(doc.extracted_text) <= max_chars:
            # Agregar documento completo
            context += doc_header
            context += doc.extracted_text
            context += doc_footer
            current_chars += doc_overhead + len(doc.extracted_text)
            documents_added += 1
        else:
            # No cabe el documento completo, intentar agregar parcialmente
            remaining_chars = max_chars - current_chars - doc_overhead - 200
            
            if remaining_chars > 500:
                context += doc_header
                truncated_text = doc.extracted_text[:remaining_chars]
                context += truncated_text
                context += "\n\n[... DOCUMENTO TRUNCADO POR LÍMITE DE TOKENS ...]\n"
                context += doc_footer
                documents_added += 1
            
            # Hemos alcanzado el límite
            break
    
    # Agregar nota si hay documentos que no se pudieron incluir
    if documents_added < total_documents:
        context += f"\n⚠️ NOTA: Se mostraron {documents_added} de {total_documents} documentos personales activos.\n"
    
    context += "\n⭐ IMPORTANTE: Estos documentos personales tienen MÁXIMA PRIORIDAD sobre cualquier otra información.\n"
    
    logger.info(f"Documentos personales de {user.username}: {documents_added}/{total_documents} incluidos, ~{current_chars//4} tokens estimados")
    
    return context


def get_knowledge_documents_context(config, max_tokens=8000):
    """
    Obtiene el texto extraído de los documentos de conocimiento activos
    y los formatea como contexto para la IA.
    
    IMPORTANTE: Limita el contenido para evitar exceder el límite de tokens.
    Procesa documentos UNO A LA VEZ hasta alcanzar el límite.
    
    Args:
        config: Configuración de OpenAI
        max_tokens: Máximo de tokens a usar para documentos (default: 8000)
                    Estimación: 1 token ≈ 4 caracteres
    
    Returns:
        str: Contexto formateado con documentos (limitado por tokens)
    """
    if not config:
        return ""
    
    # IMPORTANTE: Consultar documentos directamente desde BD (no desde caché)
    # Esto asegura que siempre obtenemos los documentos actuales
    from .models import KnowledgeDocument
    documents = KnowledgeDocument.objects.filter(
        config=config,
        is_active=True,
        processing_status='completed'
    ).exclude(extracted_text='').order_by('-updated_at')
    
    # Debug: Log para verificar
    logger.info(f"[DEBUG] Buscando documentos de conocimiento para config_id={config.id if config else 'None'}")
    logger.info(f"[DEBUG] Documentos encontrados: {documents.count()}")
    
    if not documents.exists():
        logger.warning(f"[DEBUG] No se encontraron documentos de conocimiento activos para config_id={config.id if config else 'None'}")
        return ""
    
    # Límite de caracteres basado en tokens (1 token ≈ 4 caracteres)
    max_chars = max_tokens * 4
    current_chars = 0
    
    context = "\n\n📚 DOCUMENTOS DE CONOCIMIENTO (Información Prioritaria):\n"
    context += "Estos son documentos oficiales que DEBES consultar primero antes de responder:\n\n"
    
    header_chars = len(context)
    current_chars += header_chars
    
    documents_added = 0
    total_documents = documents.count()
    
    for doc in documents:
        # Calcular espacio necesario para este documento
        doc_header = f"--- Documento: {doc.title} ---\n"
        if doc.description:
            doc_header += f"Descripción: {doc.description}\n"
        doc_header += "\nContenido:\n"
        doc_footer = "\n\n--- Fin del documento ---\n\n"
        
        doc_overhead = len(doc_header) + len(doc_footer)
        
        # Verificar si podemos agregar este documento completo
        if current_chars + doc_overhead + len(doc.extracted_text) <= max_chars:
            # Agregar documento completo
            context += doc_header
            context += doc.extracted_text
            context += doc_footer
            current_chars += doc_overhead + len(doc.extracted_text)
            documents_added += 1
        else:
            # No cabe el documento completo, intentar agregar parcialmente
            remaining_chars = max_chars - current_chars - doc_overhead - 200  # 200 para mensaje de truncado
            
            if remaining_chars > 500:  # Solo si al menos podemos agregar 500 caracteres
                context += doc_header
                truncated_text = doc.extracted_text[:remaining_chars]
                context += truncated_text
                context += "\n\n[... DOCUMENTO TRUNCADO POR LÍMITE DE TOKENS ...]\n"
                context += doc_footer
                documents_added += 1
            
            # Hemos alcanzado el límite
            break
    
    # Agregar nota si hay documentos que no se pudieron incluir
    if documents_added < total_documents:
        context += f"\n⚠️ NOTA: Se mostraron {documents_added} de {total_documents} documentos activos.\n"
        context += "Los documentos más recientes tienen prioridad. Considera documentos más concisos.\n"
    
    context += "\nIMPORTANTE: Si encuentras la respuesta en estos documentos, úsala como fuente prioritaria.\n"
    
    logger.info(f"Documentos de conocimiento: {documents_added}/{total_documents} incluidos, ~{current_chars//4} tokens estimados")
    
    return context

def get_openai_config() -> OpenAIConfig | None:
    """
    Obtiene la configuración activa de OpenAI.
    Intenta obtenerla desde el caché, y si no está, la busca en la BD y la cachea.
    """
    cached_config = cache.get('active_openai_config')
    if cached_config:
        return cached_config
    
    # Si no está en caché, la buscamos en la BD.
    # Usamos prefetch_related para optimizar la carga de las FAQs asociadas.
    config = OpenAIConfig.objects.prefetch_related('faqs_asociadas').filter(is_active=True).first()
    if config:
        # Guardamos la configuración en caché por un tiempo largo (ej: 1 día).
        # Se invalidará automáticamente si se actualiza gracias a los signals.
        cache.set('active_openai_config', config, timeout=86400)
    
    return config

executor = ThreadPoolExecutor(max_workers=4)

# Configuración de reintentos
MAX_RETRIES = 3
BASE_TIMEOUT = 90  # Timeout más largo para hosting compartido
RETRY_DELAYS = [2, 5, 10]  # Backoff exponencial en segundos

def call_openai(messages, config: OpenAIConfig | None = None, model='gpt-3.5-turbo', for_summary=False, user=None):
    """
    Realiza una llamada a la API de OpenAI con la configuración proporcionada.
    Incluye sistema de reintentos con backoff exponencial para mayor robustez.
    
    Args:
        messages (list): Lista de mensajes en el formato de chat
        config (dict): Configuración de OpenAI (opcional, se obtendrá automáticamente si no se proporciona)
        model (str): Modelo de OpenAI a utilizar
        for_summary (bool): Si es True, no se añadirán las instrucciones de envío de email.
        user (User): Usuario actual (para documentos personales)
    
    Returns:
        str: Respuesta del modelo o mensaje de error
    """
    if config is None:
        config = get_openai_config()
    
    # Si después de intentar obtenerla, no hay configuración, es un error.
    if not config:
        logger.error("No se encontró una configuración de OpenAI activa y no se pudo crear una por defecto.")
        # Se podría devolver un error o usar una config hardcodeada de emergencia.
        # Por ahora, para mantener la funcionalidad, creamos un objeto temporal no guardado.
        config = OpenAIConfig(
            name="Asistente de Emergencia",
            personality="Soy un asistente de respaldo.",
            system_prompt="Eres un asistente de IA.",
            temperature=0.7,
            max_tokens=1000
        )
    
    # Only prepare the full system prompt if it's a normal conversational call
    if not for_summary:
        # PRIORIDAD DE CONTEXTO:
        # 1. Documentos personales del usuario (máxima prioridad)
        # 2. Documentos de conocimiento general
        # 3. FAQs
        # 4. Conocimiento general de la IA
        
        user_docs_context = ""
        if user and user.is_authenticated:
            user_docs_context = get_user_documents_context(user)
        
        # Obtener contexto de documentos de conocimiento general
        knowledge_context = get_knowledge_documents_context(config)
        
        # Obtener contexto de FAQs
        faq_context = get_active_faqs_as_context(config)
        
        # Prepare the system message with name and personality
        system_content = config.system_prompt
        if '{name}' in system_content or '{personality}' in system_content:
            system_content = system_content.format(
                name=config.name,
                personality=config.personality
            )
        else:
            system_content = f"Eres {config.name}, {config.personality}. {system_content}"
        
        # Add contexts in priority order
        # 1. Documentos personales del usuario (PRIMERA PRIORIDAD)
        if user_docs_context:
            system_content += user_docs_context
            logger.info(f"[DEBUG] Agregado contexto de documentos personales: {len(user_docs_context)} chars")
        
        # 2. Documentos de conocimiento general (SEGUNDA PRIORIDAD)
        if knowledge_context:
            system_content += knowledge_context
            logger.info(f"[DEBUG] Agregado contexto de conocimiento general: {len(knowledge_context)} chars")
        else:
            logger.warning(f"[DEBUG] NO HAY contexto de conocimiento general para agregar")
        
        # Add FAQ context
        system_content += faq_context
        
        logger.info(f"[DEBUG] System content total: {len(system_content)} chars, ~{len(system_content)//4} tokens")
        
        # Add email instructions to system prompt, but NOT for summary requests
        if config and config.email_instructions:
            system_content += f"\n\n--- INSTRUCCIONES PARA EMAIL ---\n{config.email_instructions}"
            # Add the technical instruction on HOW to trigger the email
            system_content += '\n\n--- COMANDO PARA EXTRAER DATOS ---\n' \
                            'Cuando hayas recopilado toda la información, formula un mensaje de confirmación final para el usuario. ' \
                            'Luego, en una nueva línea y sin añadir nada más, escribe el comando especial. ' \
                            'El formato DEBE ser: [SEND_EMAIL_REQUEST: {"campo1": "valor1", ...}]'

        system_message = {
            'role': 'system',
            'content': system_content
        }
        
        # Ensure the system message is at the beginning
        if not messages or messages[0].get('role') != 'system':
            messages = [system_message] + messages
        else:
            messages[0] = system_message

    headers = {
        'Authorization': f'Bearer {settings.OPENAI_API_KEY}',
        'Content-Type': 'application/json',
    }
    
    # Usar modelo configurado o el pasado como parámetro
    selected_model = config.model if hasattr(config, 'model') and config.model else model
    
    payload = {
        'model': selected_model,
        'messages': messages,
        'temperature': float(config.temperature),
        'max_tokens': int(config.max_tokens),
    }
    
    # Agregar parámetros avanzados si están disponibles
    if hasattr(config, 'top_p') and config.top_p != 1.0:
        payload['top_p'] = float(config.top_p)
    
    if hasattr(config, 'frequency_penalty') and config.frequency_penalty != 0.0:
        payload['frequency_penalty'] = float(config.frequency_penalty)
    
    if hasattr(config, 'presence_penalty') and config.presence_penalty != 0.0:
        payload['presence_penalty'] = float(config.presence_penalty)
    
    logger.info(f'Usando modelo: {selected_model} con parámetros: temp={config.temperature}, max_tokens={config.max_tokens}')
    
    # Sistema de reintentos con backoff exponencial
    last_error = None
    for attempt in range(MAX_RETRIES):
        try:
            # Aumentar timeout progresivamente en cada reintento
            current_timeout = BASE_TIMEOUT + (attempt * 30)
            
            logger.info(f'OpenAI intento {attempt + 1}/{MAX_RETRIES}, timeout: {current_timeout}s')
            
            response = requests.post(
                OPENAI_API_URL, 
                headers=headers, 
                json=payload, 
                timeout=current_timeout
            )
            
            logger.info(f'OpenAI response status: {response.status_code}')
            
            if response.status_code == 200:
                data = response.json()
                logger.info(f'OpenAI response json: {data}')
                content = data.get('choices', [{}])[0].get('message', {}).get('content')
                if not content:
                    logger.error(f'Respuesta vacía de OpenAI: {data}')
                    # Si la respuesta está vacía, reintentamos
                    if attempt < MAX_RETRIES - 1:
                        time.sleep(RETRY_DELAYS[attempt])
                        continue
                    return 'Lo siento, la IA no pudo generar una respuesta después de varios intentos.'
                return content
            
            # Errores recuperables de la API de OpenAI
            elif response.status_code in [429, 500, 502, 503, 504]:
                # Rate limit o errores de servidor - reintentar
                logger.warning(f'Error recuperable de OpenAI: {response.status_code} - Intento {attempt + 1}/{MAX_RETRIES}')
                try:
                    err_json = response.json()
                    error_msg = err_json.get('error', {}).get('message', 'Error del servidor')
                    last_error = f'Error de OpenAI ({response.status_code}): {error_msg}'
                except Exception:
                    last_error = f'Error del servidor de OpenAI (código {response.status_code})'
                
                if attempt < MAX_RETRIES - 1:
                    wait_time = RETRY_DELAYS[attempt]
                    logger.info(f'Esperando {wait_time}s antes de reintentar...')
                    time.sleep(wait_time)
                    continue
                else:
                    return f'Lo siento, el servidor de OpenAI está experimentando problemas. {last_error}. Por favor, intenta de nuevo en unos momentos.'
            
            # Errores no recuperables (401, 403, 400, etc.)
            else:
                logger.error(f'Error no recuperable de OpenAI: {response.status_code} {response.text}')
                try:
                    err_json = response.json()
                    user_msg = err_json.get('error', {}).get('message')
                    if user_msg:
                        return f'Error de configuración de IA: {user_msg}'
                except Exception:
                    pass
                return f'Error al contactar con la IA (código {response.status_code}). Por favor, contacta al administrador.'
        
        except Timeout:
            logger.warning(f'Timeout en intento {attempt + 1}/{MAX_RETRIES}')
            last_error = 'La conexión tardó demasiado en responder'
            if attempt < MAX_RETRIES - 1:
                logger.info(f'Reintentando después de timeout... ({RETRY_DELAYS[attempt]}s)')
                time.sleep(RETRY_DELAYS[attempt])
                continue
            else:
                return f'Lo siento, la IA está tardando mucho en responder debido a la carga del servidor. Por favor, intenta de nuevo.'
        
        except ConnectionError:
            logger.warning(f'Error de conexión en intento {attempt + 1}/{MAX_RETRIES}')
            last_error = 'No se pudo establecer conexión con el servidor de OpenAI'
            if attempt < MAX_RETRIES - 1:
                logger.info(f'Reintentando conexión... ({RETRY_DELAYS[attempt]}s)')
                time.sleep(RETRY_DELAYS[attempt])
                continue
            else:
                return 'Lo siento, no se pudo establecer conexión con el servidor de IA. Verifica tu conexión a internet e intenta de nuevo.'
        
        except RequestException as e:
            logger.warning(f'Error de red en intento {attempt + 1}/{MAX_RETRIES}: {str(e)}')
            last_error = str(e)
            if attempt < MAX_RETRIES - 1:
                time.sleep(RETRY_DELAYS[attempt])
                continue
            else:
                return f'Lo siento, hubo un problema de red al contactar con la IA. Por favor, verifica tu conexión e intenta de nuevo.'
        
        except Exception as e:
            logger.exception(f'Error inesperado en intento {attempt + 1}/{MAX_RETRIES}:')
            last_error = str(e)
            if attempt < MAX_RETRIES - 1:
                time.sleep(RETRY_DELAYS[attempt])
                continue
            else:
                return f'Lo siento, ocurrió un error inesperado: {last_error}. Por favor, intenta de nuevo.'
    
    # Si llegamos aquí, todos los reintentos fallaron
    return 'Lo siento, no se pudo completar tu solicitud después de varios intentos. Por favor, intenta de nuevo más tarde.'

@login_required
@csrf_exempt
def home(request):
    if request.method == 'POST':
        try:
            data = json.loads(request.body.decode('utf-8'))
            user_message_content = data.get('message')
            history = data.get('history', [])  # Lista de mensajes anteriores, opcional
        except Exception as e:
            logger.exception('Error procesando la solicitud:')
            return JsonResponse({'error': 'Solicitud inválida'}, status=400)

        if not user_message_content:
            return JsonResponse({'response': 'No entendí tu mensaje.'})

        # Guardar mensaje del usuario si está autenticado
        user_chat_message = None
        if request.user.is_authenticated:
            user_chat_message = ChatMessage.objects.create(
                user=request.user,
                message=user_message_content,
                is_user_message=True
            )

        try:
            # Obtener la configuración activa
            config = get_openai_config()
            
            # Detectar categoría del mensaje del usuario (en background)
            if user_chat_message:
                try:
                    from .category_detector import get_category_for_message
                    category = get_category_for_message(user_message_content, config, use_ai=True)
                    user_chat_message.category = category
                    user_chat_message.save(update_fields=['category'])
                    logger.info(f"[CATEGORY] Guardada categoría '{category}' para mensaje ID {user_chat_message.id}")
                except Exception as e:
                    logger.error(f"Error detectando categoría: {e}")
            
            # Construir historial para contexto (máx 10 mensajes)
            messages = history[-9:] if history else []
            
            # Agregar el mensaje del usuario al historial
            messages.append({'role': 'user', 'content': user_message_content})
            
            # Llamar a la API con la configuración (pasando el usuario para documentos personales)
            future = executor.submit(call_openai, messages, config, 'gpt-3.5-turbo', False, request.user)
        except Exception as e:
            logger.exception('Error al procesar la configuración:')
            return JsonResponse({
                'response': 'Error al cargar la configuración del asistente.',
                'error_type': 'config_error',
                'retryable': False
            }, status=500)
        try:
            # Timeout más largo para el executor (suma de todos los posibles reintentos)
            total_timeout = BASE_TIMEOUT * MAX_RETRIES + sum(RETRY_DELAYS) + 30
            bot_response = future.result(timeout=total_timeout)
            
            # --- New logic for AI-triggered structured email ---
            email_match = EMAIL_COMMAND_REGEX.search(bot_response)
            if email_match and request.user.is_authenticated:
                try:
                    # 1. Extract structured data from the AI's response
                    details_str = email_match.group(1)
                    details_dict = json.loads(details_str)
                    
                    # 2. Generate a conversation summary with a new AI call
                    history_for_summary = history + [{'role': 'user', 'content': user_message_content}]
                    summary_prompt = "Resume la siguiente conversación para un agente de soporte. Sé conciso y profesional, enfocándote en el problema principal del usuario y el contexto de su solicitud."
                    summary_messages = [{'role': 'system', 'content': summary_prompt}] + history_for_summary
                    
                    # Call the AI just for the summary, using the new flag
                    if isinstance(config, OpenAIConfig):
                        summary_response = call_openai(summary_messages, config, for_summary=True)
                    else:
                        # Fallback por si la config es un dict
                        summary_response = call_openai(summary_messages, for_summary=True)

                    # 3. Send the professional email
                    user_full_name = request.user.get_full_name() or request.user.username
                    subject = f"Requerimiento de {user_full_name}: {next(iter(details_dict.values()), 'Soporte')}"
                    success, message = send_email(subject, summary_response, details_dict, user=request.user)
                    
                    if success:
                        # The AI's response now contains the user-facing message.
                        # We just need to remove the command part.
                        final_response = EMAIL_COMMAND_REGEX.sub('', bot_response).strip()
                        # Add a fallback message in case the AI only returned the command
                        if not final_response:
                            final_response = "¡Excelente! He generado el requerimiento y enviado el correo a nuestro equipo de soporte. Se pondrán en contacto contigo pronto."
                    else:
                        final_response = f"Pude generar el requerimiento, pero hubo un error al enviar el correo: {message}"

                except json.JSONDecodeError:
                    final_response = "La IA intentó enviar el requerimiento, pero hubo un error en el formato de los datos. Por favor, intenta de nuevo."
                except Exception as e:
                    final_response = f"Ocurrió un error inesperado al procesar tu requerimiento: {str(e)}"

                bot_response = final_response
            # --- End of new logic ---
            
            # Detectar si la respuesta es un mensaje de error
            is_error_response = any([
                'Lo siento' in bot_response,
                'Error' in bot_response,
                'error' in bot_response,
                'intenta de nuevo' in bot_response,
                'no se pudo' in bot_response
            ])
            
            # Determinar si el error es reintenTable
            retryable = any([
                'tardó mucho' in bot_response,
                'no se pudo establecer conexión' in bot_response,
                'problema de red' in bot_response,
                'varios intentos' in bot_response,
                'experimenta problemas' in bot_response,
                'carga del servidor' in bot_response
            ])
            
            # Guardar respuesta del chatbot si el usuario está autenticado
            if request.user.is_authenticated:
                bot_chat_message = ChatMessage.objects.create(
                    user=request.user,
                    message=bot_response,
                    is_user_message=False
                )
                # Devolver el ID y timestamp del mensaje del bot
                return JsonResponse({
                    'response': bot_response, 
                    'bot_message_id': bot_chat_message.id,
                    'bot_message_timestamp': bot_chat_message.timestamp.isoformat(),
                    'is_error': is_error_response,
                    'retryable': retryable
                })
            else:
                return JsonResponse({
                    'response': bot_response,
                    'is_error': is_error_response,
                    'retryable': retryable
                })
        except TimeoutError:
            logging.error('Timeout ejecutando la llamada a OpenAI')
            return JsonResponse({
                'response': 'Lo siento, la solicitud tardó demasiado tiempo. El servidor está bajo mucha carga. Por favor, intenta de nuevo.',
                'error_type': 'timeout',
                'retryable': True
            }, status=408)
        except Exception as e:
            logging.exception('Error obteniendo respuesta del bot:')
            return JsonResponse({
                'response': 'Lo siento, ocurrió un error inesperado en el servidor. Por favor, intenta de nuevo.',
                'error_type': 'internal_error',
                'retryable': True
            }, status=500)
    else:
        # Obtener la configuración activa para el contexto de la plantilla
        config = get_openai_config()
        return render(request, 'app/index.html', {'config': config})

def admin_login_redirect(request):
    return redirect('app:login')

class CustomLoginView(LoginView):
    template_name = 'app/login.html'
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # Customization.objects.first() es seguro porque el modelo lo fuerza a ser un singleton.
        context['customization'] = Customization.objects.first()
        return context

def logout_view(request):
    logout(request)
    return redirect('app:login')

def is_superuser(user):
    return user.is_superuser

@login_required
@user_passes_test(is_superuser)
def user_list_view(request):
    users = User.objects.all()
    return render(request, 'app/admin_user_list.html', {'users': users})

@login_required
@user_passes_test(is_superuser)
def user_conversation_view(request, user_id):
    target_user = get_object_or_404(User, id=user_id)
    messages = ChatMessage.objects.filter(user=target_user).order_by('timestamp')
    return render(request, 'app/admin_user_conversation.html', {'target_user': target_user, 'messages': messages})

@csrf_exempt # Considerar CSRF si es una aplicación web completa y no una API interna
@login_required # Solo usuarios autenticados pueden dar feedback
def record_feedback(request):
    if request.method == 'POST':
        try:
            data = json.loads(request.body.decode('utf-8'))
            message_id = data.get('message_id')
            feedback_value = data.get('feedback') # True para like, False para dislike

            if message_id is None or feedback_value is None:
                return JsonResponse({'error': 'Faltan message_id o feedback'}, status=400)

            # Asegurarse que el mensaje existe y pertenece al usuario actual y es un mensaje del bot
            message_to_update = ChatMessage.objects.get(
                id=message_id, 
                user=request.user, 
                is_user_message=False # Solo se da feedback a mensajes del bot
            )
            
            message_to_update.feedback = bool(feedback_value)
            message_to_update.save()
            
            return JsonResponse({'status': 'success', 'message': 'Feedback guardado'})
        except ChatMessage.DoesNotExist:
            return JsonResponse({'error': 'Mensaje no encontrado o no autorizado'}, status=404)
        except Exception as e:
            logger.error(f"Error al guardar feedback: {str(e)}")
            return JsonResponse({'error': 'Error interno al procesar el feedback'}, status=500)
    return JsonResponse({'error': 'Método no permitido'}, status=405)


@login_required
@user_passes_test(is_superuser)
@require_POST # Ensure this view only accepts POST requests
def delete_user_chat_view(request, user_id):
    """
    Deletes all chat messages for a specific user.
    """
    target_user = get_object_or_404(User, pk=user_id)
    try:
        # Delete all messages associated with this user
        ChatMessage.objects.filter(user=target_user).delete()
        # Return a JSON response indicating success
        return JsonResponse({'status': 'success', 'message': f"Todas las conversaciones del usuario '{target_user.username}' han sido eliminadas."})
    except Exception as e:
        logger.error(f"Error al eliminar el chat para el usuario {user_id}: {e}")
        # Return a JSON response indicating failure
        return JsonResponse({'status': 'error', 'message': str(e)}, status=500)

@csrf_exempt
@require_POST
def transcribe_audio_view(request):
    """
    Vista para transcribir audio usando la API de OpenAI (Whisper).
    Recibe un archivo de audio y devuelve la transcripción como texto.
    """
    logger.info(f"Petición de transcripción recibida desde {request.META.get('REMOTE_ADDR', 'unknown')}")
    logger.info(f"Headers: {dict(request.headers)}")

    try:
        # Verificar que se haya enviado un archivo
        if 'audio' not in request.FILES:
            logger.warning("No se encontró el archivo 'audio' en la petición")
            return JsonResponse({'error': 'No se encontró el archivo de audio'}, status=400)

        audio_file = request.FILES['audio']
        logger.info(f"Archivo de audio recibido: {audio_file.name}, tamaño: {audio_file.size} bytes, tipo: {audio_file.content_type}")

        # Verificar que el archivo no esté vacío
        if audio_file.size == 0:
            return JsonResponse({'error': 'El archivo de audio está vacío'}, status=400)

        # Verificar el tipo de archivo (debe ser audio)
        if not audio_file.content_type.startswith('audio/'):
            return JsonResponse({'error': 'El archivo debe ser un archivo de audio'}, status=400)

        # Verificar tamaño del archivo (máximo 25MB para OpenAI)
        if audio_file.size > 25 * 1024 * 1024:
            return JsonResponse({'error': 'El archivo de audio es demasiado grande (máximo 25MB)'}, status=400)

        # Crear un archivo temporal para el audio
        with tempfile.NamedTemporaryFile(delete=False, suffix='.webm') as temp_file:
            for chunk in audio_file.chunks():
                temp_file.write(chunk)
            temp_audio_path = temp_file.name

        logger.info(f"Archivo temporal creado: {temp_audio_path}")

        try:
            # URL para transcripción de audio de OpenAI
            OPENAI_AUDIO_URL = 'https://api.openai.com/v1/audio/transcriptions'

            headers = {
                'Authorization': f'Bearer {settings.OPENAI_API_KEY}',
            }

            # Preparar los datos del formulario
            # Necesitamos enviar el archivo directamente, no como base64
            with open(temp_audio_path, 'rb') as audio_file:
                files = {
                    'file': (temp_audio_path, audio_file, 'audio/webm'),
                }
                data = {
                    'model': 'whisper-1',
                    'language': 'es',
                    'response_format': 'json'
                }

                logger.info("Enviando petición de transcripción a OpenAI...")
                response = requests.post(
                    OPENAI_AUDIO_URL,
                    headers=headers,
                    files=files,
                    data=data
                )

            logger.info(f'Respuesta de OpenAI Audio: {response.status_code}')

            if response.status_code == 200:
                data = response.json()
                transcribed_text = data.get('text', '').strip()
                logger.info(f"Texto transcrito: '{transcribed_text}'")

                if not transcribed_text:
                    return JsonResponse({'error': 'No se pudo transcribir el audio'}, status=500)

                return JsonResponse({'text': transcribed_text})
            else:
                logger.error(f'Error OpenAI Audio: {response.status_code} {response.text}')
                try:
                    err_json = response.json()
                    user_msg = err_json.get('error', {}).get('message')
                    if user_msg:
                        return JsonResponse({'error': f'Error de OpenAI: {user_msg}'}, status=400)
                except Exception:
                    pass
                return JsonResponse({'error': 'Error al procesar audio con IA'}, status=500)

        except Exception as e:
            logger.exception(f"Error procesando audio: {str(e)}")
            return JsonResponse({'error': f'Error al procesar audio: {str(e)}'}, status=500)

        finally:
            # Limpiar el archivo temporal
            try:
                os.unlink(temp_audio_path)
                logger.info(f"Archivo temporal eliminado: {temp_audio_path}")
            except Exception as e:
                logger.warning(f"Error al eliminar archivo temporal: {e}")

    except Exception as e:
        logger.exception(f"Error general en transcripción de audio: {str(e)}")
        return JsonResponse({'error': 'Error interno al procesar el audio'}, status=500)
