"""接口自动化数据权限约定。

- **全站共享**：项目管理（InterfaceProject）；参数管理为前端静态目录。
- **按用户隔离**：对话；普通用户仅能访问 user=自己的会话。
- **接口用例库**：全员可查看/编辑全部用例；列表接口支持 ``scope=mine``（默认，仅本人创建）
  与 ``scope=all``（全部用例）。
- **平台管理员**：``is_superuser`` 为 True 的用户可查看/操作全部用户的对话。
"""

from __future__ import annotations

from django.contrib.auth import get_user_model

from .models import InterfaceProject, InterfaceTestCase, InterfaceTestConversation

User = get_user_model()


def is_platform_admin(user) -> bool:
    """与 Django 超级用户一致：可跨用户访问对话与用例。"""
    return bool(user and getattr(user, 'is_superuser', False))


def projects_queryset():
    """项目管理 / 创建对话选项目：所有登录用户可见可用。"""
    return InterfaceProject.objects.all()


def get_project_by_id(project_id: int) -> InterfaceProject | None:
    return projects_queryset().filter(id=project_id).first()


def conversations_queryset(actor):
    qs = InterfaceTestConversation.objects.all()
    if not is_platform_admin(actor):
        qs = qs.filter(user=actor)
    return qs


def get_conversation_by_id(actor, conversation_id: int) -> InterfaceTestConversation | None:
    return conversations_queryset(actor).filter(id=conversation_id).first()


def cases_queryset(actor=None):
    """用例库全站共享；列表 scope 由 case_list 视图按 query 参数过滤。"""
    return InterfaceTestCase.objects.all()


def get_case_by_id(actor, case_pk: int) -> InterfaceTestCase | None:
    return cases_queryset().filter(id=case_pk).first()


def filter_owned_case_ids(actor, case_ids: list[int]) -> set[int]:
    """批量调试等：校验用例 ID 是否存在（不再按用户隔离）。"""
    return set(cases_queryset().filter(id__in=case_ids).values_list('id', flat=True))
