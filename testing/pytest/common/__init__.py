"""接口测试公共能力：HTTP、日志、数据库、断言。不依赖 Django。"""

from common.assertion import ResponseAssertion, assert_response
from common.database import DatabaseManager
from common.http_client import HttpClient, apply_no_ssl_verify
from common.logger import get_logger, setup_logger

__all__ = [
    'DatabaseManager',
    'HttpClient',
    'ResponseAssertion',
    'apply_no_ssl_verify',
    'assert_response',
    'get_logger',
    'setup_logger',
]
