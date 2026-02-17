from django.urls import path
from . import views
from . import knowledge_views
from . import user_document_views

app_name = 'app'

urlpatterns = [
    path('', views.home, name='home'),
    path('login/', views.CustomLoginView.as_view(), name='login'),
    path('logout/', views.logout_view, name='logout'),
    # URLs para ver conversaciones (movidas fuera del prefijo /admin/)
    path('chat-admin/conversaciones/', views.user_list_view, name='admin_user_list'),
    path('chat-admin/conversaciones/usuario/<int:user_id>/', views.user_conversation_view, name='admin_user_conversation'),
    path('chat-admin/conversaciones/usuario/<int:user_id>/eliminar/', views.delete_user_chat_view, name='admin_delete_user_chat'),
    path('transcribe_audio/', views.transcribe_audio_view, name='transcribe_audio'),
    # URL para registrar feedback
    path('feedback/', views.record_feedback, name='record_feedback'),
    
    # URLs para gestión de documentos de conocimiento (AJAX)
    path('knowledge/upload/', knowledge_views.upload_knowledge_document, name='upload_knowledge_document'),
    path('knowledge/delete/<int:document_id>/', knowledge_views.delete_knowledge_document, name='delete_knowledge_document'),
    path('knowledge/toggle/<int:document_id>/', knowledge_views.toggle_knowledge_document, name='toggle_knowledge_document'),
    path('knowledge/list/<int:config_id>/', knowledge_views.get_knowledge_documents, name='get_knowledge_documents'),
    path('knowledge/text/<int:document_id>/', knowledge_views.get_document_text, name='get_document_text'),
    path('knowledge/download/<int:document_id>/', knowledge_views.download_knowledge_document, name='download_knowledge_document'),
    
    # URLs para gestión de documentos personales de usuarios (AJAX)
    path('user-documents/upload/', user_document_views.upload_user_document, name='upload_user_document'),
    path('user-documents/delete/<int:document_id>/', user_document_views.delete_user_document, name='delete_user_document'),
    path('user-documents/toggle/<int:document_id>/', user_document_views.toggle_user_document, name='toggle_user_document'),
    path('user-documents/list/<int:user_id>/', user_document_views.get_user_documents, name='get_user_documents'),
    path('user-documents/text/<int:document_id>/', user_document_views.get_user_document_text, name='get_user_document_text'),
    path('user-documents/download/<int:document_id>/', user_document_views.download_user_document, name='download_user_document'),
]
