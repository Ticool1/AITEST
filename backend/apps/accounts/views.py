from django.contrib.auth import authenticate, get_user_model
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework_simplejwt.tokens import RefreshToken

User = get_user_model()


def _user_public_payload(user) -> dict:
    from .models import UserProfile

    name = (user.first_name or '').strip() or user.username
    avatar_url = ''
    try:
        profile = user.profile
        if profile.display_name:
            name = profile.display_name
        avatar_url = (profile.avatar_url or '').strip()
    except UserProfile.DoesNotExist:
        pass
    return {
        'id': user.id,
        'username': user.username,
        'name': name,
        'avatar_url': avatar_url,
        'is_staff': bool(getattr(user, 'is_staff', False)),
        'is_superuser': bool(getattr(user, 'is_superuser', False)),
        'is_admin': bool(
            getattr(user, 'is_superuser', False) or getattr(user, 'is_staff', False)
        ),
    }


def _issue_tokens(user):
    refresh = RefreshToken.for_user(user)
    return {'access_token': str(refresh.access_token), 'refresh_token': str(refresh)}


@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def admin_login(request):
    username = (request.data.get('username') or '').strip()
    password = request.data.get('password') or ''
    if not username or not password:
        return Response({'message': '账号和密码不能为空'}, status=400)
    user = authenticate(request, username=username, password=password)
    if user is None:
        return Response({'message': '账号或密码错误'}, status=401)
    if not user.is_active:
        return Response({'message': '账号已禁用'}, status=403)
    tokens = _issue_tokens(user)
    return Response({'user': _user_public_payload(user), **tokens})


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def me(request):
    return Response(_user_public_payload(request.user))
