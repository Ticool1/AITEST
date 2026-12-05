"""接口执行器测试用的最小项目和用例。字段与 runner.db 的构造参数对齐。"""
from runner.db import InterfaceProject, InterfaceTestCase


def sample_case() -> InterfaceTestCase:
    return InterfaceTestCase(
        id=1,
        user_id=1,
        project_name='demo',
        system_name='api',
        title='t1',
        url='/ping',
        method='GET',
        request_params=None,
        response_assert='{"code": 0}',
        extract_data=None,
        pre_case=None,
        skipped=False,
        wait_seconds=0,
    )


def sample_project() -> InterfaceProject:
    return InterfaceProject(
        id=1,
        user_id=1,
        name='demo',
        system_name='api',
        domain='https://example.com',
        auth_type='none',
        auth_config=None,
        request_headers='{}',
        token_login_url=None,
        token_login_method='POST',
        token_login_params=None,
        token_extract_jsonpath=None,
        status='active',
    )
