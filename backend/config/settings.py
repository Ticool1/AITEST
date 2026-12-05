import os
import sys
from datetime import timedelta
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BASE_DIR / '.env')

# 接口测试的 HTTP、日志和执行器在 testing/pytest，不放仓库根。
_PYTEST_ROOT = BASE_DIR / 'testing' / 'pytest'
if str(_PYTEST_ROOT) not in sys.path:
    sys.path.insert(0, str(_PYTEST_ROOT))

import pymysql

pymysql.install_as_MySQLdb()

SECRET_KEY = os.getenv('SECRET_KEY', 'dev-secret')
DEBUG = os.getenv('DEBUG', 'True') == 'True'
ALLOWED_HOSTS = [x.strip() for x in os.getenv('ALLOWED_HOSTS', '*').split(',') if x.strip()]

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'rest_framework',
    'corsheaders',
    'backend.apps.accounts',
    'backend.apps.interface.apps.InterfaceConfig',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'backend.config.urls'
TEMPLATES = [{
    'BACKEND': 'django.template.backends.django.DjangoTemplates',
    'DIRS': [],
    'APP_DIRS': True,
    'OPTIONS': {'context_processors': [
        'django.template.context_processors.request',
        'django.contrib.auth.context_processors.auth',
        'django.contrib.messages.context_processors.messages',
    ]},
}]
WSGI_APPLICATION = 'backend.config.wsgi.application'
ASGI_APPLICATION = 'backend.config.asgi.application'

_db_name = os.getenv('DB_NAME', '').strip()
_db_user = os.getenv('DB_USER', '').strip()
if not _db_name or not _db_user:
    raise ImproperlyConfigured('请在本项目根目录 .env 中配置 MySQL：DB_NAME、DB_USER、DB_PASSWORD、DB_HOST、DB_PORT')

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.mysql',
        'NAME': _db_name,
        'USER': _db_user,
        'PASSWORD': os.getenv('DB_PASSWORD', ''),
        'HOST': os.getenv('DB_HOST', 'localhost'),
        'PORT': os.getenv('DB_PORT', '3306'),
        # 开发环境保持短连接占用。多进程部署可把 DB_CONN_MAX_AGE 调到 0，请求结束即关闭。
        'CONN_MAX_AGE': int(os.getenv('DB_CONN_MAX_AGE', '60')),
        'CONN_HEALTH_CHECKS': True,
        'OPTIONS': {
            'charset': 'utf8mb4',
            'init_command': "SET sql_mode='STRICT_TRANS_TABLES'",
        },
    }
}
# Alias used by worker request cleanup (must match DATABASES).
CONN_MAX_AGE = int(DATABASES['default']['CONN_MAX_AGE'] or 0)

# 对话探针并发上限。
DEPLOY_TARGET_CONCURRENT = int(os.getenv('DEPLOY_TARGET_CONCURRENT', '30'))
OPENAI_HTTP_TIMEOUT = float(os.getenv('OPENAI_HTTP_TIMEOUT', '120'))
OPENAI_MAX_RETRIES = int(os.getenv('OPENAI_MAX_RETRIES', '2'))
CASE_PROBE_WORKERS = int(os.getenv('CASE_PROBE_WORKERS', '5'))

LANGUAGE_CODE = 'zh-hans'
TIME_ZONE = 'Asia/Shanghai'
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
MEDIA_ROOT = BASE_DIR / 'media'
MEDIA_URL = '/media/'
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework_simplejwt.authentication.JWTAuthentication',
    )
}

# 前端只存 access_token、未接 refresh；未配置时 SimpleJWT 默认 access 约 5 分钟，会频繁掉线。
# 默认 access 30 天、refresh 60 天；可用环境变量 JWT_ACCESS_LIFETIME_DAYS 覆盖 access（正整数，单位：天）。
_jwt_days = int(os.getenv('JWT_ACCESS_LIFETIME_DAYS', '30'))
if _jwt_days < 1:
    _jwt_days = 30
SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(days=_jwt_days),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=max(_jwt_days, 60)),
    'AUTH_HEADER_TYPES': ('Bearer',),
    'SIGNING_KEY': SECRET_KEY,
}

CORS_ALLOWED_ORIGINS = [x.strip() for x in os.getenv('CORS_ALLOWED_ORIGINS', 'http://localhost:5173').split(',') if x.strip()]

# 根路径跳转到前端 /login。
_default_fe = 'http://localhost:5173'
FRONTEND_URL = (os.getenv('FRONTEND_URL', _default_fe) or _default_fe).rstrip('/')
ADMIN_USERNAME = os.getenv('ADMIN_USERNAME', 'admin')
ADMIN_PASSWORD = os.getenv('ADMIN_PASSWORD', 'admin123')
FEISHU_APP_ID = os.getenv('FEISHU_APP_ID', '').strip()
FEISHU_APP_SECRET = os.getenv('FEISHU_APP_SECRET', '').strip()
LARK_CLI_BIN = (os.getenv('LARK_CLI_BIN') or 'lark-cli').strip() or 'lark-cli'
LARK_CLI_CONFIG_ROOT = Path(os.getenv('LARK_CLI_CONFIG_ROOT') or (BASE_DIR / 'var' / 'lark'))
LARK_CLI_SCOPES = (os.getenv('LARK_CLI_SCOPES') or '').strip()
_OPENAI_OFFICIAL_BASE = 'https://api.openai.com/v1'
_DASHSCOPE_COMPAT_BASE = 'https://dashscope.aliyuncs.com/compatible-mode/v1'
_DEEPSEEK_COMPAT_BASE = 'https://api.deepseek.com'
# 大模型网关：dashscope（通义/百炼，默认）| deepseek | openai（官方）
_openai_provider = (os.getenv('OPENAI_PROVIDER') or os.getenv('LLM_PROVIDER') or 'dashscope').strip().lower()
_use_openai_official = _openai_provider in ('openai', 'official', 'gpt', 'openai_official')
_use_deepseek = _openai_provider in ('deepseek', 'ds')
if _use_openai_official:
    OPENAI_PROVIDER = 'openai'
elif _use_deepseek:
    OPENAI_PROVIDER = 'deepseek'
else:
    OPENAI_PROVIDER = 'dashscope'

OPENAI_API_KEY = (
    os.getenv('OPENAI_API_KEY')
    or os.getenv('DEEPSEEK_API_KEY')
    or os.getenv('DASHSCOPE_API_KEY')
    or ''
).strip()

_base_from_env = (os.getenv('OPENAI_API_BASE') or os.getenv('OPENAI_BASE_URL') or '').strip()
if _base_from_env:
    OPENAI_API_BASE = _base_from_env.rstrip('/')
elif _use_openai_official:
    OPENAI_API_BASE = _OPENAI_OFFICIAL_BASE
elif _use_deepseek:
    OPENAI_API_BASE = _DEEPSEEK_COMPAT_BASE
else:
    OPENAI_API_BASE = _DASHSCOPE_COMPAT_BASE

_model_from_env = os.getenv('OPENAI_MODEL', '').strip()
if _model_from_env:
    OPENAI_MODEL = _model_from_env
elif _use_openai_official:
    OPENAI_MODEL = 'gpt-4o-mini'
elif _use_deepseek:
    OPENAI_MODEL = 'deepseek-chat'
else:
    OPENAI_MODEL = 'qwen-plus'

# 接口对话 / 断言补全 / 标题：默认跟 OPENAI_MODEL；可单独切到 deepseek-chat 等
OPENAI_MODEL_FAST = (os.getenv('OPENAI_MODEL_FAST') or '').strip() or OPENAI_MODEL

REDIS_URL = os.getenv('REDIS_URL', '')

# 项目鉴权缓存。REDIS_URL 为空时用进程内缓存，本机不需要单独起 Redis。
_redis_url = (REDIS_URL or '').strip()
if _redis_url:
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.redis.RedisCache',
            'LOCATION': _redis_url,
            'KEY_PREFIX': 'aitestsite',
        }
    }
else:
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
            'LOCATION': 'aitestsite-probe-token',
        }
    }
# 接口调试在 Django 进程内调用 testing/pytest 里的 runner。
AUTOTEST_DEBUG_ENV = (os.getenv('AUTOTEST_DEBUG_ENV', 'test') or 'test').strip()

# 对话生成用例：探针请求 + 响应摘要 + 断言二次生成
CASE_PROBE_ENABLED = os.getenv('CASE_PROBE_ENABLED', 'True').strip().lower() in {'1', 'true', 'yes', 'on'}
CASE_PROBE_TIMEOUT = int(os.getenv('CASE_PROBE_TIMEOUT', '20'))
CASE_PROBE_MAX_CASES = int(os.getenv('CASE_PROBE_MAX_CASES', '30'))
CASE_PROBE_TOKEN_CACHE_TTL = int(os.getenv('CASE_PROBE_TOKEN_CACHE_TTL', '3500'))
CASE_PROBE_TOKEN_RETRY_ON_401 = os.getenv('CASE_PROBE_TOKEN_RETRY_ON_401', 'True').strip().lower() in {
    '1',
    'true',
    'yes',
    'on',
}
