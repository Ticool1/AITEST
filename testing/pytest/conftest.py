"""把仓库根放进导入路径，测试才能引用 common、runner 和 backend。"""
import sys
from pathlib import Path

PYTEST_ROOT = Path(__file__).resolve().parent
REPO_ROOT = PYTEST_ROOT.parents[1]

for path in (REPO_ROOT, PYTEST_ROOT):
    text = str(path)
    if text not in sys.path:
        sys.path.insert(0, text)
