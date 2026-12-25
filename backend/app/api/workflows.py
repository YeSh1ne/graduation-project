"""工作流定义、执行与运行记录接口。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.api.auth import get_current_user
from app.api.skills import require_admin
from app.core.rate_limit import enforce_api_rate_limit
from app.core.responses import ok
from app.core.tracing import get_trace_id
from app.db.models import User
from app.workflows.definition import WorkflowDefinition
from app.workflows.engine import run_workflow
from app.workflows.registry import (
    activate_workflow_version,
    get_admin_workflow,
    get_workflow,
    get_workflow_run,
    list_admin_workflow_runs,
    list_admin_workflows,
    list_workflow_runs,
    list_workflows,
    parse_definition,
    register_definition,
    set_workflow_enabled,
)

router = APIRouter(prefix="/api/v1", tags=["workflows"])


class WorkflowRunRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: int | None = None


@router.get("/workflows", summary="已启用工作流列表")
def list_enabled_workflows(
    request: Request,
    current_user: User = Depends(get_current_user),
) -> JSONResponse:
    items = list_workflows()
    return ok(request, {"items": items, "total": len(items)})


@router.post("/workflows", summary="注册工作流新版本")
def register_workflow(
    payload: WorkflowDefinition,
    request: Request,
    admin: User = Depends(require_admin),
) -> JSONResponse:
    return ok(
        request,
        register_definition(payload.model_dump(mode="json")),
        status_code=201,
    )


@router.get("/workflows/{workflow_id}", summary="工作流当前版本定义")
def read_workflow(
    workflow_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
) -> JSONResponse:
    return ok(request, get_workflow(workflow_id))


@router.post("/workflows/{workflow_id}/validate", summary="校验工作流定义")
def validate_workflow(
    workflow_id: str,
    payload: WorkflowDefinition,
    request: Request,
    admin: User = Depends(require_admin),
) -> JSONResponse:
    if payload.workflow_id != workflow_id:
        from app.core.errors import AppError

        raise AppError(400, 40006, "路径与定义中的 workflow_id 不一致")
    definition = parse_definition(payload.model_dump(mode="json"))
    return ok(request, {"valid": True, "workflow_id": definition.workflow_id})


@router.post("/workflows/{workflow_id}/run", summary="执行工作流")
def execute_workflow(
    workflow_id: str,
    payload: WorkflowRunRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
) -> JSONResponse:
    enforce_api_rate_limit(current_user)
    result = run_workflow(
        workflow_id,
        message=payload.message,
        user_id=current_user.id,
        role=current_user.role,
        conversation_id=payload.conversation_id,
        trace_id=get_trace_id(request),
    )
    return ok(request, result)


@router.get("/admin/workflows", summary="管理员查看全部工作流（含停用）")
def admin_list_workflows(
    request: Request,
    admin: User = Depends(require_admin),
) -> JSONResponse:
    items = list_admin_workflows()
    return ok(request, {"items": items, "total": len(items)})


@router.get("/admin/workflows/{workflow_id}", summary="管理员查看工作流定义与版本")
def admin_read_workflow(
    workflow_id: str,
    request: Request,
    admin: User = Depends(require_admin),
) -> JSONResponse:
    return ok(request, get_admin_workflow(workflow_id))


@router.post("/admin/workflows/{workflow_id}/enable", summary="管理员启用工作流")
def admin_enable_workflow(
    workflow_id: str,
    request: Request,
    admin: User = Depends(require_admin),
) -> JSONResponse:
    return ok(request, set_workflow_enabled(workflow_id, True))


@router.post("/admin/workflows/{workflow_id}/disable", summary="管理员停用工作流")
def admin_disable_workflow(
    workflow_id: str,
    request: Request,
    admin: User = Depends(require_admin),
) -> JSONResponse:
    return ok(request, set_workflow_enabled(workflow_id, False))


@router.post(
    "/admin/workflows/{workflow_id}/versions/{version}/activate",
    summary="管理员切换工作流当前版本",
)
def admin_activate_workflow_version(
    workflow_id: str,
    version: str,
    request: Request,
    admin: User = Depends(require_admin),
) -> JSONResponse:
    return ok(request, activate_workflow_version(workflow_id, version))


@router.get("/admin/workflows/{workflow_id}/runs", summary="管理员查看工作流全局执行记录")
def admin_read_workflow_runs(
    workflow_id: str,
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    status: str | None = Query(default=None, max_length=24),
    admin: User = Depends(require_admin),
) -> JSONResponse:
    return ok(
        request,
        list_admin_workflow_runs(
            workflow_id,
            limit=limit,
            offset=offset,
            status=status,
        ),
    )


@router.get("/workflow-runs", summary="当前用户的工作流执行记录")
def read_workflow_runs(
    request: Request,
    conversation_id: int | None = Query(default=None, ge=1),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
) -> JSONResponse:
    items = list_workflow_runs(
        user_id=current_user.id,
        conversation_id=conversation_id,
        limit=limit,
    )
    return ok(request, {"items": items, "total": len(items)})


@router.get("/workflow-runs/{run_id}", summary="工作流执行状态与节点结果")
def read_workflow_run(
    run_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
) -> JSONResponse:
    return ok(
        request,
        get_workflow_run(
            run_id,
            user_id=current_user.id,
            admin=current_user.role == "ADMIN",
        ),
    )
