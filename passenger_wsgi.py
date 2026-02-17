import importlib.machinery
import importlib.util
import os
import sys

os.environ.setdefault('LANG', 'en_US.UTF-8')
os.environ.setdefault('LC_ALL', 'en_US.UTF-8')
os.environ.setdefault('PYTHONIOENCODING', 'utf-8')

sys.path.insert(0, '/home/jldwezml/chatbot')  # ajusta si tu ruta/proyecto cambia
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'chat.settings')

from django.core.wsgi import get_wsgi_application
application = get_wsgi_application()


sys.path.insert(0, os.path.dirname(__file__))

def load_source(modname, filename):
    loader = importlib.machinery.SourceFileLoader(modname, filename)
    spec = importlib.util.spec_from_file_location(modname, filename, loader=loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module

wsgi = load_source('wsgi', 'chat/wsgi.py')
application = wsgi.application


