"""项目路径与 SQLite URL 的解析工具。

所有相对路径都相对于仓库根目录解析，避免“从 backend 启动”和
“从项目根目录启动”得到两套数据目录。
"""

from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_DIR.parent


def resolve_project_path(raw: str | Path) -> Path:
    """把相对路径解析到仓库根目录；绝对路径保持不变。"""
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path.resolve()


def resolve_sqlite_url(url: str) -> str:
    """将 sqlite:///./data/x.db 形式的相对路径解析为绝对路径。"""
    if not url.startswith("sqlite:///"):
        return url

    raw_path = url[len("sqlite:///") :]
    # 内存数据库（sqlite:///:memory:）以及 URI 形式保持不变。
    if raw_path in {"", ":memory:"} or raw_path.startswith("file:"):
        return url

    path = Path(raw_path)
    if not path.is_absolute():
        path = resolve_project_path(path)
    return f"sqlite:///{path.as_posix()}"
