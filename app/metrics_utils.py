import plotly.graph_objects as go
from plotly.subplots import make_subplots
from django.db.models import Count, Q, F, ExpressionWrapper, FloatField, Case, When, Value
from django.db.models.functions import TruncDate, TruncHour, TruncDay, TruncMonth
from datetime import datetime, timedelta, date
from .models import ChatMessage, OpenAIConfig, FAQ

def get_usage_metrics(start_date=None, end_date=None):
    """
    Obtiene metricas de uso del chatbot
    
    Args:
        start_date (date/datetime, optional): Fecha de inicio para el filtrado. 
            Si es None, se usan los ultimos 30 dias.
        end_date (date/datetime, optional): Fecha de fin para el filtrado. 
            Si es None, se usa la fecha actual.
    """
    try:
        from django.utils import timezone
        from datetime import datetime as dt
        
        # Establecer fechas por defecto si no se proporcionan
        if end_date is None:
            end_date = timezone.now()
        elif not timezone.is_aware(end_date):
            # Si es date o datetime naive, convertirlo a timezone-aware
            if hasattr(end_date, 'date') and not hasattr(end_date, 'hour'):
                # Es un date, convertirlo a datetime al final del dia
                end_date = timezone.make_aware(dt.combine(end_date, dt.max.time()))
            else:
                # Es un datetime naive
                end_date = timezone.make_aware(end_date)
        
        if start_date is None:
            start_date = end_date - timedelta(days=30)
        elif not timezone.is_aware(start_date):
            # Si es date o datetime naive, convertirlo a timezone-aware
            if hasattr(start_date, 'date') and not hasattr(start_date, 'hour'):
                # Es un date, convertirlo a datetime al inicio del dia
                start_date = timezone.make_aware(dt.combine(start_date, dt.min.time()))
            else:
                # Es un datetime naive
                start_date = timezone.make_aware(start_date)
        
        print(f"Obteniendo metricas desde {start_date} hasta {end_date}...")
        
        # Asegurarse de que las fechas sean objetos date para el filtro
        start_date_date = start_date.date() if hasattr(start_date, 'date') else start_date
        end_date_date = end_date.date() if hasattr(end_date, 'date') else end_date
        
        # Crear un queryset base con el filtro de fechas
        base_queryset = ChatMessage.objects.filter(
            timestamp__date__range=(start_date_date, end_date_date)
        )
        
        # Mensajes por dia
        from django.db.models.functions import TruncDate
        
        # Obtener mensajes por dia
        messages_data = (
            base_queryset
            .annotate(date=TruncDate('timestamp'))
            .values('date')
            .annotate(
                total=Count('id'),
                user_messages=Count('id', filter=Q(is_user_message=True)),
                bot_messages=Count('id', filter=Q(is_user_message=False))
            )
            .order_by('date')
        )
        
        # Convertir los resultados a una lista de diccionarios
        daily_messages = list(messages_data)
        
        # Si no hay datos, devolver una lista vacia
        if not daily_messages:
            print("No se encontraron mensajes diarios en el rango de fechas")
        else:
            print(f"Se encontraron {len(daily_messages)} dias con mensajes")
        
        # Usuarios activos por dia
        active_users_data = (
            base_queryset
            .annotate(date=TruncDate('timestamp'))
            .values('date')
            .annotate(count=Count('user_id', distinct=True))
            .order_by('date')
        )
        active_users = list(active_users_data)
        
        if not active_users:
            print("No se encontraron datos de usuarios activos en el rango de fechas")
        else:
            print(f"Datos de usuarios activos para {len(active_users)} dias")
        
        # Feedback de los mensajes - Solo para el rango de fechas seleccionado
        # aqui feedback_queryset = base_queryset.exclude(feedback__isnull=True)
        feedback_queryset = base_queryset.filter(is_user_message=False).exclude(feedback__isnull=True)
        feedback_stats = {
            'total': int(feedback_queryset.count() or 0),
            'positive': int(feedback_queryset.filter(feedback=True).count() or 0),
            'negative': int(feedback_queryset.filter(feedback=False).count() or 0)
        }
        
        print(f"Estadisticas de feedback: {feedback_stats}")
        
        # Mensajes por hora del dia (promedio)
        from django.db.models.functions import ExtractHour
        
        hourly_data = base_queryset.annotate(
            hour=ExtractHour('timestamp')
        ).values('hour').annotate(
            count=Count('id')
        ).order_by('hour')
        
        # Calcular el promedio por hora
        hourly_avg = [0] * 24
        for entry in hourly_data:
            hour = entry['hour']
            count = entry['count']
            hourly_avg[hour] = count
        
        # Calcular el total de dias para promediar
        days = (end_date_date - start_date_date).days + 1
        if days > 0:
            hourly_avg = [round(count / days, 2) for count in hourly_avg]
        
        # Crear el diccionario de resultados
        result = {
            'daily_messages': daily_messages,
            'active_users': active_users,
            'feedback_stats': feedback_stats,
            'hourly_avg': hourly_avg,
            'start_date': start_date,
            'end_date': end_date,
            'total_days': days
        }
        
        return result
        
    except Exception as e:
        import traceback
        print(f"Error en get_usage_metrics: {str(e)}")
        print(traceback.format_exc())
        return None

def create_daily_metrics_graph(metrics):
    """
    Crea un grafico de metricas diarias
    
    Args:
        metrics (dict): Diccionario con las metricas de uso
        
    Returns:
        str: HTML del grafico generado con Plotly
    """
    try:
        if not metrics or 'daily_messages' not in metrics or not metrics['daily_messages']:
            return None
            
        daily_messages = metrics['daily_messages']
        active_users = metrics.get('active_users', [])
        
        # Crear figura con dos ejes y
        fig = make_subplots(specs=[[{"secondary_y": True}]])
        
        # Agregar barras para mensajes
        dates = [entry['date'] for entry in daily_messages]
        total_messages = [entry['total'] for entry in daily_messages]
        user_messages = [entry['user_messages'] for entry in daily_messages]
        bot_messages = [entry['bot_messages'] for entry in daily_messages]
        
        # Barras apiladas para mensajes de usuario y bot
        fig.add_trace(
            go.Bar(
                x=dates,
                y=user_messages,
                name='Mensajes de Usuarios',
                marker_color='#3498db',
                opacity=0.8
            ),
            secondary_y=False
        )
        
        fig.add_trace(
            go.Bar(
                x=dates,
                y=bot_messages,
                name='Respuestas del Bot',
                marker_color='#2ecc71',
                opacity=0.8
            ),
            secondary_y=False
        )
        
        # Linea para usuarios activos
        if active_users:
            active_dates = [entry['date'] for entry in active_users]
            active_counts = [entry['count'] for entry in active_users]
            
            fig.add_trace(
                go.Scatter(
                    x=active_dates,
                    y=active_counts,
                    name='Usuarios Activos',
                    line=dict(color='#e74c3c', width=3),
                    mode='lines+markers',
                    yaxis='y2'
                ),
                secondary_y=True
            )
        
        # Actualizar diseño
        fig.update_layout(
            title='Actividad Diaria del Chatbot',
            xaxis_title='Fecha',
            yaxis_title='Numero de Mensajes',
            yaxis2=dict(
                title='Usuarios Activos',
                overlaying='y',
                side='right',
                showgrid=False
            ),
            barmode='stack',
            plot_bgcolor='white',
            paper_bgcolor='white',
            font=dict(family="Arial", size=12, color="#2c3e50"),
            legend=dict(
                orientation="h",
                yanchor="bottom",
                y=1.02,
                xanchor="right",
                x=1
            ),
            margin=dict(l=50, r=50, t=80, b=50),
            hovermode='x unified'
        )
        
        # Convertir a HTML
        graph_html = fig.to_html(full_html=False, include_plotlyjs='cdn')
        return graph_html
        
    except Exception as e:
        import traceback
        print(f"Error en create_daily_metrics_graph: {str(e)}")
        print(traceback.format_exc())
        return None

def create_feedback_graph(feedback_stats):
    """
    Crea un grafico de feedback
    
    Args:
        feedback_stats (dict): Estadisticas de feedback
        
    Returns:
        str: HTML del grafico generado con Plotly
    """
    try:
        if not feedback_stats or 'total' not in feedback_stats or feedback_stats['total'] == 0:
            return None
        
        labels = ['Positivo', 'Negativo']
        values = [feedback_stats['positive'], feedback_stats['negative']]
        
        # Colores para el grafico
        colors = ['#2ecc71', '#e74c3c']
        
        # Crear grafico de dona
        fig = go.Figure(data=[go.Pie(
            labels=labels,
            values=values,
            hole=.5,
            marker_colors=colors,
            textinfo='label+percent',
            insidetextorientation='radial',
            hoverinfo='label+value+percent',
            textfont=dict(size=14, color='white'),
            textposition='inside'
        )])
        
        # Actualizar diseño
        fig.update_layout(
            title='Distribucion de Feedback',
            showlegend=False,
            plot_bgcolor='white',
            paper_bgcolor='white',
            font=dict(family="Arial", size=12, color="#2c3e50"),
            margin=dict(l=20, r=20, t=60, b=20),
            height=300
        )
        
        # Convertir a HTML
        graph_html = fig.to_html(full_html=False, include_plotlyjs='cdn')
        return graph_html
        
    except Exception as e:
        import traceback
        print(f"Error en create_feedback_graph: {str(e)}")
        print(traceback.format_exc())
        return None

def create_hourly_usage_graph(hourly_data, start_date=None, end_date=None):
    """
    Crea un grafico de uso por hora del dia
    
    Args:
        hourly_data (list): Lista con el promedio de mensajes por hora
        start_date (datetime, optional): Fecha de inicio para el titulo
        end_date (datetime, optional): Fecha de fin para el titulo
        
    Returns:
        str: HTML del grafico generado con Plotly
    """
    try:
        if not hourly_data or not any(hourly_data):
            return None
            
        # Crear etiquetas de horas (0-23)
        hours = list(range(24))
        hour_labels = [f"{h:02d}:00" for h in hours]
        
        # Crear el grafico de barras
        fig = go.Figure()
        
        fig.add_trace(go.Bar(
            x=hour_labels,
            y=hourly_data,
            name='Mensajes por hora',
            marker_color='#9b59b6',
            opacity=0.8,
            hovertemplate='Hora: %{x}<br>Promedio: %{y:.2f} mensajes<extra></extra>'
        ))
        
        # Calcular el rango de fechas para el titulo
        date_range = ""
        if start_date and end_date:
            start_str = start_date.strftime('%d/%m/%Y')
            end_str = end_date.strftime('%d/%m/%Y')
            date_range = f" ({start_str} - {end_str})"
        
        # Actualizar diseño
        fig.update_layout(
            title=f'Actividad Promedio por Hora{date_range}',
            xaxis_title='Hora del Dia',
            yaxis_title='Promedio de Mensajes',
            plot_bgcolor='white',
            paper_bgcolor='white',
            font=dict(family="Arial", size=12, color="#2c3e50"),
            xaxis=dict(
                tickmode='array',
                tickvals=hour_labels[::2],
                ticktext=hour_labels[::2],
                tickangle=45
            ),
            margin=dict(l=50, r=20, t=60, b=80),
            hovermode='x',
            height=400
        )
        
        # Convertir a HTML
        graph_html = fig.to_html(full_html=False, include_plotlyjs='cdn')
        return graph_html
        
    except Exception as e:
        import traceback
        print(f"Error en create_hourly_usage_graph: {str(e)}")
        print(traceback.format_exc())
        return None

def get_user_metrics(start_date=None, end_date=None):
    """
    Obtiene metricas detalladas por usuario
    
    Args:
        start_date (date/datetime, optional): Fecha de inicio para el filtrado
        end_date (date/datetime, optional): Fecha de fin para el filtrado
        
    Returns:
        dict: Diccionario con metricas por usuario
    """
    from django.db.models import Count, Case, When, F, FloatField, Q
    from django.db.models.functions import TruncDate
    from django.contrib.auth import get_user_model
    
    # Obtener todos los usuarios que han enviado mensajes
    User = get_user_model()
    
    # Crear el queryset base con filtro de fechas si se proporcionan
    base_query = ChatMessage.objects.all()
    
    if start_date:
        base_query = base_query.filter(timestamp__date__gte=start_date)
    if end_date:
        base_query = base_query.filter(timestamp__date__lte=end_date)
    
    # Obtener estadisticas por usuario
    user_stats = (
        base_query
        .values('user__id', 'user__username', 'user__first_name', 'user__last_name')
        .annotate(
            total_messages=Count('id'),
            user_messages=Count('id', filter=Q(is_user_message=True)),
            bot_messages=Count('id', filter=Q(is_user_message=False)),
            positive_feedback=Count('id', filter=Q(is_user_message=False, feedback=True)),
            negative_feedback=Count('id', filter=Q(is_user_message=False, feedback=False)),
            avg_message_length=Case(
                When(user_messages=0, then=0.0),
                default=1.0 * F('total_messages') / F('user_messages'),
                output_field=FloatField()
            )
        )
        .order_by('-total_messages')
    )
    
    # Formatear los resultados
    users_data = []
    for stat in user_stats:
        user_data = {
            'id': stat['user__id'],
            'username': stat['user__username'],
            'full_name': f"{stat['user__first_name'] or ''} {stat['user__last_name'] or ''}".strip() or stat['user__username'],
            'total_messages': stat['total_messages'],
            'user_messages': stat['user_messages'],
            'bot_messages': stat['bot_messages'],
            'positive_feedback': stat['positive_feedback'],
            'negative_feedback': stat['negative_feedback'],
            'feedback_ratio': (
                stat['positive_feedback'] / (stat['positive_feedback'] + stat['negative_feedback']) 
                if (stat['positive_feedback'] + stat['negative_feedback']) > 0 else None
            ),
            'avg_message_length': stat['avg_message_length']
        }
        users_data.append(user_data)
    
    return users_data

def create_user_metrics_graph(users_data):
    """
    Crea un grafico de metricas por usuario
    
    Args:
        users_data (list): Lista de diccionarios con metricas por usuario
        
    Returns:
        str: HTML del grafico generado con Plotly
    """
    if not users_data:
        return None
    
    import plotly.graph_objects as go
    from plotly.subplots import make_subplots
    
    # Preparar datos para el grafico
    usernames = [user['full_name'] for user in users_data]
    user_messages = [user['user_messages'] for user in users_data]
    bot_messages = [user['bot_messages'] for user in users_data]
    
    # Crear figura con subtramas
    fig = make_subplots(
        rows=1, cols=2,
        subplot_titles=(
            'Mensajes por Usuario',
            'Feedback Global'
        ),
        column_widths=[0.65, 0.35],
        specs=[[{"type": "bar"}, {"type": "pie"}]],
        horizontal_spacing=0.15
    )
    
    # Grafico de barras para mensajes
    fig.add_trace(
        go.Bar(
            name='Mensajes del Usuario',
            x=usernames,
            y=user_messages,
            marker_color='#3498db',
            text=user_messages,
            textposition='auto',
            hovertemplate='%{x}<br>Mensajes enviados: %{y}<extra></extra>'
        ),
        row=1, col=1
    )
    
    fig.add_trace(
        go.Bar(
            name='Respuestas del Bot',
            x=usernames,
            y=bot_messages,
            marker_color='#2ecc71',
            text=bot_messages,
            textposition='auto',
            hovertemplate='%{x}<br>Respuestas recibidas: %{y}<extra></extra>'
        ),
        row=1, col=1
    )
    
    # Grafico de pastel para feedback
    total_positive = sum(user['positive_feedback'] for user in users_data)
    total_negative = sum(user['negative_feedback'] for user in users_data)
    
    if total_positive > 0 or total_negative > 0:
        fig.add_trace(
            go.Pie(
                labels=['Positivo', 'Negativo'],
                values=[total_positive, total_negative],
                marker_colors=['#27ae60', '#e74c3c'],
                hole=.5,
                textinfo='label+percent+value',
                textposition='inside',
                hovertemplate='<b>%{label}</b><br>Cantidad: %{value}<br>Porcentaje: %{percent}<extra></extra>'
            ),
            row=1, col=2
        )
    
    # Actualizar diseño
    fig.update_layout(
        title=dict(
            text='Metricas por Usuario',
            x=0.5,
            xanchor='center',
            font=dict(size=18, color='#2c3e50')
        ),
        barmode='group',
        showlegend=True,
        height=550,
        margin=dict(l=60, r=60, t=120, b=70),
        legend=dict(
            orientation='h',
            yanchor='top',
            y=-0.15,
            xanchor='center',
            x=0.35
        ),
        plot_bgcolor='white',
        paper_bgcolor='white'
    )
    
    # Actualizar anotaciones de los subtitulos
    fig.update_annotations(
        font=dict(size=14, color='#34495e')
    )
    
    # Configurar ejes
    fig.update_xaxes(title_text='Usuarios', row=1, col=1, tickangle=45)
    fig.update_yaxes(title_text='Numero de Mensajes', row=1, col=1)
    
    # Convertir a HTML
    return fig.to_html(full_html=False, include_plotlyjs='cdn')

def get_category_metrics(start_date=None, end_date=None):
    """
    Obtiene las categorias mas comunes de consultas con informacion de usuarios
    
    Args:
        start_date (date/datetime, optional): Fecha de inicio
        end_date (date/datetime, optional): Fecha de fin
    
    Returns:
        list: Lista de categorias con sus conteos y usuarios
    """
    try:
        from django.db.models import Count
        from django.contrib.auth import get_user_model
        User = get_user_model()
        
        # Filtrar mensajes de usuario con categoria
        queryset = ChatMessage.objects.filter(
            is_user_message=True
        ).exclude(
            Q(category__isnull=True) | Q(category='') | Q(category='sin categoria')
        )
        
        # Aplicar filtros de fecha si se proporcionan
        if start_date:
            start_date_date = start_date.date() if hasattr(start_date, 'date') else start_date
            queryset = queryset.filter(timestamp__date__gte=start_date_date)
        if end_date:
            end_date_date = end_date.date() if hasattr(end_date, 'date') else end_date
            queryset = queryset.filter(timestamp__date__lte=end_date_date)
        
        # Agrupar por categoria y contar
        category_data = (
            queryset
            .values('category')
            .annotate(count=Count('id'))
            .order_by('-count')[:15]  # Top 15 categorias
        )
        
        result = []
        total_messages = queryset.count()
        
        for cat in category_data:
            # Obtener usuarios unicos que tienen esta categoria
            users_with_category = (
                queryset.filter(category=cat['category'])
                .values('user__id', 'user__username', 'user__first_name', 'user__last_name')
                .annotate(user_count=Count('id'))
                .order_by('-user_count')
            )
            
            # Formatear informacion de usuarios
            users_list = []
            for user in users_with_category:
                full_name = f"{user['user__first_name'] or ''} {user['user__last_name'] or ''}".strip()
                if not full_name:
                    full_name = user['user__username']
                users_list.append({
                    'id': user['user__id'],
                    'name': full_name,
                    'count': user['user_count']
                })
            
            # Calcular porcentaje correcto (sobre total de mensajes con categoria)
            percentage = (cat['count'] / total_messages * 100) if total_messages > 0 else 0
            
            result.append({
                'category': cat['category'],
                'count': cat['count'],
                'percentage': round(percentage, 1),
                'users': users_list,
                'unique_users': len(users_list)
            })
        
        print(f"Categorias encontradas: {len(result)}")
        return result
        
    except Exception as e:
        import traceback
        print(f"Error en get_category_metrics: {str(e)}")
        print(traceback.format_exc())
        return []


def create_category_metrics_graph(category_data):
    """
    Crea un grafico de barras horizontales con las categorias mas comunes
    
    Args:
        category_data (list): Lista de diccionarios con categorias y conteos
    
    Returns:
        str: HTML del grafico generado con Plotly
    """
    try:
        if not category_data:
            return None
        
        # Preparar datos
        categories = [item['category'].title() for item in category_data]
        counts = [item['count'] for item in category_data]
        
        # Invertir el orden para que el mas comun este arriba
        categories.reverse()
        counts.reverse()
        
        # Crear grafico de barras horizontales
        fig = go.Figure()
        
        fig.add_trace(go.Bar(
            y=categories,
            x=counts,
            orientation='h',
            marker=dict(
                color=counts,
                colorscale='Viridis',
                showscale=False
            ),
            text=counts,
            textposition='auto',
            hovertemplate='<b>%{y}</b><br>Consultas: %{x}<extra></extra>'
        ))
        
        # Actualizar diseño
        fig.update_layout(
            title='📊 Categorias Mas Comunes de Consultas',
            xaxis_title='Numero de Consultas',
            yaxis_title='',
            plot_bgcolor='white',
            paper_bgcolor='white',
            font=dict(family="Arial", size=12, color="#2c3e50"),
            margin=dict(l=150, r=50, t=80, b=50),
            height=max(400, len(categories) * 30),
            hovermode='y'
        )
        
        # Convertir a HTML
        graph_html = fig.to_html(full_html=False, include_plotlyjs='cdn')
        return graph_html
        
    except Exception as e:
        import traceback
        print(f"Error en create_category_metrics_graph: {str(e)}")
        print(traceback.format_exc())
        return None


def create_metrics_dashboard(start_date=None, end_date=None):
    """
    Crea un dashboard completo con todas las metricas
    
    Args:
        start_date (date/datetime, optional): Fecha de inicio para filtrar los datos. 
            Si es None, se usan los ultimos 30 dias.
        end_date (date/datetime, optional): Fecha de fin para filtrar los datos. 
            Si es None, se usa la fecha actual.
    """
    try:
        from django.utils import timezone
        from django.db.models import Count, Q
        from datetime import datetime as dt, timedelta
        
        # Establecer fechas por defecto si no se proporcionan
        if end_date is None:
            end_date = timezone.now()
        elif isinstance(end_date, date) and not isinstance(end_date, dt):
            # Es un objeto date, convertirlo a datetime al final del dia
            end_date = timezone.make_aware(dt.combine(end_date, dt.max.time()))
        elif not timezone.is_aware(end_date):
            # Es un datetime naive
            end_date = timezone.make_aware(end_date)
        
        if start_date is None:
            start_date = end_date - timedelta(days=30)
        elif isinstance(start_date, date) and not isinstance(start_date, dt):
            # Es un objeto date, convertirlo a datetime al inicio del dia
            start_date = timezone.make_aware(dt.combine(start_date, dt.min.time()))
        elif not timezone.is_aware(start_date):
            # Es un datetime naive
            start_date = timezone.make_aware(start_date)
        
        # Asegurarse de que start_date no sea mayor que end_date
        if start_date > end_date:
            start_date, end_date = end_date, start_date
        
        print(f"Obteniendo metricas de uso desde {start_date} hasta {end_date}...")
        
        # Obtener metricas con filtro de fechas
        metrics = get_usage_metrics(start_date=start_date, end_date=end_date)
        
        if not metrics:
            print("No se pudieron obtener las metricas")
            return {
                'has_data': False,
                'message': 'No se pudieron cargar las metricas. Intente nuevamente mas tarde.',
                'start_date': start_date,
                'end_date': end_date
            }
        
        # Convertir a date para la consulta si es necesario
        start_date_date = start_date.date() if hasattr(start_date, 'date') else start_date
        end_date_date = end_date.date() if hasattr(end_date, 'date') else end_date
        
        # Filtrar mensajes por rango de fechas
        messages_in_range = ChatMessage.objects.filter(
            timestamp__date__range=(start_date_date, end_date_date)
        )
        
        total_messages = messages_in_range.count()
        has_data = total_messages > 0
        
        print(f"Total de mensajes en el rango de fechas: {total_messages}")
        
        if not has_data:
            print("No hay datos suficientes para mostrar las metricas en el rango de fechas seleccionado.")
            return {
                'has_data': False,
                'message': 'No hay datos suficientes para mostrar las metricas en el rango de fechas seleccionado.',
                'start_date': start_date,
                'end_date': end_date
            }
        
        # Obtener estadisticas de feedback para el rango de fechas
        feedback_stats = metrics.get('feedback_stats', {
            'total': 0,
            'positive': 0,
            'negative': 0
        })
        
        print(f"Estadisticas de feedback: {feedback_stats}")
        
        # Obtener usuarios unicos en el rango de fechas
        unique_users = set(messages_in_range.values_list('user_id', flat=True).distinct())
        total_users = len([uid for uid in unique_users if uid is not None])
        
        # Obtener metricas por usuario
        users_data = get_user_metrics(start_date, end_date)
        user_metrics = create_user_metrics_graph(users_data)
        
        # Obtener metricas de categorias
        category_data = get_category_metrics(start_date, end_date)
        category_metrics = create_category_metrics_graph(category_data)
        
        # Crear el dashboard con los datos
        dashboard_data = {
            'has_data': True,
            'daily_metrics': create_daily_metrics_graph(metrics),
            'feedback_metrics': create_feedback_graph(feedback_stats),
            'feedback_stats': feedback_stats,
            'hourly_metrics': create_hourly_usage_graph(
                metrics.get('hourly_avg', []),
                start_date=start_date,
                end_date=end_date
            ),
            'user_metrics': user_metrics,
            'users_data': users_data,  # Datos en bruto para la tabla
            'category_metrics': category_metrics,  # Nuevo: grafico de categorias
            'category_data': category_data,  # Datos en bruto de categorias
            'start_date': start_date,
            'end_date': end_date,
            'total_messages': total_messages,
            'total_users': total_users
        }
        
        print("Dashboard creado exitosamente")
        return dashboard_data
        
    except Exception as e:
        import traceback
        print(f"Error al crear el dashboard de metricas: {str(e)}")
        print(traceback.format_exc())
        return {
            'has_data': False,
            'message': f'Error al cargar las metricas: {str(e)}',
            'start_date': start_date if 'start_date' in locals() else None,
            'end_date': end_date if 'end_date' in locals() else None
        }
