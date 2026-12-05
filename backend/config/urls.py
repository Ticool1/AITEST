from django.contrib import admin
from django.urls import path

from backend.apps.accounts.lark_views import lark_login_poll, lark_login_start
from backend.apps.accounts.views import admin_login, me
from backend.apps.interface.stats import dashboard_stats
from backend.apps.interface.views import (
    case_batch_save,
    case_create,
    case_debug_batch,
    case_debug_status_batch,
    case_delete,
    case_list,
    case_update,
    capability_list,
    conversation_create,
    conversation_delete,
    conversation_detail,
    conversation_list,
    conversation_send,
    conversation_send_stream,
    project_auth_config,
    project_auth_dry_run,
    project_create,
    project_db_config,
    project_db_config_test,
    project_delete,
    project_list,
    project_request_headers,
    project_resolved_request_headers,
    project_token_config,
    project_update,
)
from backend.config.views import root_redirect

urlpatterns = [
    path('', root_redirect),
    path('admin/', admin.site.urls),
    path('api/v1/auth/admin-login', admin_login),
    path('api/v1/auth/me', me),
    path('api/v1/auth/lark/start', lark_login_start),
    path('api/v1/auth/lark/poll', lark_login_poll),

    path('api/v1/interface-auto/stats', dashboard_stats),
    path('api/v1/interface-auto/capabilities', capability_list),
    path('api/v1/interface-auto/conversations', conversation_list),
    path('api/v1/interface-auto/conversations/create', conversation_create),
    path('api/v1/interface-auto/conversations/send', conversation_send),
    path('api/v1/interface-auto/conversations/send/stream', conversation_send_stream),
    path('api/v1/interface-auto/conversations/<int:conversation_id>', conversation_detail),
    path('api/v1/interface-auto/conversations/<int:conversation_id>/delete', conversation_delete),
    path('api/v1/interface-auto/projects', project_list),
    path('api/v1/interface-auto/projects/create', project_create),
    path('api/v1/interface-auto/projects/<int:project_id>/delete', project_delete),
    path('api/v1/interface-auto/projects/<int:project_id>/token-config', project_token_config),
    path('api/v1/interface-auto/projects/<int:project_id>/auth-config', project_auth_config),
    path('api/v1/interface-auto/projects/<int:project_id>/auth-dry-run', project_auth_dry_run),
    path('api/v1/interface-auto/projects/<int:project_id>/request-headers', project_request_headers),
    path('api/v1/interface-auto/projects/<int:project_id>/db-config', project_db_config),
    path('api/v1/interface-auto/projects/<int:project_id>/db-config/test', project_db_config_test),
    path(
        'api/v1/interface-auto/projects/<int:project_id>/resolved-request-headers',
        project_resolved_request_headers,
    ),
    path('api/v1/interface-auto/projects/<int:project_id>', project_update),
    path('api/v1/interface-auto/cases', case_list),
    path('api/v1/interface-auto/cases/create', case_create),
    path('api/v1/interface-auto/cases/batch-save', case_batch_save),
    path('api/v1/interface-auto/cases/<int:case_pk>', case_update),
    path('api/v1/interface-auto/cases/<int:case_pk>/delete', case_delete),
    path('api/v1/interface-auto/cases/debug/batch', case_debug_batch),
    path('api/v1/interface-auto/cases/debug-status', case_debug_status_batch),
]
