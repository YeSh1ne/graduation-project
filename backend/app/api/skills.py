"""Skill 注册、版本、启停、调用与审计接口。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.responses import JSONResponse

from app.api.auth import get_current_user
from app.core.config import settings
from app.core.errors import AppError
from app.core.responses import ok
from app.core.tracing import get_trace_id
from app.db.models import User
from app.skills.base import SkillContext
from app.skills.lifecycle import (
    install_skill_package,
    list_installed_packages,
    uninstall_skill_package,
)
from app.skills.manifest import RolePermissionsUpdate, SkillInvokeRequest, SkillManifest
from app.skills.registry import (
    activate_skill_version,
    get_skill,
    invoke_skill,
    list_role_permissions,
    list_skill_calls,
    list_skill_versions,
    list_skills,
    register_manifest,
    set_role_permissions,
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
    include_disabled: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
) -> JSONResponse:
    # 仅管理员可以查看停用项；普通用户即使传 include_disabled 也只看到启用项。
    items = list_skills(
        include_disabled=bool(include_disabled and current_user.role == "ADMIN")
    )
    return ok(request, {"items": items, "total": len(items)})


@router.get("/packages", summary="Skill 包列表（管理员）")
def read_skill_packages(
    request: Request,
    admin: User = Depends(require_admin),
) -> JSONResponse:
    items = list_installed_packages()
    return ok(request, {"items": items, "total": len(items)})


@router.post("/install", summary="上传 ZIP 在线安装或升级 Skill（管理员）")
async def install_skill(
    request: Request,
    file: UploadFile = File(...),
    admin: User = Depends(require_admin),
) -> JSONResponse:
    limit = settings.skill_package_max_bytes
    content = await file.read(limit + 1)
    if len(content) > limit:
        raise AppError(400, 40001, f"Skill 压缩包不能超过 {limit} 字节")
    item = install_skill_package(
        file.filename or "", content, owner_name=admin.username
    )
    return ok(request, item, status_code=201)


@router.delete("/{skill_id}/package", summary="卸载动态 Skill 包（管理员）")
def delete_skill_package(
    skill_id: str,
    request: Request,
    admin: User = Depends(require_admin),
) -> JSONResponse:
    return ok(request, uninstall_skill_package(skill_id))


@router.get("/permissions", summary="角色 Skill 权限策略（管理员）")
def read_role_permissions(
    request: Request,
    admin: User = Depends(require_admin),
) -> JSONResponse:
    return ok(request, list_role_permissions())


@router.put("/roles/{role}/permissions", summary="覆盖角色 Skill 权限（管理员）")
def update_role_permissions(
    role: str,
    payload: RolePermissionsUpdate,
    request: Request,
    admin: User = Depends(require_admin),
) -> JSONResponse:
    updated = set_role_permissions(role, payload.permissions)
    return ok(request, {**list_role_permissions(), "updated": updated})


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
