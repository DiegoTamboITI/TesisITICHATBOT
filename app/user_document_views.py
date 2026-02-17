"""
Vistas para manejo de documentos personales de usuarios via AJAX
"""

from django.http import JsonResponse, FileResponse
from django.views.decorators.http import require_POST, require_http_methods
from django.views.decorators.csrf import csrf_exempt
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.models import User
from .models import UserDocument
from .document_processor import extract_text_from_file
import logging
import json
import os

logger = logging.getLogger(__name__)

# Tamaño máximo de archivo: 25 MB
MAX_FILE_SIZE = 25 * 1024 * 1024

# Extensiones permitidas
ALLOWED_EXTENSIONS = {
    'pdf', 'docx', 'doc', 'txt', 'xlsx', 'xls', 'csv',
    'jpg', 'jpeg', 'png'
}


@staff_member_required
@require_POST
def upload_user_document(request):
    """
    Endpoint AJAX para subir documentos personales de usuario
    """
    try:
        # Verificar que se envió un archivo
        if 'file' not in request.FILES:
            return JsonResponse({
                'success': False,
                'error': 'No se envió ningún archivo'
            }, status=400)
        
        file = request.FILES['file']
        user_id = request.POST.get('user_id')
        title = request.POST.get('title', '').strip()
        description = request.POST.get('description', '').strip()
        
        # Validar user_id
        if not user_id:
            return JsonResponse({
                'success': False,
                'error': 'ID de usuario no proporcionado'
            }, status=400)
        
        try:
            user = User.objects.get(id=user_id)
        except User.DoesNotExist:
            return JsonResponse({
                'success': False,
                'error': 'Usuario no encontrado'
            }, status=404)
        
        # Validar tamaño del archivo
        if file.size > MAX_FILE_SIZE:
            return JsonResponse({
                'success': False,
                'error': f'El archivo es demasiado grande. Máximo: {MAX_FILE_SIZE / (1024*1024):.0f} MB'
            }, status=400)
        
        # Validar extensión
        file_extension = file.name.split('.')[-1].lower()
        if file_extension not in ALLOWED_EXTENSIONS:
            return JsonResponse({
                'success': False,
                'error': f'Tipo de archivo no permitido. Extensiones válidas: {", ".join(ALLOWED_EXTENSIONS)}'
            }, status=400)
        
        # Si no se proporciona título, usar nombre del archivo
        if not title:
            title = file.name
        
        # Crear documento
        document = UserDocument(
            user=user,
            file=file,
            title=title,
            description=description,
            processing_status='processing'
        )
        document.save()
        
        # Procesar archivo y extraer texto
        try:
            extracted_text, error_message = extract_text_from_file(
                document.file.file,
                document.file_type
            )
            
            if error_message:
                document.processing_status = 'error'
                document.error_message = error_message
                document.extracted_text = ""
            else:
                document.processing_status = 'completed'
                document.extracted_text = extracted_text
                document.error_message = ""
            
            document.save()
            
            return JsonResponse({
                'success': True,
                'document': {
                    'id': document.id,
                    'title': document.title,
                    'description': document.description,
                    'file_type': document.get_file_type_display(),
                    'file_size': document.get_file_size_display(),
                    'is_active': document.is_active,
                    'uploaded_at': document.uploaded_at.strftime('%d/%m/%Y %H:%M'),
                    'processing_status': document.get_processing_status_display(),
                    'error_message': document.error_message,
                    'has_text': bool(document.extracted_text),
                    'text_preview': document.extracted_text[:200] + '...' if len(document.extracted_text) > 200 else document.extracted_text
                }
            })
        
        except Exception as e:
            logger.exception("Error procesando documento de usuario")
            document.processing_status = 'error'
            document.error_message = f"Error al procesar: {str(e)}"
            document.save()
            
            return JsonResponse({
                'success': False,
                'error': f'Error al procesar documento: {str(e)}'
            }, status=500)
    
    except Exception as e:
        logger.exception("Error en upload_user_document")
        return JsonResponse({
            'success': False,
            'error': f'Error al subir documento: {str(e)}'
        }, status=500)


@staff_member_required
@require_http_methods(["DELETE"])
def delete_user_document(request, document_id):
    """
    Endpoint AJAX para eliminar un documento personal
    """
    try:
        try:
            document = UserDocument.objects.get(id=document_id)
        except UserDocument.DoesNotExist:
            return JsonResponse({
                'success': False,
                'error': 'Documento no encontrado'
            }, status=404)
        
        # Eliminar archivo físico
        if document.file:
            try:
                if os.path.isfile(document.file.path):
                    os.remove(document.file.path)
            except Exception as e:
                logger.warning(f"No se pudo eliminar archivo físico: {e}")
        
        # Eliminar registro
        document.delete()
        
        return JsonResponse({
            'success': True,
            'message': 'Documento eliminado correctamente'
        })
    
    except Exception as e:
        logger.exception("Error en delete_user_document")
        return JsonResponse({
            'success': False,
            'error': f'Error al eliminar: {str(e)}'
        }, status=500)


@staff_member_required
@require_POST
def toggle_user_document(request, document_id):
    """
    Endpoint AJAX para activar/desactivar un documento personal
    """
    try:
        try:
            document = UserDocument.objects.get(id=document_id)
        except UserDocument.DoesNotExist:
            return JsonResponse({
                'success': False,
                'error': 'Documento no encontrado'
            }, status=404)
        
        # Toggle estado
        document.is_active = not document.is_active
        document.save()
        
        return JsonResponse({
            'success': True,
            'is_active': document.is_active,
            'message': f'Documento {"activado" if document.is_active else "desactivado"}'
        })
    
    except Exception as e:
        logger.exception("Error en toggle_user_document")
        return JsonResponse({
            'success': False,
            'error': f'Error al cambiar estado: {str(e)}'
        }, status=500)


@staff_member_required
def get_user_documents(request, user_id):
    """
    Endpoint AJAX para obtener la lista de documentos de un usuario
    """
    try:
        try:
            user = User.objects.get(id=user_id)
        except User.DoesNotExist:
            return JsonResponse({
                'success': False,
                'error': 'Usuario no encontrado'
            }, status=404)
        
        documents = UserDocument.objects.filter(user=user).order_by('-uploaded_at')
        
        documents_data = []
        for doc in documents:
            documents_data.append({
                'id': doc.id,
                'title': doc.title,
                'description': doc.description,
                'file_type': doc.get_file_type_display(),
                'file_size': doc.get_file_size_display(),
                'is_active': doc.is_active,
                'uploaded_at': doc.uploaded_at.strftime('%d/%m/%Y %H:%M'),
                'processing_status': doc.get_processing_status_display(),
                'error_message': doc.error_message,
                'has_text': bool(doc.extracted_text),
                'text_preview': doc.extracted_text[:200] + '...' if len(doc.extracted_text) > 200 else doc.extracted_text
            })
        
        return JsonResponse({
            'success': True,
            'documents': documents_data
        })
    
    except Exception as e:
        logger.exception("Error en get_user_documents")
        return JsonResponse({
            'success': False,
            'error': f'Error al obtener documentos: {str(e)}'
        }, status=500)


@staff_member_required
def get_user_document_text(request, document_id):
    """
    Endpoint para obtener el texto completo extraído de un documento
    """
    try:
        try:
            document = UserDocument.objects.get(id=document_id)
        except UserDocument.DoesNotExist:
            return JsonResponse({
                'success': False,
                'error': 'Documento no encontrado'
            }, status=404)
        
        return JsonResponse({
            'success': True,
            'document': {
                'id': document.id,
                'title': document.title,
                'extracted_text': document.extracted_text,
                'processing_status': document.get_processing_status_display(),
                'error_message': document.error_message
            }
        })
    
    except Exception as e:
        logger.exception("Error en get_user_document_text")
        return JsonResponse({
            'success': False,
            'error': f'Error al obtener texto: {str(e)}'
        }, status=500)


@staff_member_required
def download_user_document(request, document_id):
    """
    Endpoint para descargar el archivo original del documento
    """
    try:
        try:
            document = UserDocument.objects.get(id=document_id)
        except UserDocument.DoesNotExist:
            return JsonResponse({
                'success': False,
                'error': 'Documento no encontrado'
            }, status=404)
        
        # Verificar que el archivo existe
        if not document.file or not document.file.name:
            return JsonResponse({
                'success': False,
                'error': 'Archivo no disponible'
            }, status=404)
        
        try:
            file_path = document.file.path
            
            if not os.path.exists(file_path):
                return JsonResponse({
                    'success': False,
                    'error': 'Archivo no encontrado en el servidor'
                }, status=404)
            
            # Obtener nombre original del archivo
            filename = os.path.basename(document.file.name)
            
            # Abrir archivo y crear respuesta
            file_handle = open(file_path, 'rb')
            response = FileResponse(file_handle, as_attachment=True, filename=filename)
            
            # Agregar headers apropiados
            response['Content-Disposition'] = f'attachment; filename="{filename}"'
            
            return response
            
        except Exception as e:
            logger.exception(f"Error abriendo archivo: {e}")
            return JsonResponse({
                'success': False,
                'error': 'Error al abrir el archivo'
            }, status=500)
    
    except Exception as e:
        logger.exception("Error en download_user_document")
        return JsonResponse({
            'success': False,
            'error': f'Error al descargar: {str(e)}'
        }, status=500)
