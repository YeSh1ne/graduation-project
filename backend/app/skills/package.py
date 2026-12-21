"""主流 Agent Skills 风格的 Skill 包加载与校验。

每个 Skill 是 `app/skills/packages/<skill_id>/` 下的一个目录：
- `SKILL.md`：入口文档，YAML frontmatter 必须包含 `name` 与 `description`，
  正文是给模型/开发者看的使用说明（何时使用、动作、约束、示例）；
- `manifest.json`：本系统可执行契约（入口函数、输入输出 Schema、权限、超时等）；
- `scripts/adapter.py`：该 Skill 专属的 Python 适配器，`entry` 必须指向本包 scripts 目录。

`SKILL.md` 的 frontmatter 与 `manifest.json` 的 `skill_id` / `description` 必须一致，
避免“文档说一套、注册执行另一套”。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from app.core.errors import AppError

_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,63}$")


@dataclass(frozen=True)
class SkillPackage:
    """一个 Skill 包目录解析后的只读视图。"""

    directory: Path
    skill_md_path: Path
    manifest_path: Path
    name: str
    description: str
    metadata: dict[str, Any]
    body: str
    manifest: dict[str, Any]


def _parse_frontmatter(text: str, path: Path) -> tuple[dict[str, Any], str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise AppError(400, 40002, "SKILL.md 缺少 YAML frontmatter", str(path))
    try:
        end = next(index for index in range(1, len(lines)) if lines[index].strip() == "---")
    except StopIteration as exc:
        raise AppError(400, 40002, "SKILL.md frontmatter 未闭合", str(path)) from exc
    raw = "\n".join(lines[1:end])
    try:
        parsed = yaml.safe_load(raw) if raw.strip() else None
    except yaml.YAMLError as exc:
        raise AppError(400, 40002, "SKILL.md frontmatter 不是合法 YAML", str(exc)) from exc
    if not isinstance(parsed, dict):
        raise AppError(400, 40002, "SKILL.md frontmatter 必须是映射", str(path))
    body = "\n".join(lines[end + 1 :]).strip()
    return parsed, body


def load_skill_package(directory: Path) -> SkillPackage:
    """读取并校验单个 Skill 包目录。"""
    directory = Path(directory)
    skill_md_path = directory / "SKILL.md"
    manifest_path = directory / "manifest.json"
    if not skill_md_path.is_file():
        raise AppError(400, 40002, "Skill 包缺少 SKILL.md", str(directory))
    if not manifest_path.is_file():
        raise AppError(400, 40002, "Skill 包缺少 manifest.json", str(directory))

    frontmatter, body = _parse_frontmatter(
        skill_md_path.read_text(encoding="utf-8"), skill_md_path
    )
    name = frontmatter.get("name")
    description = frontmatter.get("description")
    if not isinstance(name, str) or not _NAME_RE.fullmatch(name):
        raise AppError(
            400,
            40002,
            "SKILL.md 的 name 只能包含小写字母、数字、连字符或下划线，长度 2～64",
            str(skill_md_path),
        )
    if not isinstance(description, str) or not description.strip():
        raise AppError(400, 40002, "SKILL.md 缺少非空 description", str(skill_md_path))
    description = description.strip()
    if len(description) > 1024:
        raise AppError(400, 40002, "SKILL.md 的 description 不能超过 1024 字符", str(skill_md_path))
    if not body:
        raise AppError(400, 40002, "SKILL.md 正文不能为空", str(skill_md_path))

    metadata = frontmatter.get("metadata") or {}
    if not isinstance(metadata, dict):
        raise AppError(400, 40002, "SKILL.md 的 metadata 必须是映射", str(skill_md_path))
    compatibility = frontmatter.get("compatibility")
    if compatibility is not None and (not isinstance(compatibility, str) or len(compatibility) > 500):
        raise AppError(400, 40002, "SKILL.md 的 compatibility 必须是不超过 500 字符的字符串", str(skill_md_path))
    license_value = frontmatter.get("license")
    if license_value is not None and not isinstance(license_value, str):
        raise AppError(400, 40002, "SKILL.md 的 license 必须是字符串", str(skill_md_path))

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AppError(400, 40002, "Skill manifest.json 读取失败", str(exc)) from exc
    if not isinstance(manifest, dict):
        raise AppError(400, 40002, "Skill manifest.json 必须是 JSON 对象", str(manifest_path))
    if manifest.get("skill_id") != name:
        raise AppError(
            400,
            40002,
            "SKILL.md 的 name 与 manifest.json 的 skill_id 不一致",
            {"name": name, "skill_id": manifest.get("skill_id")},
        )
    if str(manifest.get("description", "")).strip() != description:
        raise AppError(
            400,
            40002,
            "SKILL.md 的 description 与 manifest.json 的 description 不一致",
            str(skill_md_path),
        )
    expected_entry = f"app.skills.packages.{name}.scripts."
    if not isinstance(manifest.get("entry"), str) or not manifest["entry"].startswith(expected_entry):
        raise AppError(
            400,
            40002,
            "manifest.json 的入口必须位于当前 Skill 包的 scripts 目录",
            {"expected_prefix": expected_entry, "entry": manifest.get("entry")},
        )

    return SkillPackage(
        directory=directory,
        skill_md_path=skill_md_path,
        manifest_path=manifest_path,
        name=name,
        description=description,
        metadata=dict(metadata),
        body=body,
        manifest=manifest,
    )


def iter_skill_packages(packages_dir: Path) -> list[SkillPackage]:
    """按目录名顺序加载 packages 目录下全部 Skill 包。"""
    packages_dir = Path(packages_dir)
    if not packages_dir.is_dir():
        raise AppError(500, 50004, "Skill 包目录不存在", str(packages_dir))
    packages: list[SkillPackage] = []
    seen: set[str] = set()
    for directory in sorted(
        item
        for item in packages_dir.iterdir()
        if item.is_dir() and not item.name.startswith(("__", "."))
    ):
        package = load_skill_package(directory)
        if package.directory.name != package.name:
            raise AppError(
                400,
                40002,
                "Skill 包目录名必须与 SKILL.md 的 name 一致",
                {"directory": package.directory.name, "name": package.name},
            )
        if package.name in seen:
            raise AppError(400, 40002, "Skill 包名称重复", package.name)
        seen.add(package.name)
        packages.append(package)
    return packages