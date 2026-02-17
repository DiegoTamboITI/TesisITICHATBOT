from django.shortcuts import render
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from django.core.mail import EmailMessage, get_connection
from .models import EmailSettings, EmailLog
import json
import re

# Create your views here.

def markdown_to_html(text):
    """Converts simple markdown (bold) to HTML."""
    text = re.sub(r'\*\*(.*?)\*\*', r'<strong>\1</strong>', text)
    return text

def format_details_html(details_dict):
    """Formats a dictionary of details into a styled HTML list."""
    if not details_dict:
        return ""
    
    html = '<ul style="list-style-type: none; padding: 0;">'
    for key, value in details_dict.items():
        # Capitalize the key and replace underscores for display
        display_key = key.replace("_", " ").capitalize()
        html += f'<li style="margin-bottom: 8px;">' \
                f'<strong style="color: #333;">{display_key}:</strong> ' \
                f'<span style="color: #555;">{value}</span>' \
                f'</li>'
    html += '</ul>'
    return html

def build_professional_email_body(summary, details_dict, user_info_html):
    """Builds the final professional HTML email body."""
    details_html = format_details_html(details_dict)
    formatted_summary = markdown_to_html(summary)
    
    body = f"""
    <div style="font-family: Arial, sans-serif; color: #333; line-height: 1.6;">
        <h2 style="color: #0056b3; border-bottom: 2px solid #0056b3; padding-bottom: 10px;">Resumen del Requerimiento</h2>
        <p style="background-color: #f8f9fa; padding: 15px; border-radius: 5px; border-left: 5px solid #0056b3;">
            {formatted_summary}
        </p>

        <h3 style="color: #0056b3; margin-top: 30px;">Detalles del Requerimiento</h3>
        {details_html}
        
        {user_info_html}
    </div>
    """
    return body

def get_user_info_html(user):
    """Formats user information into a styled HTML block."""
    if not user or not user.is_authenticated:
        return ""

    profile = getattr(user, 'profile', None)
    info = '<h3 style="color: #0056b3; margin-top: 30px;">Información del Usuario</h3>'
    info += '<ul style="list-style-type: none; padding: 0;">'
    info += f'<li style="margin-bottom: 8px;"><b>Nombre:</b> {user.get_full_name() or user.username}</li>'
    info += f'<li style="margin-bottom: 8px;"><b>Email:</b> {user.email}</li>'
    if profile and profile.phone_number:
        info += f'<li style="margin-bottom: 8px;"><b>Teléfono:</b> {profile.phone_number}</li>'
    info += '</ul>'
    
    return info

def send_email(subject, summary, details_dict, user=None):
    """
    Sends a professionally formatted email and logs the attempt.
    """
    settings = EmailSettings.objects.first()
    if not settings:
        # Log the attempt even if settings are missing
        EmailLog.objects.create(
            user=user,
            subject=subject,
            summary="Configuración no encontrada",
            details_json=details_dict,
            sent_to="N/A",
            status="Failed",
            error_message="Email settings not configured in Django admin."
        )
        return False, "Email settings not configured in Django admin."

    user_info_html = get_user_info_html(user)
    final_message_html = build_professional_email_body(summary, details_dict, user_info_html)
    
    log_entry = EmailLog(
        user=user,
        subject=subject,
        summary=summary,
        details_json=details_dict,
        sent_to=settings.recipient_address
    )

    try:
        connection = get_connection(
            backend='django.core.mail.backends.smtp.EmailBackend',
            host=settings.email_host,
            port=settings.email_port,
            username=settings.email_host_user,
            password=settings.email_host_password,
            use_tls=settings.email_use_tls,
            use_ssl=settings.email_use_ssl,
            fail_silently=False,
        )
        
        email = EmailMessage(
            subject=subject,
            body=final_message_html,
            from_email=f"{settings.from_name} <{settings.email_host_user}>",
            to=[settings.recipient_address],
            connection=connection
        )
        email.content_subtype = "html"

        if user and hasattr(user, 'profile') and user.profile.photo:
            try:
                user.profile.photo.open('rb')
                email.attach(user.profile.photo.name, user.profile.photo.read())
                user.profile.photo.close()
            except Exception as e:
                print(f"Could not attach photo for user {user.username}: {e}")

        email.send()
        
        # Log success
        log_entry.status = "Success"
        log_entry.save()
        
        return True, "Email sent successfully."
    except Exception as e:
        # Log failure
        log_entry.status = "Failed"
        log_entry.error_message = str(e)
        log_entry.save()
        
        return False, str(e)


@csrf_exempt
@require_http_methods(["POST"])
def send_email_view(request):
    """This view is now mostly for direct API tests, the main logic is in the home view."""
    try:
        data = json.loads(request.body)
        message = data.get('message')
        subject = data.get('subject', 'New message from Chatbot')
        details = data.get('details', {})

        if not message:
            return JsonResponse({'status': 'error', 'message': 'Message is required.'}, status=400)

        user = request.user if request.user.is_authenticated else None
        success, status_message = send_email(subject, message, details, user=user)

        if success:
            return JsonResponse({'status': 'success', 'message': status_message})
        else:
            return JsonResponse({'status': 'error', 'message': status_message}, status=500)

    except Exception as e:
        return JsonResponse({'status': 'error', 'message': str(e)}, status=500)
