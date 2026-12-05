from django.apps import AppConfig


class InterfaceConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'backend.apps.interface'
    label = 'interface'
    verbose_name = '接口自动化'
