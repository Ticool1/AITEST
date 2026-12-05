from django.conf import settings
from django.db import models


class InterfaceTestConversation(models.Model):
    """接口自动化-对话会话（按用户隔离；绑定项目/系统，承载小亿对话与记忆摘要）。"""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    title = models.CharField(max_length=120, default='新对话')
    project_name = models.CharField(max_length=128, blank=True, default='', verbose_name='项目名称')
    system_name = models.CharField(max_length=128, blank=True, default='', verbose_name='系统名称')
    case_module_name = models.CharField(max_length=128, blank=True, default='', verbose_name='默认模块名称')
    purpose = models.CharField(
        max_length=16,
        default='interface',
        verbose_name='对话目的',
    )
    memory_summary = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'interface_conversation'
        db_table_comment = '接口自动化-对话会话'
        verbose_name = '接口对话'
        verbose_name_plural = '接口对话'
        ordering = ['-updated_at', '-id']


class InterfaceProject(models.Model):
    """接口自动化-项目管理（全站共享：域名、Token、公共请求头等，不按用户隔离）。"""

    STATUS_CHOICES = (
        ('active', '启用'),
        ('inactive', '停用'),
    )
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='interface_projects')
    name = models.CharField(max_length=128, verbose_name='项目名称')
    system_name = models.CharField(max_length=128, blank=True, default='', verbose_name='系统名称')
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default='active')
    domain = models.CharField(max_length=255, blank=True, default='', verbose_name='域名')
    token_login_url = models.TextField(blank=True, default='', verbose_name='Token登录完整URL')
    token_login_method = models.CharField(max_length=16, blank=True, default='POST', verbose_name='Token登录请求方法')
    token_login_params = models.TextField(blank=True, default='', verbose_name='Token登录请求参数')
    token_extract_jsonpath = models.TextField(blank=True, default='', verbose_name='Token提取JsonPath')
    auth_type = models.CharField(
        max_length=32,
        blank=True,
        default='json_token',
        verbose_name='鉴权类型',
    )
    auth_config = models.TextField(blank=True, default='', verbose_name='鉴权扩展配置JSON')
    request_headers = models.TextField(blank=True, default='', verbose_name='请求头配置')
    db_config = models.TextField(blank=True, default='', verbose_name='数据库连接配置JSON')
    updated_by_username = models.CharField(max_length=150, blank=True, default='', verbose_name='更新人')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'interface_project'
        db_table_comment = '接口自动化-项目管理（域名、Token、公共请求头等）'
        verbose_name = '接口项目'
        verbose_name_plural = '接口项目'
        ordering = ['-updated_at', '-id']

    def __str__(self):
        return self.name


class InterfaceTestCase(models.Model):
    """接口自动化用例库（按用户隔离）。"""

    DEBUG_STATUS_PENDING = 'pending'
    DEBUG_STATUS_PASSED = 'passed'
    DEBUG_STATUS_FAILED = 'failed'
    DEBUG_STATUS_CHOICES = (
        (DEBUG_STATUS_PENDING, '未调试'),
        (DEBUG_STATUS_PASSED, '调试成功'),
        (DEBUG_STATUS_FAILED, '调试失败'),
    )

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='interface_test_cases')
    conversation = models.ForeignKey(
        InterfaceTestConversation,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='test_cases',
    )
    project_name = models.CharField(max_length=128, verbose_name='项目名称')
    system_name = models.CharField(max_length=128, verbose_name='系统名称')
    module_name = models.CharField(max_length=128, blank=True, default='', verbose_name='模块名称')
    title = models.CharField(max_length=256, verbose_name='用例标题')
    url = models.TextField(verbose_name='请求路径')
    method = models.CharField(max_length=16, default='POST', verbose_name='请求方法')
    body_type = models.CharField(max_length=32, blank=True, default='json', verbose_name='请求体类型')
    request_params = models.TextField(blank=True, default='{}', verbose_name='请求参数')
    case_request_headers = models.TextField(blank=True, default='{}', verbose_name='用例额外请求头')
    response_assert = models.TextField(blank=True, default='{}', verbose_name='响应断言')
    extract_data = models.TextField(blank=True, default='', verbose_name='数据提取')
    pre_case = models.TextField(blank=True, default='', verbose_name='前置用例')
    pre_sql = models.TextField(blank=True, default='', verbose_name='前置SQL')
    post_sql = models.TextField(blank=True, default='', verbose_name='后置SQL')
    skipped = models.BooleanField(default=False, verbose_name='是否跳过')
    wait_seconds = models.PositiveIntegerField(default=0, verbose_name='等待时长秒')
    debug_status = models.CharField(
        max_length=16,
        choices=DEBUG_STATUS_CHOICES,
        default=DEBUG_STATUS_PENDING,
        verbose_name='调试状态',
    )
    updated_by_username = models.CharField(max_length=150, blank=True, default='', verbose_name='更新人')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'interface_case'
        db_table_comment = '接口自动化-用例库'
        verbose_name = '接口用例'
        verbose_name_plural = '接口用例'
        ordering = ['-id']

    def __str__(self):
        return f'#{self.id} {self.title}'


class InterfaceCaseRunLog(models.Model):
    """接口自动化单次运行结果（批量/单条调试回写），用于工作台按日通过率统计。"""

    STATUS_PASSED = 'passed'
    STATUS_FAILED = 'failed'
    STATUS_CHOICES = (
        (STATUS_PASSED, '通过'),
        (STATUS_FAILED, '失败'),
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='interface_case_run_logs',
    )
    case = models.ForeignKey(
        InterfaceTestCase,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='run_logs',
    )
    case_id_snapshot = models.PositiveIntegerField(default=0, verbose_name='用例ID快照')
    status = models.CharField(max_length=16, choices=STATUS_CHOICES)
    ran_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = 'interface_case_run'
        db_table_comment = '接口自动化-用例运行结果日志'
        verbose_name = '接口用例运行日志'
        verbose_name_plural = '接口用例运行日志'
        ordering = ['-id']
        indexes = [
            models.Index(fields=['user', 'ran_at'], name='iface_run_user_ran_idx'),
        ]


class InterfaceTestMessage(models.Model):
    """接口自动化-对话消息（用户与小亿）。"""
    ROLE_CHOICES = (('user', 'user'), ('assistant', 'assistant'))
    conversation = models.ForeignKey(
        InterfaceTestConversation,
        on_delete=models.CASCADE,
        related_name='messages',
    )
    role = models.CharField(max_length=16, choices=ROLE_CHOICES)
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'interface_message'
        db_table_comment = '接口自动化-对话消息'
        verbose_name = '接口对话消息'
        verbose_name_plural = '接口对话消息'
        ordering = ['id']


from backend.schema_comments import apply_comments

apply_comments(
    InterfaceTestConversation,
    '接口自动化对话会话',
    {
        'id': '主键',
        'user': '所属用户',
        'title': '对话标题',
        'project_name': '项目名称',
        'system_name': '系统名称',
        'case_module_name': '默认模块名称',
        'purpose': '对话目的：functional 功能测试，interface 接口测试，performance 性能测试，other 其他',
        'memory_summary': '对话记忆摘要',
        'created_at': '创建时间',
        'updated_at': '更新时间',
    },
)
apply_comments(
    InterfaceProject,
    '接口自动化项目，保存域名、鉴权和公共请求头',
    {
        'id': '主键',
        'user': '创建人',
        'name': '项目名称',
        'system_name': '系统名称',
        'status': '状态：active 启用，inactive 停用',
        'domain': '接口域名',
        'token_login_url': '获取 Token 的完整 URL',
        'token_login_method': '获取 Token 的请求方法',
        'token_login_params': '获取 Token 的请求参数',
        'token_extract_jsonpath': '从响应提取 Token 的 JsonPath',
        'auth_type': '鉴权类型',
        'auth_config': '鉴权扩展配置 JSON',
        'request_headers': '项目公共请求头',
        'db_config': '用例 SQL 使用的数据库连接 JSON',
        'updated_by_username': '最后更新人',
        'created_at': '创建时间',
        'updated_at': '更新时间',
    },
)
apply_comments(
    InterfaceTestCase,
    '接口自动化用例，由平台维护、执行引擎读取',
    {
        'id': '主键',
        'user': '创建人',
        'conversation': '来源对话，可空',
        'project_name': '项目名称',
        'system_name': '系统名称',
        'module_name': '模块名称',
        'title': '用例标题',
        'url': '请求路径',
        'method': '请求方法',
        'body_type': '请求体类型',
        'request_params': '请求参数 JSON',
        'case_request_headers': '用例额外请求头 JSON',
        'response_assert': '响应断言 JSON',
        'extract_data': '从响应提取的变量',
        'pre_case': '前置用例',
        'pre_sql': '前置 SQL',
        'post_sql': '后置 SQL',
        'skipped': '是否跳过',
        'wait_seconds': '执行前等待秒数',
        'debug_status': '调试状态：pending 未调试，passed 成功，failed 失败',
        'updated_by_username': '最后更新人',
        'created_at': '创建时间',
        'updated_at': '更新时间',
    },
)
apply_comments(
    InterfaceCaseRunLog,
    '接口用例调试结果，用于统计通过率',
    {
        'id': '主键',
        'user': '执行人',
        'case': '对应用例，用例删除后为空',
        'case_id_snapshot': '执行时的用例主键快照',
        'status': '结果：passed 通过，failed 失败',
        'ran_at': '执行时间',
    },
)
apply_comments(
    InterfaceTestMessage,
    '接口自动化对话消息',
    {
        'id': '主键',
        'conversation': '所属对话',
        'role': '角色：user 用户，assistant 助手',
        'content': '消息内容',
        'created_at': '创建时间',
    },
)
