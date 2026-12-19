"""业务 Skill 的调用上下文与适配器协议。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class SkillContext:
    """由服务端注入的调用身份，客户端不能伪造用户 ID。"""

    user_id: int | None
    role: str = "USER"
    trace_id: str | None = None
    run_id: int | None = None


class SkillAdapter(Protocol):
    def __call__(
        self, arguments: dict[str, Any], context: SkillContext
    ) -> dict[str, Any]: ...
