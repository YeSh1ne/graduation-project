"""工作流定义注册、版本状态与运行记录查询。"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db import SessionLocal
from app.db.base import utcnow
from app.db.models import User, Workflow, WorkflowRun, WorkflowVersion
from app.workflows.definition import WorkflowDefinition

_DEFINITION_DIR = Path(__file__).resolve().parent / "definitions"


def parse_definition(payload: Mapping[str, Any]) -> WorkflowDefinition:
    try:
        return WorkflowDefinition.model_validate(dict(payload))
    except ValidationError as exc:
        details = [
            {"loc": list(error["loc"]), "msg": error["msg"]}
            for error in exc.errors()
        ]
        raise AppError(400, 40006, "工作流定义校验失败", details) from exc


def _get_row(db: Session, workflow_id: str) -> Workflow:
    workflow = db.scalar(
        select(Workflow).where(Workflow.workflow_id == workflow_id)
    )
    if workflow is None:
        raise AppError(404, 40406, "工作流不存在")
    return workflow


def _current_version(db: Session, workflow: Workflow) -> WorkflowVersion:
    version = db.scalar(
        select(WorkflowVersion).where(
            WorkflowVersion.workflow_id == workflow.id,
            WorkflowVersion.version == workflow.current_version,
        )
    )
    if version is None:
        raise AppError(500, 50007, "工作流当前版本记录缺失")
    return version


def _workflow_dict(db: Session, workflow: Workflow) -> dict[str, Any]:
    version = _current_version(db, workflow)
    data = dict(version.definition)
    data.update(
        {
            "enabled": workflow.enabled,
            "current_version": workflow.current_version,
            "created_at": workflow.created_at.isoformat() if workflow.created_at else None,
            "updated_at": workflow.updated_at.isoformat() if workflow.updated_at else None,
        }
    )
    return data


def register_definition(
    payload: Mapping[str, Any], *, preserve_state: bool = False
) -> dict[str, Any]:
    definition = parse_definition(payload)
    data = definition.model_dump(mode="json")
    with SessionLocal() as db:
        workflow = db.scalar(
            select(Workflow).where(Workflow.workflow_id == definition.workflow_id)
        )
        existing_workflow = workflow is not None
        previous_enabled = workflow.enabled if workflow else definition.enabled
        if workflow is None:
            workflow = Workflow(
                workflow_id=definition.workflow_id,
                name=definition.name,
                description=definition.description,
                current_version=definition.version,
                enabled=definition.enabled,
            )
            db.add(workflow)
            db.flush()
        version = db.scalar(
            select(WorkflowVersion).where(
                WorkflowVersion.workflow_id == workflow.id,
                WorkflowVersion.version == definition.version,
            )
        )
        version_already_registered = version is not None
        if version is not None and version.definition != data:
            raise AppError(409, 40906, "同一工作流版本内容不同，请递增版本号")
        if version is None:
            version = WorkflowVersion(
                workflow_id=workflow.id,
                version=definition.version,
                definition=data,
                status="ACTIVE",
            )
            db.add(version)
            db.flush()
        # 管理员可能已把当前版本切回旧版本：启动同步时，如果磁盘版本已经登记过，
        # 保留管理员选择的 current_version（回滚在重启后仍生效）；只有新版本首次
        # 被发现时才自动切到新版本。
        keep_admin_current = bool(
            preserve_state
            and existing_workflow
            and version_already_registered
            and workflow.current_version != definition.version
        )
        versions = db.scalars(
            select(WorkflowVersion).where(
                WorkflowVersion.workflow_id == workflow.id
            )
        ).all()
        if keep_admin_current:
            current = next(
                (row for row in versions if row.version == workflow.current_version),
                None,
            )
            if current is None:
                keep_admin_current = False
        if keep_admin_current:
            for row in versions:
                if row.id == current.id:
                    row.status = "ACTIVE" if workflow.enabled else "DISABLED"
                else:
                    row.status = "DEPRECATED"
            workflow.name = current.definition.get("name") or workflow.name
            workflow.description = (
                current.definition.get("description") or workflow.description
            )
            workflow.enabled = previous_enabled
        else:
            for row in versions:
                row.status = "ACTIVE" if row.id == version.id else "DEPRECATED"
            workflow.name = definition.name
            workflow.description = definition.description
            workflow.current_version = definition.version
            workflow.enabled = previous_enabled if preserve_state else definition.enabled
            if not workflow.enabled:
                version.status = "DISABLED"
        db.commit()
        return _workflow_dict(db, workflow)


def list_workflows(*, include_disabled: bool = False) -> list[dict[str, Any]]:
    with SessionLocal() as db:
        stmt = select(Workflow).order_by(Workflow.workflow_id)
        if not include_disabled:
            stmt = stmt.where(Workflow.enabled.is_(True))
        return [_workflow_dict(db, row) for row in db.scalars(stmt).all()]


def get_workflow(
    workflow_id: str, *, include_disabled: bool = False
) -> dict[str, Any]:
    with SessionLocal() as db:
        workflow = _get_row(db, workflow_id)
        if not include_disabled and not workflow.enabled:
            raise AppError(404, 40406, "工作流不存在或已停用")
        return _workflow_dict(db, workflow)


def run_dict(run: WorkflowRun) -> dict[str, Any]:
    return {
        "run_id": run.id,
        "workflow_id": run.state.get("workflow_id", str(run.workflow_id)),
        "workflow_version": run.workflow_version,
        "conversation_id": run.conversation_id,
        "user_id": run.user_id,
        "status": run.status,
        "state": run.state,
        "trace_id": run.trace_id,
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
    }


def get_workflow_run(run_id: int, *, user_id: int, admin: bool = False) -> dict[str, Any]:
    with SessionLocal() as db:
        run = db.get(WorkflowRun, run_id)
        if run is None or (not admin and run.user_id != user_id):
            raise AppError(404, 40407, "工作流执行记录不存在")
        return run_dict(run)


def list_workflow_runs(
    *, user_id: int, conversation_id: int | None = None, limit: int = 50
) -> list[dict[str, Any]]:
    with SessionLocal() as db:
        stmt = select(WorkflowRun).where(WorkflowRun.user_id == user_id)
        if conversation_id is not None:
            stmt = stmt.where(WorkflowRun.conversation_id == conversation_id)
        rows = db.scalars(
            stmt.order_by(WorkflowRun.id.desc()).limit(limit)
        ).all()
        return [run_dict(row) for row in rows]


def _iso(value: Any) -> str | None:
    return value.isoformat() if value else None


def _duration_ms(started_at: Any, finished_at: Any) -> int | None:
    if not started_at or not finished_at:
        return None
    return max(0, int((finished_at - started_at).total_seconds() * 1000))


def _version_admin_dict(row: WorkflowVersion, *, current_version: str) -> dict[str, Any]:
    definition = row.definition or {}
    return {
        "version": row.version,
        "status": row.status,
        "current": row.version == current_version,
        "name": definition.get("name"),
        "description": definition.get("description"),
        "node_count": len(definition.get("nodes", [])),
        "definition": definition,
        "created_at": _iso(row.created_at),
    }


def _run_summary_dict(run: WorkflowRun, username: str | None = None) -> dict[str, Any]:
    state = run.state or {}
    answer = state.get("answer")
    answer_text = answer if isinstance(answer, str) else ("" if answer is None else str(answer))
    error = state.get("error") or state.get("error_message")
    return {
        "run_id": run.id,
        "workflow_id": state.get("workflow_id", str(run.workflow_id)),
        "workflow_version": run.workflow_version,
        "conversation_id": run.conversation_id,
        "user_id": run.user_id,
        "username": username,
        "status": run.status,
        "trace_id": run.trace_id,
        "started_at": _iso(run.started_at),
        "finished_at": _iso(run.finished_at),
        "duration_ms": _duration_ms(run.started_at, run.finished_at),
        "answer_preview": answer_text[:200] if answer_text else None,
        "error": str(error)[:300] if error else None,
    }


def _admin_workflow_detail(db: Session, workflow: Workflow) -> dict[str, Any]:
    current = _current_version(db, workflow)
    definition = dict(current.definition or {})
    versions = db.scalars(
        select(WorkflowVersion)
        .where(WorkflowVersion.workflow_id == workflow.id)
        .order_by(WorkflowVersion.id.desc())
    ).all()
    run_count = db.scalar(
        select(func.count(WorkflowRun.id)).where(WorkflowRun.workflow_id == workflow.id)
    ) or 0
    return {
        "workflow_id": workflow.workflow_id,
        "name": workflow.name,
        "description": workflow.description,
        "enabled": workflow.enabled,
        "current_version": workflow.current_version,
        "node_count": len(definition.get("nodes", [])),
        "definition": definition,
        "nodes": definition.get("nodes", []),
        "version_count": len(versions),
        "run_count": int(run_count),
        "created_at": _iso(workflow.created_at),
        "updated_at": _iso(workflow.updated_at),
        "versions": [
            _version_admin_dict(row, current_version=workflow.current_version)
            for row in versions
        ],
    }


def list_admin_workflows() -> list[dict[str, Any]]:
    """管理员查看全部工作流（含停用），带版本数、执行次数与最近一次执行摘要。"""
    with SessionLocal() as db:
        workflows = db.scalars(select(Workflow).order_by(Workflow.workflow_id)).all()
        version_counts = dict(
            db.execute(
                select(WorkflowVersion.workflow_id, func.count(WorkflowVersion.id))
                .group_by(WorkflowVersion.workflow_id)
            ).all()
        )
        run_counts = dict(
            db.execute(
                select(WorkflowRun.workflow_id, func.count(WorkflowRun.id))
                .group_by(WorkflowRun.workflow_id)
            ).all()
        )
        latest_subq = (
            select(
                WorkflowRun.workflow_id.label("wf_id"),
                func.max(WorkflowRun.id).label("max_run_id"),
            )
            .group_by(WorkflowRun.workflow_id)
            .subquery()
        )
        latest_rows = db.execute(
            select(WorkflowRun, User.username)
            .join(latest_subq, WorkflowRun.id == latest_subq.c.max_run_id)
            .outerjoin(User, User.id == WorkflowRun.user_id)
        ).all()
        latest_by_wf = {
            run.workflow_id: _run_summary_dict(run, username)
            for run, username in latest_rows
        }
        items: list[dict[str, Any]] = []
        for workflow in workflows:
            version = _current_version(db, workflow)
            definition = version.definition or {}
            items.append(
                {
                    "workflow_id": workflow.workflow_id,
                    "name": workflow.name,
                    "description": workflow.description,
                    "enabled": workflow.enabled,
                    "current_version": workflow.current_version,
                    "node_count": len(definition.get("nodes", [])),
                    "version_count": int(version_counts.get(workflow.id, 0)),
                    "run_count": int(run_counts.get(workflow.id, 0)),
                    "last_run": latest_by_wf.get(workflow.id),
                    "created_at": _iso(workflow.created_at),
                    "updated_at": _iso(workflow.updated_at),
                }
            )
        return items


def get_admin_workflow(workflow_id: str) -> dict[str, Any]:
    with SessionLocal() as db:
        workflow = _get_row(db, workflow_id)
        return _admin_workflow_detail(db, workflow)


def set_workflow_enabled(workflow_id: str, enabled: bool) -> dict[str, Any]:
    with SessionLocal() as db:
        workflow = _get_row(db, workflow_id)
        workflow.enabled = enabled
        version = _current_version(db, workflow)
        version.status = "ACTIVE" if enabled else "DISABLED"
        db.commit()
        return _admin_workflow_detail(db, workflow)


def activate_workflow_version(workflow_id: str, version_number: str) -> dict[str, Any]:
    """切换当前版本用于回滚；启动同步时同版本已登记会保留该选择。"""
    with SessionLocal() as db:
        workflow = _get_row(db, workflow_id)
        target = db.scalar(
            select(WorkflowVersion).where(
                WorkflowVersion.workflow_id == workflow.id,
                WorkflowVersion.version == version_number,
            )
        )
        if target is None:
            raise AppError(404, 40406, "工作流版本不存在")
        for row in db.scalars(
            select(WorkflowVersion).where(
                WorkflowVersion.workflow_id == workflow.id
            )
        ).all():
            row.status = "ACTIVE" if row.id == target.id else "DEPRECATED"
        workflow.current_version = target.version
        workflow.name = target.definition.get("name") or workflow.name
        workflow.description = (
            target.definition.get("description") or workflow.description
        )
        if not workflow.enabled:
            target.status = "DISABLED"
        db.commit()
        return _admin_workflow_detail(db, workflow)


def list_admin_workflow_runs(
    workflow_id: str,
    *,
    limit: int = 20,
    offset: int = 0,
    status: str | None = None,
) -> dict[str, Any]:
    with SessionLocal() as db:
        workflow = _get_row(db, workflow_id)
        filters = [WorkflowRun.workflow_id == workflow.id]
        if status:
            filters.append(WorkflowRun.status == status)
        total = db.scalar(
            select(func.count(WorkflowRun.id)).where(*filters)
        ) or 0
        rows = db.execute(
            select(WorkflowRun, User.username)
            .outerjoin(User, User.id == WorkflowRun.user_id)
            .where(*filters)
            .order_by(WorkflowRun.id.desc())
            .offset(offset)
            .limit(limit)
        ).all()
        return {
            "workflow_id": workflow.workflow_id,
            "items": [_run_summary_dict(run, username) for run, username in rows],
            "total": int(total),
            "limit": limit,
            "offset": offset,
        }


def register_configured_workflows() -> list[dict[str, Any]]:
    registered: list[dict[str, Any]] = []
    for path in sorted(_DEFINITION_DIR.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        registered.append(register_definition(payload, preserve_state=True))
    return registered
