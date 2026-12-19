"""工作流定义注册、版本状态与运行记录查询。"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db import SessionLocal
from app.db.models import Workflow, WorkflowRun, WorkflowVersion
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
        for row in db.scalars(
            select(WorkflowVersion).where(
                WorkflowVersion.workflow_id == workflow.id
            )
        ).all():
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


def register_configured_workflows() -> list[dict[str, Any]]:
    registered: list[dict[str, Any]] = []
    for path in sorted(_DEFINITION_DIR.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        registered.append(register_definition(payload, preserve_state=True))
    return registered
