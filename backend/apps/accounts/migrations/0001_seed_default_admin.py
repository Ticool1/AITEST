import os

from django.contrib.auth.hashers import make_password
from django.db import migrations


def seed_admin(apps, schema_editor):
    User = apps.get_model('auth', 'User')
    username = os.environ.get('ADMIN_USERNAME', 'admin')
    password = os.environ.get('ADMIN_PASSWORD', 'admin123')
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


def unseed_admin(apps, schema_editor):
    User = apps.get_model('auth', 'User')
    username = os.environ.get('ADMIN_USERNAME', 'admin')
    User.objects.filter(username=username).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('auth', '0012_alter_user_first_name_max_length'),
    ]

    operations = [
        migrations.RunPython(seed_admin, unseed_admin),
    ]
