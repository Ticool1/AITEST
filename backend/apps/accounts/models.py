from django.conf import settings
from django.db import models


class UserProfile(models.Model):
    """扩展登录用户的展示名和头像。"""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='profile',
    )
    display_name = models.CharField(max_length=128, blank=True, default='', verbose_name='展示名')
    avatar_url = models.URLField(max_length=512, blank=True, default='', verbose_name='头像 URL')
    lark_open_id = models.CharField(
        max_length=128,
        null=True,
        blank=True,
        unique=True,
        verbose_name='飞书 Open ID',
    )

    class Meta:
        verbose_name = '用户资料'
        verbose_name_plural = '用户资料'

    def __str__(self):
        return f'{self.user_id}:{self.display_name or self.user.username}'


from backend.schema_comments import apply_comments

apply_comments(
    UserProfile,
    '用户资料，保存展示名和头像，与登录账号一对一',
    {
        'id': '主键',
        'user': '登录用户',
        'display_name': '展示名，优先用于界面显示',
        'avatar_url': '头像地址',
        'lark_open_id': '飞书用户 Open ID，对应服务器上该用户的 lark-cli 配置',
    },
)
