"""测试使用独立的临时 SQLite / Chroma 目录，避免污染开发数据。"""

from __future__ import annotations

import os
import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

TEST_ROOT = Path(tempfile.mkdtemp(prefix="agent_platform_tests_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(TEST_ROOT / 'test.db').as_posix()}"
os.environ["CHROMA_PATH"] = str(TEST_ROOT / "chroma")
# 单元测试默认关闭真实无头浏览器；需要验证分发的用例自行 monkeypatch 开启。
os.environ["SEARCH_BROWSER_ENABLED"] = "false"
os.environ["SCHEDULER_ENABLED"] = "false"


@pytest.fixture(scope="session", autouse=True)
def cleanup_test_runtime() -> Iterator[None]:
    yield
    try:
        from app.db.session import engine

        engine.dispose()
    finally:
        shutil.rmtree(TEST_ROOT, ignore_errors=True)
