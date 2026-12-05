from django.contrib import admin

from .models import (
    InterfaceCaseRunLog,
    InterfaceProject,
    InterfaceTestCase,
    InterfaceTestConversation,
    InterfaceTestMessage,
)

admin.site.register(InterfaceTestConversation)
admin.site.register(InterfaceTestMessage)
admin.site.register(InterfaceProject)
admin.site.register(InterfaceTestCase)
admin.site.register(InterfaceCaseRunLog)
