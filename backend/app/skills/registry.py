"""Skill 注册、版本、权限、校验、超时执行与调用审计。"""

from __future__ import annotations

import importlib
import re
import sys
import time
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema import ValidationError as JsonSchemaValidationError
from pydantic import ValidationError as PydanticValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db import SessionLocal
from app.db.models import Skill, SkillRolePolicy, SkillVersion, ToolCall
from app.skills.base import SkillContext
from app.skills.manifest import SkillManifest
from app.skills.package import SkillPackage, iter_skill_packages

PACKAGE_DIR = Path(__file__).resolve().parent / "packages"
_PACKAGE_DIR = PACKAGE_DIR
_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="skill")
_PACKAGE_CACHE: dict[str, SkillPackage] = {}
# 默认角色权限；数据库 `skill_role_policies` 存在对应角色记录时以数据库策略为准。
# ADMIN 在 _check_permissions 中直接放行全部权限。
DEFAULT_ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "USER": frozenset(
        {"news:search", "product:search", "subscription:manage", "notification:push"}
    ),
    "SERVICE": frozenset({"news:search"}),
}
# 兼容旧调用方与文档命名；运行时实际授权请调用 get_role_permissions()。
ROLE_PERMISSIONS = DEFAULT_ROLE_PERMISSIONS
_MUTABLE_ROLES = ("USER", "SERVICE")
_PERMISSION_RE = re.compile(r"^[a-z][a-z0-9_.-]{0,63}:[a-z][a-z0-9_.-]{0,63}$")
_MAX_PERMISSIONS_PER_ROLE = 64


def get_role_permissions(role: str) -> frozenset[str]:
    """读取角色权限；有数据库策略时以策略为准，否则回退内置默认值。"""
    normalized = str(role or "").upper()
    if normalized in _MUTABLE_ROLES:
        try:
            with SessionLocal() as db:
                row = db.scalar(
                    select(SkillRolePolicy).where(SkillRolePolicy.role == normalized)
                )
                if row is not None:
                    return frozenset(str(item) for item in (row.permissions or []))
        except Exception:
            # 应用启动早期或未建表时仍允许使用默认权限；建表后立即以数据库为准。
            pass
    return DEFAULT_ROLE_PERMISSIONS.get(normalized, frozenset())


def list_role_permissions() -> dict[str, Any]:
    """返回可编辑角色权限、默认值与当前所有 Skill 声明的权限集合。"""
    available: set[str] = set()
    for defaults in DEFAULT_ROLE_PERMISSIONS.values():
        available.update(defaults)
    for manifest in list_skills(include_disabled=True):
        available.update(str(item) for item in manifest.get("permissions", []))
    return {
        "roles": {role: sorted(get_role_permissions(role)) for role in _MUTABLE_ROLES},
        "defaults": {role: sorted(values) for role, values in DEFAULT_ROLE_PERMISSIONS.items()},
        "available": sorted(available),
        "admin_bypass": True,
    }


def set_role_permissions(role: str, permissions: list[str]) -> dict[str, Any]:
    """覆盖某个非管理员角色的 Skill 权限集合（允许为空列表）。"""
    normalized_role = str(role or "").upper()
    if normalized_role not in _MUTABLE_ROLES:
        raise AppError(400, 40001, "仅支持配置 USER 或 SERVICE 角色权限")
    cleaned: list[str] = []
    for raw in permissions:
        permission = str(raw or "").strip()
        if not permission or not _PERMISSION_RE.fullmatch(permission):
            raise AppError(
                400,
                40001,
                "权限名格式无效，应形如 domain:action（小写字母、数字、点、横线或下划线）",
                {"permission": permission},
            )
        if permission not in cleaned:
            cleaned.append(permission)
    if len(cleaned) > _MAX_PERMISSIONS_PER_ROLE:
        raise AppError(400, 40001, f"单个角色最多配置 {_MAX_PERMISSIONS_PER_ROLE} 项权限")
    cleaned.sort()
    with SessionLocal() as db:
        row = db.scalar(
            select(SkillRolePolicy).where(SkillRolePolicy.role == normalized_role)
        )
        if row is None:
            db.add(SkillRolePolicy(role=normalized_role, permissions=cleaned))
        else:
            row.permissions = cleaned
        db.commit()
    return {
        "role": normalized_role,
        "permissions": sorted(get_role_permissions(normalized_role)),
    }


def is_mcp_callable(manifest: Mapping[str, Any]) -> bool:
    """MCP（SERVICE 身份）可发现/调用的 Skill：非 self 作用域且权限被 SERVICE 覆盖。"""
    if manifest.get("data_scope") == "self":
        return False
    permissions = set(manifest.get("permissions", []))
    return permissions <= get_role_permissions("SERVICE")


def _load_entry(entry: str):
    """只加载已部署在 app.skills 单级模块中的审核适配器。"""
    module_name, function_name = entry.split(":", 1)
    try:
        module = importlib.import_module(module_name)
        handler = getattr(module, function_name)
    except (ImportError, AttributeError) as exc:
        raise AppError(400, 40003, "Skill 适配器健康检查失败", str(exc)) from exc
    if not callable(handler):
        raise AppError(400, 40003, "Skill 适配器入口不是可调用函数")
    return handler


def _parse_manifest(payload: Mapping[str, Any]) -> SkillManifest:
    try:
        manifest = SkillManifest.model_validate(dict(payload))
    except PydanticValidationError as exc:
        details = [
            {"loc": list(error["loc"]), "msg": error["msg"]}
            for error in exc.errors()
        ]
        raise AppError(400, 40002, "Skill manifest 校验失败", details) from exc
    _load_entry(manifest.entry)
    return manifest


def _get_row(db: Session, skill_id: str) -> Skill:
    skill = db.scalar(select(Skill).where(Skill.skill_id == skill_id))
    if skill is None:
        raise AppError(404, 40404, "Skill 不存在")
    return skill


def _current_version(db: Session, skill: Skill) -> SkillVersion:
    version = db.scalar(
        select(SkillVersion).where(
            SkillVersion.skill_id == skill.id,
            SkillVersion.version == skill.current_version,
        )
    )
    if version is None:
        raise AppError(500, 50004, "Skill 当前版本记录缺失")
    return version


def _skill_dict(db: Session, skill: Skill) -> dict[str, Any]:
    version = _current_version(db, skill)
    manifest = dict(version.manifest)
    manifest["enabled"] = skill.enabled
    manifest["current_version"] = skill.current_version
    manifest["owner_name"] = skill.owner_name
    manifest["created_at"] = skill.created_at.isoformat() if skill.created_at else None
    manifest["updated_at"] = skill.updated_at.isoformat() if skill.updated_at else None
    package = _PACKAGE_CACHE.get(skill.skill_id)
    if package is not None:
        manifest["instructions"] = package.body
    manifest["package_installed"] = package is not None or (
        PACKAGE_DIR / skill.skill_id
    ).is_dir()
    manifest["source"] = "builtin" if skill.owner_name == "builtin" else "uploaded"
    return manifest


def list_skill_packages() -> list[SkillPackage]:
    """返回 packages 目录下已加载的 Skill 包（按 skill_id 排序）。"""
    if not _PACKAGE_CACHE:
        _refresh_package_cache()
    return [_PACKAGE_CACHE[key] for key in sorted(_PACKAGE_CACHE)]


def _refresh_package_cache() -> None:
    _PACKAGE_CACHE.clear()
    for package in iter_skill_packages(_PACKAGE_DIR):
        _PACKAGE_CACHE[package.name] = package


def refresh_skill_package(skill_id: str) -> SkillPackage | None:
    """重新读取单个 Skill 包并更新缓存；目录不存在时移除缓存项。"""
    directory = PACKAGE_DIR / skill_id
    if not directory.is_dir():
        _PACKAGE_CACHE.pop(skill_id, None)
        return None
    from app.skills.package import load_skill_package

    package = load_skill_package(directory)
    if package.name != skill_id:
        raise AppError(
            400,
            40002,
            "Skill 包目录名必须与 SKILL.md 的 name 一致",
            {"directory": skill_id, "name": package.name},
        )
    _PACKAGE_CACHE[skill_id] = package
    return package


def purge_skill_modules(skill_id: str) -> None:
    """清理指定 Skill 的已导入 Python 模块，使新上传的适配器代码立即生效。"""
    prefix = f"app.skills.packages.{skill_id}"
    for name in list(sys.modules):
        if name == prefix or name.startswith(prefix + "."):
            sys.modules.pop(name, None)
    importlib.invalidate_caches()


def get_skill_instructions(skill_id: str) -> str | None:
    """读取 Skill 的 SKILL.md 正文；未找到包时返回 None。"""
    if skill_id not in _PACKAGE_CACHE:
        try:
            refresh_skill_package(skill_id)
        except AppError:
            return None
    package = _PACKAGE_CACHE.get(skill_id)
    return package.body if package is not None else None


def register_manifest(
    payload: Mapping[str, Any],
    *,
    owner_name: str = "local",
    preserve_state: bool = False,
) -> dict[str, Any]:
    """注册新版本并切换当前指针；同名同版本必须保持内容不变。"""
    manifest = _parse_manifest(payload)
    data = manifest.model_dump(mode="json")
    with SessionLocal() as db:
        skill = db.scalar(select(Skill).where(Skill.skill_id == manifest.skill_id))
        previous_enabled = skill.enabled if skill is not None else manifest.enabled
        previous_owner = skill.owner_name if skill is not None else owner_name
        if skill is None:
            skill = Skill(
                skill_id=manifest.skill_id,
                name=manifest.name,
                description=manifest.description,
                current_version=manifest.version,
                enabled=manifest.enabled,
                owner_name=owner_name,
            )
            db.add(skill)
            db.flush()

        version = db.scalar(
            select(SkillVersion).where(
                SkillVersion.skill_id == skill.id,
                SkillVersion.version == manifest.version,
            )
        )
        if version is not None and version.manifest != data:
            raise AppError(409, 40904, "同一 Skill 版本已存在且内容不同，请递增版本号")
        if version is None:
            version = SkillVersion(
                skill_id=skill.id,
                version=manifest.version,
                manifest=data,
                status="ACTIVE",
            )
            db.add(version)
            db.flush()

        for row in db.scalars(
            select(SkillVersion).where(SkillVersion.skill_id == skill.id)
        ).all():
            row.status = "ACTIVE" if row.id == version.id else "DEPRECATED"
        skill.name = manifest.name
        skill.description = manifest.description
        skill.current_version = manifest.version
        skill.enabled = previous_enabled if preserve_state else manifest.enabled
        skill.owner_name = previous_owner if preserve_state else owner_name
        if not skill.enabled:
            version.status = "DISABLED"
        db.commit()
        return _skill_dict(db, skill)


def list_skills(*, include_disabled: bool = False) -> list[dict[str, Any]]:
    with SessionLocal() as db:
        stmt = select(Skill).order_by(Skill.skill_id)
        if not include_disabled:
            stmt = stmt.where(Skill.enabled.is_(True))
        return [_skill_dict(db, skill) for skill in db.scalars(stmt).all()]


def get_skill(skill_id: str, *, include_disabled: bool = False) -> dict[str, Any]:
    with SessionLocal() as db:
        skill = _get_row(db, skill_id)
        if not include_disabled and not skill.enabled:
            raise AppError(404, 40404, "Skill 不存在或已停用")
        return _skill_dict(db, skill)


def list_skill_versions(skill_id: str) -> list[dict[str, Any]]:
    with SessionLocal() as db:
        skill = _get_row(db, skill_id)
        rows = db.scalars(
            select(SkillVersion)
            .where(SkillVersion.skill_id == skill.id)
            .order_by(SkillVersion.id.desc())
        ).all()
        return [
            {
                "skill_id": skill.skill_id,
                "version": row.version,
                "status": row.status,
                "current": row.version == skill.current_version,
                "manifest": row.manifest,
                "created_at": row.created_at.isoformat() if row.created_at else None,
            }
            for row in rows
        ]


def set_skill_enabled(skill_id: str, enabled: bool) -> dict[str, Any]:
    with SessionLocal() as db:
        skill = _get_row(db, skill_id)
        skill.enabled = enabled
        version = _current_version(db, skill)
        version.status = "ACTIVE" if enabled else "DISABLED"
        db.commit()
        return _skill_dict(db, skill)


def activate_skill_version(skill_id: str, version_number: str) -> dict[str, Any]:
    """切换当前版本，用于回滚；不修改或删除历史 manifest。"""
    with SessionLocal() as db:
        skill = _get_row(db, skill_id)
        target = db.scalar(
            select(SkillVersion).where(
                SkillVersion.skill_id == skill.id,
                SkillVersion.version == version_number,
            )
        )
        if target is None:
            raise AppError(404, 40405, "Skill 版本不存在")
        for row in db.scalars(
            select(SkillVersion).where(SkillVersion.skill_id == skill.id)
        ).all():
            row.status = "ACTIVE" if row.id == target.id else "DEPRECATED"
        skill.current_version = version_number
        skill.name = target.manifest["name"]
        skill.description = target.manifest["description"]
        if not skill.enabled:
            target.status = "DISABLED"
        db.commit()
        return _skill_dict(db, skill)


def _validate_instance(schema: dict[str, Any], value: Any, label: str) -> None:
    try:
        Draft202012Validator(schema).validate(value)
    except JsonSchemaValidationError as exc:
        location = "/".join(str(item) for item in exc.absolute_path)
        raise AppError(
            400 if label == "输入" else 500,
            40005 if label == "输入" else 50005,
            f"Skill {label}参数校验失败",
            {"path": location, "error": exc.message},
        ) from exc


def _check_permissions(manifest: dict[str, Any], context: SkillContext) -> None:
    if manifest.get("data_scope") == "self" and context.user_id is None:
        raise AppError(403, 40302, "该 Skill 需要已登录用户身份")
    if context.role == "ADMIN":
        return
    granted = get_role_permissions(context.role)
    missing = [item for item in manifest.get("permissions", []) if item not in granted]
    if missing:
        raise AppError(403, 40303, "没有调用该 Skill 的权限", {"missing": missing})


def _record_call(
    *,
    manifest: dict[str, Any],
    context: SkillContext,
    arguments: dict[str, Any],
    result: dict[str, Any] | None,
    status: str,
    latency_ms: int,
    error: str | None,
) -> None:
    with SessionLocal() as db:
        db.add(
            ToolCall(
                skill_id=manifest["skill_id"],
                tool_name=manifest["skill_id"],
                version=manifest["version"],
                user_id=context.user_id,
                run_id=context.run_id,
                trace_id=context.trace_id,
                args_json=arguments,
                result_json=result,
                status=status,
                latency_ms=latency_ms,
                error=(error or None) and (error or "")[:2000],
            )
        )
        db.commit()


def invoke_skill(
    skill_id: str,
    arguments: Mapping[str, Any] | None,
    context: SkillContext,
) -> dict[str, Any]:
    """执行当前启用版本，并记录成功、业务错误、异常和超时。"""
    manifest = get_skill(skill_id, include_disabled=True)
    args = dict(arguments or {})
    if not manifest["enabled"]:
        raise AppError(409, 40905, "Skill 已停用，不能调用")

    started = time.perf_counter()
    result: dict[str, Any] | None = None
    try:
        _check_permissions(manifest, context)
        _validate_instance(manifest["input_schema"], args, "输入")
        handler = _load_entry(manifest["entry"])
        future = _EXECUTOR.submit(handler, args, context)
        try:
            result = future.result(timeout=float(manifest["timeout_seconds"]))
        except FutureTimeoutError:
            future.cancel()
            raise AppError(504, 50401, "Skill 调用超时") from None
        _validate_instance(manifest["output_schema"], result, "输出")
    except AppError as exc:
        latency_ms = round((time.perf_counter() - started) * 1000)
        status = "TIMEOUT" if exc.status_code == 504 else "ERROR"
        _record_call(
            manifest=manifest,
            context=context,
            arguments=args,
            result=None,
            status=status,
            latency_ms=latency_ms,
            error=exc.message,
        )
        raise
    except Exception as exc:
        latency_ms = round((time.perf_counter() - started) * 1000)
        _record_call(
            manifest=manifest,
            context=context,
            arguments=args,
            result=None,
            status="ERROR",
            latency_ms=latency_ms,
            error=str(exc),
        )
        raise AppError(500, 50006, "Skill 执行失败", str(exc)) from exc

    latency_ms = round((time.perf_counter() - started) * 1000)
    _record_call(
        manifest=manifest,
        context=context,
        arguments=args,
        result=result,
        status="OK",
        latency_ms=latency_ms,
        error=None,
    )
    return {
        "skill_id": manifest["skill_id"],
        "version": manifest["version"],
        "status": "OK",
        "latency_ms": latency_ms,
        "result": result,
    }


def list_skill_calls(skill_id: str, *, limit: int = 50) -> list[dict[str, Any]]:
    with SessionLocal() as db:
        _get_row(db, skill_id)
        rows = db.scalars(
            select(ToolCall)
            .where(ToolCall.skill_id == skill_id)
            .order_by(ToolCall.id.desc())
            .limit(limit)
        ).all()
        return [
            {
                "id": row.id,
                "skill_id": row.skill_id,
                "version": row.version,
                "user_id": row.user_id,
                "trace_id": row.trace_id,
                "args_json": row.args_json,
                "result_json": row.result_json,
                "status": row.status,
                "latency_ms": row.latency_ms,
                "error": row.error,
                "created_at": row.created_at.isoformat() if row.created_at else None,
            }
            for row in rows
        ]


def register_configured_skills() -> list[dict[str, Any]]:
    """加载 packages/<skill_id>/ 下的 SKILL.md + manifest.json。

    新增 Skill 只需增加一个包目录并部署对应适配器，无需修改 Agent 核心；
    `SKILL.md` 同时作为模型可见的使用说明随注册结果提供给运行时。
    """
    _refresh_package_cache()
    registered: list[dict[str, Any]] = []
    for package in list_skill_packages():
        registered.append(
            register_manifest(package.manifest, owner_name="builtin", preserve_state=True)
        )
    return registered
