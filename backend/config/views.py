from django.conf import settings
from django.http import HttpResponseRedirect


def root_redirect(request):
    """访问后端根路径时跳转到前端登录页。"""
    fe = (getattr(settings, 'FRONTEND_URL', None) or 'http://localhost:5173').rstrip('/')
    return HttpResponseRedirect(f'{fe}/login')
