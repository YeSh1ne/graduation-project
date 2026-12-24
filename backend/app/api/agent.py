"""P2 Agent Runtime 接口：运行、单条查询与当前用户运行列表。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.agent.runtime import get_agent_run, list_agent_runs, run_agent
from app.api.auth import get_current_user
from app.core.rate_limit import enforce_api_rate_limit
from app.core.responses import ok
from app.core.tracing import get_trace_id
from app.db.models import User

router = APIRouter(prefix="/api/v1", tags=["agent"])


class AgentRunRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: int | None = None
    confirm: bool = False


@router.post("/agent/run", summary="运行 Agent（同步返回完整运行记录）")
def execute_agent(
    payload: AgentRunRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
) -> JSONResponse:
    enforce_api_rate_limit(current_user)
    result = run_agent(
        payload.message,
        current_user,
        conversation_id=payload.conversation_id,
        trace_id=get_trace_id(request),
        confirm=payload.confirm,
    )
    return ok(request, result)


@router.get("/agent-runs", summary="当前用户的 Agent 运行记录")
def read_agent_runs(
    request: Request,
    conversation_id: int | None = Query(default=None, ge=1),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
) -> JSONResponse:
    items = list_agent_runs(
        user_id=current_user.id,
        conversation_id=conversation_id,
        limit=limit,
    )
    return ok(request, {"items": items, "total": len(items)})


@router.get("/agent-runs/{run_id}", summary="Agent 运行状态、步骤与结果")
def read_agent_run(
    run_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
) -> JSONResponse:
    return ok(
        request,
        get_agent_run(
            run_id,
            user_id=current_user.id,
            admin=current_user.role == "ADMIN",
        ),
    )