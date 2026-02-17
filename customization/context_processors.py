from .models import Customization

def customization_context(request):
    return {
        'customization': Customization.objects.first()
    } 