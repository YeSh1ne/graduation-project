"""FastAPI 入口。

当前已挂载健康检查、JWT 认证、会话、RAG 对话、Skill Registry、
商业资讯工作流、商业订阅摘要与飞书投递、Agent Runtime 以及 Token 账本接口。
"""

from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.account import router as account_router
from app.api.agent import router as agent_router
from app.api.auth import router as auth_router
from app.api.chat import router as chat_router
from app.api.sessions import router as sessions_router
from app.api.skills import router as skills_router
from app.api.subscriptions import router as subscriptions_router
from app.api.workflows import router as workflows_router
from app.core.config import settings
from app.core.errors import register_exception_handlers
from app.core.tracing import TraceIdMiddleware
from app.db.session import init_db
from app.mcp_server.middleware import MCPProxyMiddleware
from app.mcp_server.server import create_mcp_server
from app.rag.vector_store import close_chroma_client
from app.scheduler import start_scheduler, stop_scheduler
from app.skills.registry import register_configured_skills
from app.workflows.registry import register_configured_workflows


mcp_state: dict[str, Any] = {}


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    register_configured_skills()
    register_configured_workflows()
    start_scheduler()
    server = create_mcp_server()
    mcp_state["server"] = server
    try:
        # 重新创建实例，使每次应用生命周期都有独立的 session manager。
        mcp_state["app"] = server.streamable_http_app()
        async with server.session_manager.run():
            yield
    finally:
        stop_scheduler()
        mcp_state.pop("app", None)
        mcp_state.pop("server", None)
        close_chroma_client()

app = FastAPI(
    title=settings.app_name,
    version="0.9.0",
    description="商业资讯与客户服务的 Agent 系统 API",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(TraceIdMiddleware)
app.add_middleware(MCPProxyMiddleware, mcp_state=mcp_state)
register_exception_handlers(app)
app.include_router(auth_router)
app.include_router(sessions_router)
app.include_router(chat_router)
app.include_router(skills_router)
app.include_router(workflows_router)
app.include_router(subscriptions_router)
app.include_router(agent_router)
app.include_router(account_router)


@app.get("/", tags=["system"])
def root() -> dict[str, str]:
    """根路径提示，避免浏览器访问 / 时看到 404。"""
    return {
        "name": settings.app_name,
        "docs": "/docs",
        "health": "/health",
    }


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    """最小健康检查。"""
    return {"status": "ok", "env": settings.app_env}
