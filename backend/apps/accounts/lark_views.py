"""飞书登录与 lark-cli 用户授权共用一次同意。"""
import secrets

from django.conf import settings
from django.contrib.auth import get_user_model
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .lark_cli import DEFAULT_SCOPES, LarkCli, LarkCliError
from .models import UserProfile
from .views import _issue_tokens, _user_public_payload

User = get_user_model()


def _cli() -> LarkCli:
    return LarkCli(
        binary=getattr(settings, 'LARK_CLI_BIN', 'lark-cli'),
        config_root=settings.LARK_CLI_CONFIG_ROOT,
        app_id=getattr(settings, 'FEISHU_APP_ID', ''),
        app_secret=getattr(settings, 'FEISHU_APP_SECRET', ''),
        scopes=getattr(settings, 'LARK_CLI_SCOPES', DEFAULT_SCOPES),
    )


def _login_user(open_id: str, name: str):
    profile = UserProfile.objects.filter(lark_open_id=open_id).select_related('user').first()
    if profile is not None:
        user = profile.user
    else:
        username = f'feishu_{open_id}'[:150]
        user, created = User.objects.get_or_create(username=username)
        if created:
            user.set_unusable_password()
            user.save(update_fields=['password'])
        profile, _ = UserProfile.objects.get_or_create(user=user)
        profile.lark_open_id = open_id
    if name:
        profile.display_name = name[:128]
        user.first_name = name[:150]
        user.save(update_fields=['first_name'])
    profile.save()
    return user


@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def lark_login_start(request):
    cli = _cli()
    pending_id = secrets.token_urlsafe(24)
    try:
        payload = cli.begin_login(pending_id)
    except LarkCliError as exc:
        return Response({'message': exc.message}, status=400)
    return Response({'pending_id': pending_id, **payload})


@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def lark_login_poll(request):
    pending_id = (request.data.get('pending_id') or '').strip()
    cli = _cli()
    try:
        status = cli.read_status(pending_id)
    except LarkCliError as exc:
        return Response({'message': exc.message}, status=400)
    state = status.get('state') or 'pending'
    if state == 'pending':
        return Response({'state': 'pending'}, status=202)
    if state != 'ok':
        return Response({'message': status.get('message') or '飞书授权失败'}, status=400)
    open_id = str(status.get('open_id') or '').strip()
    name = str(status.get('name') or '').strip()
    if not open_id:
        return Response({'message': '飞书授权完成，但没有返回用户标识'}, status=400)
    user = _login_user(open_id, name)
    if not user.is_active:
        return Response({'message': '账号已禁用'}, status=403)
    tokens = _issue_tokens(user)
    return Response({'state': 'ok', 'user': _user_public_payload(user), **tokens})
