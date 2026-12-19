"""Skill 注册、版本、启停、调用与审计接口。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse

from app.api.auth import get_current_user
from app.core.errors import AppError
from app.core.responses import ok
from app.core.tracing import get_trace_id
from app.db.models import User
from app.skills.base import SkillContext
from app.skills.manifest import SkillInvokeRequest, SkillManifest
from app.skills.registry import (
    activate_skill_version,
    get_skill,
    invoke_skill,
    list_skill_calls,
    list_skill_versions,
    list_skills,
    register_manifest,
    set_skill_enabled,
)

router = APIRouter(prefix="/api/v1/skills", tags=["skills"])


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role != "ADMIN":
        raise AppError(403, 40301, "需要管理员权限")
    return current_user


@router.get("", summary="已启用 Skill 列表")
def list_enabled_skills(
    request: Request,
    current_user: User = Depends(get_current_user),
) -> JSONResponse:
    items = list_skills()
    return ok(request, {"items": items, "total": len(items)})


@router.post("", summary="注册 Skill 新版本")
def register_skill(
    payload: SkillManifest,
    request: Request,
    admin: User = Depends(require_admin),
) -> JSONResponse:
    item = register_manifest(
        payload.model_dump(mode="json"), owner_name=admin.username
    )
    return ok(request, item, status_code=201)


@router.get("/{skill_id}", summary="Skill 当前版本详情")
def read_skill(
    skill_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
) -> JSONResponse:
    return ok(request, get_skill(skill_id))


@router.post("/{skill_id}/enable", summary="启用 Skill")
def enable_skill(
    skill_id: str,
    request: Request,
    admin: User = Depends(require_admin),
) -> JSONResponse:
    return ok(request, set_skill_enabled(skill_id, True))


@router.post("/{skill_id}/disable", summary="停用 Skill")
def disable_skill(
    skill_id: str,
    request: Request,
    admin: User = Depends(require_admin),
) -> JSONResponse:
    return ok(request, set_skill_enabled(skill_id, False))


@router.get("/{skill_id}/versions", summary="Skill 版本列表")
def read_skill_versions(
    skill_id: str,
    request: Request,
    admin: User = Depends(require_admin),
) -> JSONResponse:
    items = list_skill_versions(skill_id)
    return ok(request, {"items": items, "total": len(items)})


@router.post("/{skill_id}/versions/{version}/activate", summary="切换或回滚 Skill 版本")
def activate_version(
    skill_id: str,
    version: str,
    request: Request,
    admin: User = Depends(require_admin),
) -> JSONResponse:
    return ok(request, activate_skill_version(skill_id, version))


@router.post("/{skill_id}/invoke", summary="调用 Skill 当前版本")
def call_skill(
    skill_id: str,
    payload: SkillInvokeRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
) -> JSONResponse:
    result = invoke_skill(
        skill_id,
        payload.arguments,
        SkillContext(
            user_id=current_user.id,
            role=current_user.role,
            trace_id=get_trace_id(request),
        ),
    )
    return ok(request, result)


@router.get("/{skill_id}/calls", summary="Skill 调用审计")
def read_skill_calls(
    skill_id: str,
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    admin: User = Depends(require_admin),
) -> JSONResponse:
    items = list_skill_calls(skill_id, limit=limit)
    return ok(request, {"items": items, "total": len(items)})
