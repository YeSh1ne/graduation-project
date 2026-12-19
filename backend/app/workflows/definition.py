"""工作流定义、节点契约与静态校验。"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

_ID = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
_VERSION = re.compile(r"^\d+\.\d+\.\d+$")


class WorkflowNode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=64)
    type: Literal["start", "memory", "skill", "condition", "llm", "human", "end"]
    next: str | None = None
    skill_id: str | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)
    max_messages: int = Field(default=6, ge=0, le=20)
    input_from: str | None = None
    prompt_id: str | None = None
    field: str | None = None
    operator: Literal["gt", "ge", "eq", "ne", "exists"] = "exists"
    value: Any = None
    on_true: str | None = None
    on_false: str | None = None
    max_retries: int = Field(default=0, ge=0, le=3)
    answer: str | None = None


class WorkflowDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workflow_id: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=1, max_length=128)
    version: str
    description: str = Field(min_length=1, max_length=2000)
    enabled: bool = True
    persist_conversation: bool = False
    nodes: list[WorkflowNode] = Field(min_length=2, max_length=50)

    @model_validator(mode="after")
    def validate_definition(self):
        if not _ID.fullmatch(self.workflow_id):
            raise ValueError("workflow_id 只能包含小写字母、数字和下划线")
        if not _VERSION.fullmatch(self.version):
            raise ValueError("version 必须使用 major.minor.patch 格式")
        ids = [node.id for node in self.nodes]
        if len(ids) != len(set(ids)):
            raise ValueError("节点 id 不能重复")
        if any(not _ID.fullmatch(node.id) for node in self.nodes):
            raise ValueError("节点 id 只能包含小写字母、数字和下划线")
        if sum(node.type == "start" for node in self.nodes) != 1:
            raise ValueError("工作流必须且只能有一个 start 节点")
        if not any(node.type == "end" for node in self.nodes):
            raise ValueError("工作流至少需要一个 end 节点")

        by_id = {node.id: node for node in self.nodes}
        for node in self.nodes:
            references = [node.next, node.on_true, node.on_false]
            for target in references:
                if target is not None and target not in by_id:
                    raise ValueError(f"节点 {node.id} 指向不存在的节点 {target}")
            if node.type == "skill" and (not node.skill_id or not node.next):
                raise ValueError("skill 节点必须配置 skill_id 和 next")
            if node.type == "llm" and (
                not node.input_from or not node.prompt_id or not node.next
            ):
                raise ValueError("llm 节点必须配置 input_from、prompt_id 和 next")
            if node.type == "condition" and (
                not node.field or not node.on_true or not node.on_false
            ):
                raise ValueError("condition 节点必须配置 field、on_true 和 on_false")
            if node.type in {"start", "memory"} and not node.next:
                raise ValueError(f"{node.type} 节点必须配置 next")
            if node.type in {"start", "memory", "skill", "condition", "llm", "human"}:
                if node.answer is not None:
                    raise ValueError("只有 end 节点可以配置固定 answer")

        start = next(node for node in self.nodes if node.type == "start")
        reachable: set[str] = set()

        def visit(node_id: str, path: set[str]) -> None:
            if node_id in path:
                raise ValueError("第一版工作流不允许循环回边")
            if node_id in reachable:
                return
            reachable.add(node_id)
            node = by_id[node_id]
            for target in (node.next, node.on_true, node.on_false):
                if target:
                    visit(target, path | {node_id})

        visit(start.id, set())
        unreachable = set(ids) - reachable
        if unreachable:
            raise ValueError(f"存在从 start 不可达的节点：{sorted(unreachable)}")
        return self
