from django.contrib import admin
from django.urls import path, reverse, include
from django.shortcuts import resolve_url, redirect
from django.contrib.auth import views as auth_views, logout
from django.conf import settings
from django.http import HttpResponseRedirect
from django.template.response import TemplateResponse
from django.contrib import messages
from django.utils.translation import gettext_lazy as _
from customization.models import Customization
from .metrics_utils import create_metrics_dashboard
import logging

logger = logging.getLogger(__name__)

class CustomAdminSite(admin.AdminSite):
    site_header = 'Panel de administracion del Chatbot'
    site_title = 'Panel de administracion'
    index_title = 'Bienvenido al Panel de administracion'

    def get_urls(self):
        """
        Agregamos la URL de metricas al admin personalizado
        """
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
        """
        Vista del dashboard de metricas
        """
        if not request.user.is_superuser:
            messages.error(request, 'No tienes permisos para ver esta página.')
            return redirect('admin:index')
        
        # Importar aqui para evitar dependencias circulares
        from .models import ChatMessage
        from datetime import datetime
        from django.utils import timezone
        
        context = {
            **self.each_context(request),
            'title': 'Metricas del Chatbot',
            'opts': ChatMessage._meta,
            'has_permission': self.has_permission(request),
        }
        
        # Obtener fechas de los parámetros GET
        start_date_str = request.GET.get('start_date')
        end_date_str = request.GET.get('end_date')
        
        start_date = None
        end_date = None
        
        # Convertir las fechas de string a objetos date
        try:
            if start_date_str:
                start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date()
            if end_date_str:
                end_date = datetime.strptime(end_date_str, '%Y-%m-%d').date()
        except (ValueError, TypeError) as e:
            messages.warning(request, f'Formato de fecha inválido. Usando fechas por defecto.')
        
        # Obtener los datos del dashboard con los filtros de fecha
        try:
            metrics = create_metrics_dashboard(start_date=start_date, end_date=end_date)
            
            # Asegurarse de que los campos necesarios existan
            if 'has_data' not in metrics:
                metrics['has_data'] = False
            if 'message' not in metrics:
                metrics['message'] = 'No hay datos disponibles'
            
            context.update(metrics)
            
            # Agregar las fechas al contexto
            context['start_date'] = start_date_str if start_date_str else ''
            context['end_date'] = end_date_str if end_date_str else ''
            
        except Exception as e:
            import traceback
            logger.error(f"Error al cargar las metricas: {str(e)}\n{traceback.format_exc()}")
            messages.error(request, f'Error al cargar las metricas: {str(e)}')
            context['has_data'] = False
            context['message'] = f'Error al cargar las metricas: {str(e)}'
        
        return TemplateResponse(
            request,
            'admin/metrics_dashboard.html',
            context,
        )

    def login(self, request, extra_context=None):
        customization = Customization.objects.first()
        login_template = 'admin/login.html'
        
        # Redirigir si el usuario ya está autenticado
        if request.user.is_authenticated:
            return HttpResponseRedirect(self.index_url)
            
        login_url = resolve_url(settings.LOGIN_URL)
        if request.path == login_url:
            # Si estamos en la URL de login correcta, renderizar la plantilla
            context = {'customization': customization}
            if hasattr(request, 'user') and request.user.is_authenticated:
                context['show_metrics_link'] = request.user.is_superuser
            return auth_views.LoginView.as_view(template_name=login_template, extra_context=context)(request)
        else:
            # Redirigir a la URL de login correcta
            return HttpResponseRedirect(login_url)
            
    def index(self, request, extra_context=None):
        """
        Muestra la página principal del admin.
        """
        extra_context = extra_context or {}
        extra_context['show_metrics_link'] = request.user.is_superuser
        return super().index(request, extra_context=extra_context)

    def logout(self, request, extra_context=None):
        logout(request)
        login_url = reverse(f'{self.name}:login')
        return HttpResponseRedirect(login_url)
        
    # Eliminado: Ya no agregamos metricas duplicadas en la barra lateral
    # La opcion unica de metricas se maneja en admin.py

# Crear la instancia del admin personalizado
custom_admin_site = CustomAdminSite(name='custom_admin')