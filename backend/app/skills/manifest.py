"""Skill manifest、注册与调用请求的数据契约。"""

from __future__ import annotations

import re
from typing import Any, Literal

from jsonschema import Draft202012Validator
from pydantic import BaseModel, ConfigDict, Field, field_validator

_SKILL_ID = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
_VERSION = re.compile(r"^\d+\.\d+\.\d+$")
_ENTRY = re.compile(
    r"^app\.skills\.packages\.[a-z][a-z0-9_]*\.scripts\.[a-z][a-z0-9_]*:[a-z_][a-z0-9_]*$"
)


class SkillManifest(BaseModel):
    """可持久化的 Skill 清单；禁止未声明字段。"""

    model_config = ConfigDict(extra="forbid")

    skill_id: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=1, max_length=128)
    version: str
    description: str = Field(min_length=1, max_length=2000)
    entry: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    permissions: list[str] = Field(default_factory=list, max_length=16)
    data_scope: Literal["public", "self", "service"] = "public"
    timeout_seconds: float = Field(default=10.0, gt=0, le=120)
    enabled: bool = True
    examples: list[dict[str, Any]] = Field(default_factory=list, max_length=10)

    @field_validator("skill_id")
    @classmethod
    def validate_skill_id(cls, value: str) -> str:
        if not _SKILL_ID.fullmatch(value):
            raise ValueError("skill_id 只能包含小写字母、数字和下划线，并以字母开头")
        return value

    @field_validator("version")
    @classmethod
    def validate_version(cls, value: str) -> str:
        if not _VERSION.fullmatch(value):
            raise ValueError("version 必须使用 major.minor.patch 格式")
        return value

    @field_validator("entry")
    @classmethod
    def validate_entry(cls, value: str) -> str:
        if not _ENTRY.fullmatch(value):
            raise ValueError("entry 必须指向已部署的 app.skills.<module>:<function>")
        return value

    @field_validator("input_schema", "output_schema")
    @classmethod
    def validate_json_schema(cls, value: dict[str, Any]) -> dict[str, Any]:
        Draft202012Validator.check_schema(value)
        if value.get("type") != "object":
            raise ValueError("Skill 输入输出 Schema 的顶层类型必须是 object")
        return value

    @field_validator("permissions")
    @classmethod
    def validate_permissions(cls, value: list[str]) -> list[str]:
        normalized: list[str] = []
        for item in value:
            permission = item.strip()
            if not permission or len(permission) > 128:
                raise ValueError("permissions 包含空值或超长权限名")
            if permission not in normalized:
                normalized.append(permission)
        return normalized


class SkillInvokeRequest(BaseModel):
    arguments: dict[str, Any] = Field(default_factory=dict)


class RolePermissionsUpdate(BaseModel):
    """管理员覆盖某个角色（USER / SERVICE）的 Skill 权限集合。"""

    model_config = ConfigDict(extra="forbid")

    permissions: list[str] = Field(default_factory=list, max_length=64)
