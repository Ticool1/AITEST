import re

from django.db import migrations

_FUNCTION_DEFAULT = re.compile(
    r"^(NULL|CURRENT_TIMESTAMP(\(\d+\))?|b'[01]'|\(.*?\)|-?\d+(\.\d+)?)$",
    re.IGNORECASE,
)

_COMMENTS = {
    "auth_user": (
        "登录用户",
        {
            "id": "主键",
            "password": "密码哈希",
            "last_login": "最近登录时间",
            "is_superuser": "是否超级管理员",
            "username": "用户名",
            "first_name": "名",
            "last_name": "姓",
            "email": "邮箱",
            "is_staff": "是否可进入管理后台",
            "is_active": "是否启用",
            "date_joined": "注册时间",
        },
    ),
    "auth_group": (
        "用户组",
        {"id": "主键", "name": "组名"},
    ),
    "auth_permission": (
        "权限",
        {
            "id": "主键",
            "name": "权限名称",
            "content_type_id": "所属内容类型",
            "codename": "权限代码",
        },
    ),
    "auth_user_groups": (
        "用户与用户组关联",
        {"id": "主键", "user_id": "用户", "group_id": "用户组"},
    ),
    "auth_user_user_permissions": (
        "用户与权限关联",
        {"id": "主键", "user_id": "用户", "permission_id": "权限"},
    ),
    "auth_group_permissions": (
        "用户组与权限关联",
        {"id": "主键", "group_id": "用户组", "permission_id": "权限"},
    ),
    "django_content_type": (
        "内容类型",
        {"id": "主键", "app_label": "应用标签", "model": "模型名"},
    ),
    "django_session": (
        "会话",
        {
            "session_key": "会话键",
            "session_data": "会话数据",
            "expire_date": "过期时间",
        },
    ),
    "django_admin_log": (
        "管理后台操作日志",
        {
            "id": "主键",
            "action_time": "操作时间",
            "object_id": "对象主键",
            "object_repr": "对象表示",
            "action_flag": "操作类型：1 新增，2 修改，3 删除",
            "change_message": "变更说明",
            "content_type_id": "内容类型",
            "user_id": "操作人",
        },
    ),
    "django_migrations": (
        "迁移记录",
        {"id": "主键", "app": "应用名", "name": "迁移名称", "applied": "执行时间"},
    ),
}


def _default_sql(value):
    if value is None:
        return None
    text = str(value)
    if _FUNCTION_DEFAULT.match(text):
        return text
    escaped = text.replace("\\", "\\\\").replace("'", "''")
    return f"'{escaped}'"


def _comment_builtin(apps, schema_editor):
    connection = schema_editor.connection
    with connection.cursor() as cursor:
        for table, (table_comment, columns) in _COMMENTS.items():
            cursor.execute(f"ALTER TABLE `{table}` COMMENT = %s", [table_comment])
            cursor.execute(
                """
                SELECT COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, COLUMN_DEFAULT,
                       EXTRA, CHARACTER_SET_NAME, COLLATION_NAME
                FROM information_schema.COLUMNS
                WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s
                """,
                [table],
            )
            found = {row[0]: row[1:] for row in cursor.fetchall()}
            missing = set(columns) - set(found)
            if missing:
                raise RuntimeError(f"{table} 缺少字段: {sorted(missing)}")
            for name, comment in columns.items():
                column_type, nullable, default, extra, charset, collation = found[name]
                parts = [f"`{name}`", column_type]
                if charset:
                    parts.append(f"CHARACTER SET {charset} COLLATE {collation}")
                parts.append("NULL" if nullable == "YES" else "NOT NULL")
                default_sql = _default_sql(default)
                if default_sql is not None:
                    parts.append(f"DEFAULT {default_sql}")
                elif nullable == "YES":
                    parts.append("DEFAULT NULL")
                extra_text = extra or ""
                extra_lower = extra_text.lower()
                if "auto_increment" in extra_lower:
                    parts.append("AUTO_INCREMENT")
                on_update = extra_lower.find("on update")
                if on_update >= 0:
                    parts.append(extra_text[on_update:])
                parts.append("COMMENT %s")
                cursor.execute(
                    f"ALTER TABLE `{table}` MODIFY COLUMN " + " ".join(parts),
                    [comment],
                )


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0002_initial_schema"),
        ("admin", "0003_logentry_add_action_flag_choices"),
        ("auth", "0012_alter_user_first_name_max_length"),
        ("contenttypes", "0002_remove_content_type_name"),
        ("sessions", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(_comment_builtin, migrations.RunPython.noop),
    ]
