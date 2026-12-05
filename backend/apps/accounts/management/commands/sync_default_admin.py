from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model


class Command(BaseCommand):
    help = '根据 .env 中的 ADMIN_USERNAME / ADMIN_PASSWORD 同步默认管理员账号（创建或更新密码）'

    def handle(self, *args, **options):
        User = get_user_model()
        username = settings.ADMIN_USERNAME
        password = settings.ADMIN_PASSWORD
        user, _ = User.objects.get_or_create(
            username=username,
            defaults={
                'is_staff': True,
                'is_superuser': True,
                'is_active': True,
            },
        )
        user.is_staff = True
        user.is_superuser = True
        user.is_active = True
        user.password = make_password(password)
        user.save()
        self.stdout.write(self.style.SUCCESS(f'已同步用户 {username}'))
