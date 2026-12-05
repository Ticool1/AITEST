# AITEST

用 Django、Vue 和 LangGraph 生成并执行接口自动化用例。

## 目录

- `backend/` Django：配置、账号、对话、项目和用例接口
- `frontend/` 登录、工作台和接口测试页面
- `langraph/` 接口对话 Agent
- `testing/pytest/` 接口测试框架
  - `common/` HTTP、日志、数据库、断言
  - `runner/` 用例执行：鉴权、请求、断言、数据库校验
  - `lib/` 测试样本
  - `suites/` 测试用例

本地库名是 `ai_test`。接口表为 `interface_conversation`、`interface_message`、`interface_project`、`interface_case`、`interface_case_run`。

## 本地启动

依赖安装使用清华 PyPI 源和 npmmirror。飞书 CLI 装在运行 Django 的那台机器上，浏览器不用安装。

```powershell
copy .env.example .env
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -U pip -i https://pypi.tuna.tsinghua.edu.cn/simple
pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
python manage.py migrate
python manage.py runserver 0.0.0.0:8000
```

前端：

```powershell
npm config set registry https://registry.npmmirror.com
cd frontend
npm install
npm run dev
```

飞书 CLI：

```powershell
npm install -g @larksuite/cli@latest --registry=https://registry.npmmirror.com --allow-scripts=@larksuite/cli
lark-cli --version
```

浏览器打开 http://localhost:5173 。

在 `.env` 填写 `FEISHU_APP_ID` 和 `FEISHU_APP_SECRET` 后，登录页的「飞书登录」会打开一次授权页，同时完成平台登录和该用户的云文档、云空间、聊天记录授权。每个用户的 CLI 配置在 `var/lark/users/` 下，互不覆盖。

## 服务器部署

下面以 Linux 服务器为例。Python 3.11 及以上、Node.js 20 及以上、MySQL 8。用户只打开网页，CLI 只装在这台服务器上。

### 1. 系统依赖

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-dev build-essential pkg-config default-libmysqlclient-dev nodejs npm
```

Node 源如果太旧，改用 NodeSource 或系统里已有的 Node 20。npm 换国内源：

```bash
npm config set registry https://registry.npmmirror.com
```

### 2. 数据库

```sql
CREATE DATABASE ai_test CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

### 3. 代码与 Python 依赖

```bash
cd /opt/aitest
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -U pip -i https://pypi.tuna.tsinghua.edu.cn/simple
pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
```

把 `.env.example` 复制为 `.env`，至少改这些项：

- `SECRET_KEY`：至少 32 字节的随机字符串
- `DEBUG=False`
- `ALLOWED_HOSTS`：服务器域名或 IP
- `DB_NAME`、`DB_USER`、`DB_PASSWORD`、`DB_HOST`、`DB_PORT`
- `FRONTEND_URL`：用户打开页面的地址，例如 `https://aitest.example.com`
- `CORS_ALLOWED_ORIGINS`：与 `FRONTEND_URL` 一致
- `VITE_API_BASE_URL`：浏览器访问 Django 的地址，无尾斜杠。生产构建会把它写进前端，必须在 `npm run build` 之前填好
- `FEISHU_APP_ID`、`FEISHU_APP_SECRET`：飞书自建应用。登录只申请 `LARK_CLI_SCOPES` 里的只读权限（读文档、搜文档、读会话和聊天记录）
- `LARK_CLI_BIN`：默认 `lark-cli`。不在 `PATH` 里时写成绝对路径

然后建表：

```bash
python manage.py migrate
```

### 4. 飞书 CLI

```bash
npm install -g @larksuite/cli@latest --registry=https://registry.npmmirror.com --allow-scripts=@larksuite/cli
lark-cli --version
```

`--allow-scripts` 让安装脚本把可执行文件放到 `PATH`。Django 进程的运行用户要能执行 `lark-cli`，并且对项目里的 `var/lark/` 有写权限。这个目录保存每个登录用户的授权，不要提交到仓库。

### 5. 前端构建

```bash
cd /opt/aitest/frontend
npm install
npm run build
```

产物在 `frontend/dist/`。用 Nginx 托管这个目录，并把 `/api/` 反代到 Django 的 `127.0.0.1:8000`。`VITE_API_BASE_URL` 要和用户浏览器实际请求的后端地址一致，改完必须重新构建。

### 6. 启动 Django

```bash
cd /opt/aitest
source .venv/bin/activate
python manage.py runserver 0.0.0.0:8000
```

进程需要常驻，并且工作目录保持在项目根目录，这样 `.env` 和 `var/lark/` 才能被读到。更换 `FEISHU_APP_SECRET` 或 `SECRET_KEY` 后要重启进程。
