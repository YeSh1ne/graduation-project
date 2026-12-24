"""动态 Skill 包生命周期：上传校验、在线安装/升级与卸载。

管理员上传 ZIP 后依次经过：
1. 压缩包体积、文件数量、路径穿越与文件类型校验；
2. `SKILL.md` + `manifest.json` 结构与一致性校验（`load_skill_package`）；
3. 将包目录原子替换到 `app/skills/packages/<skill_id>/`；
4. 清理该 Skill 的旧 Python 模块缓存并立即导入新适配器；
5. 注册/切换当前版本，刷新 `SKILL.md` 指令缓存。

代码仍运行在 FastAPI 进程内，因此安装接口必须仅管理员可用；这属于受信任
插件扩展，不是安全沙箱。
"""

from __future__ import annotations

import importlib
import io
import json
import re
import shutil
import sys
import types
import uuid
import zipfile
from pathlib import Path
from typing import Any

from pydantic import ValidationError as PydanticValidationError
from sqlalchemy import select

from app.core.config import settings
from app.core.errors import AppError
from app.db import SessionLocal
from app.db.models import Skill
from app.skills.manifest import SkillManifest
from app.skills.package import load_skill_package
from app.skills.registry import (
    PACKAGE_DIR,
    list_skill_packages,
    purge_skill_modules,
    refresh_skill_package,
    register_manifest,
)

_ALLOWED_SUFFIXES = frozenset(
    {".py", ".md", ".json", ".txt", ".yaml", ".yml", ".csv", ".toml"}
)
_IGNORED_NAMES = frozenset({".DS_Store", "Thumbs.db"})
_WINDOWS_DRIVE = re.compile(r"^[A-Za-z]:")


def _package_error(message: str, details: Any = None) -> AppError:
    return AppError(400, 40002, message, details)


def _normalize_member_path(raw_name: str) -> str | None:
    """规范化 ZIP 成员路径；返回 None 表示忽略的系统垃圾文件。"""
    name = str(raw_name or "").replace("\\", "/").strip()
    if not name or "\x00" in name:
        raise _package_error("Skill 包包含非法文件路径", raw_name)
    if name.startswith("/") or _WINDOWS_DRIVE.match(name):
        raise _package_error("Skill 包不能包含绝对路径", raw_name)
    parts: list[str] = []
    for part in name.split("/"):
        if part in {"", "."}:
            continue
        if part == "..":
            raise _package_error("Skill 包不能包含上级目录路径（..）", raw_name)
        parts.append(part)
    if not parts:
        return None
    if parts[0] == "__MACOSX" or parts[-1] in _IGNORED_NAMES:
        return None
    parts = [part for part in parts if part != "__pycache__"]
    if not parts:
        return None
    return "/".join(parts)


def _safe_member_text(info: zipfile.ZipInfo) -> str:
    """尽力还原 ZIP 内的 UTF-8 文件名，兼容未设置 UTF-8 标志的中文包。"""
    if info.flag_bits & 0x800:
        return info.filename
    try:
        raw = info.filename.encode("cp437")
    except UnicodeEncodeError:
        return info.filename
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return info.filename


def _strip_package_root(paths: list[str]) -> tuple[str, list[str]]:
    """支持“文件直接在 ZIP 根目录”和“单一顶层目录包裹”两种打包方式。"""
    names = set(paths)
    if "manifest.json" in names:
        return "", paths
    top_levels = {item.split("/", 1)[0] for item in paths}
    if len(top_levels) == 1:
        root = next(iter(top_levels))
        prefix = f"{root}/"
        if f"{prefix}manifest.json" in names:
            return prefix, paths
    raise _package_error(
        "Skill 压缩包必须在根目录包含 manifest.json，或整体位于单一顶层目录内"
    )


def _read_zip_entries(content: bytes) -> list[tuple[str, bytes]]:
    if not content:
        raise _package_error("上传的 Skill 包为空")
    if len(content) > settings.skill_package_max_bytes:
        raise AppError(
            400,
            40001,
            f"Skill 压缩包不能超过 {settings.skill_package_max_bytes} 字节",
            {"size": len(content)},
        )
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile as exc:
        raise _package_error("上传文件不是合法的 ZIP 压缩包") from exc

    entries: list[tuple[str, bytes]] = []
    total_uncompressed = 0
    with archive:
        for info in archive.infolist():
            if info.is_dir() or info.filename.endswith(("/", "\\")):
                continue
            if info.flag_bits & 0x1:
                raise _package_error("Skill 压缩包不能包含加密文件", info.filename)
            normalized = _normalize_member_path(_safe_member_text(info))
            if normalized is None:
                continue
            suffix = Path(normalized).suffix.lower()
            if suffix not in _ALLOWED_SUFFIXES:
                raise _package_error(
                    "Skill 包包含不支持的文件类型",
                    {"file": normalized, "allowed": sorted(_ALLOWED_SUFFIXES)},
                )
            if info.file_size > settings.skill_package_max_uncompressed_bytes:
                raise _package_error("Skill 包内单个文件过大", normalized)
            total_uncompressed += int(info.file_size)
            if total_uncompressed > settings.skill_package_max_uncompressed_bytes:
                raise AppError(
                    400,
                    40001,
                    "Skill 包解压后总大小超过限制",
                    {"limit": settings.skill_package_max_uncompressed_bytes},
                )
            if len(entries) + 1 > settings.skill_package_max_files:
                raise AppError(
                    400,
                    40001,
                    f"Skill 包内文件数量不能超过 {settings.skill_package_max_files}",
                )
            try:
                data = archive.read(info)
            except (RuntimeError, zipfile.BadZipFile) as exc:
                raise _package_error("Skill 包读取失败", normalized) from exc
            entries.append((normalized, data))

    if not entries:
        raise _package_error("Skill 压缩包中没有可用文件")
    prefix, _ = _strip_package_root([name for name, _ in entries])
    if prefix:
        entries = [
            (name[len(prefix) :], data)
            for name, data in entries
            if name.startswith(prefix)
        ]
    names = {name for name, _ in entries}
    if "manifest.json" not in names or "SKILL.md" not in names:
        raise _package_error("Skill 包必须包含 SKILL.md 与 manifest.json")
    return entries


def _validate_manifest_shape(payload: dict[str, Any]) -> SkillManifest:
    try:
        return SkillManifest.model_validate(payload)
    except PydanticValidationError as exc:
        details = [
            {"loc": list(error["loc"]), "msg": error["msg"]} for error in exc.errors()
        ]
        raise AppError(400, 40002, "Skill manifest 校验失败", details) from exc


def _remove_pycache(directory: Path) -> None:
    for cache_dir in directory.rglob("__pycache__"):
        if cache_dir.is_dir():
            shutil.rmtree(cache_dir, ignore_errors=True)


def _preload_adapter(entry: str, skill_dir: Path) -> None:
    """直接编译源码加载入口模块，绕开可能过期的 import/pyc 缓存。"""
    module_name = entry.split(":", 1)[0]
    parts = module_name.split(".")
    if (
        len(parts) != 6
        or parts[:3] != ["app", "skills", "packages"]
        or parts[4] != "scripts"
    ):
        return
    parent_name = ".".join(parts[:-1])
    module_file = skill_dir / "scripts" / f"{parts[-1]}.py"
    if not module_file.is_file():
        raise AppError(
            400,
            40003,
            "Skill 适配器文件不存在",
            {"entry": entry, "expected": str(module_file.name)},
        )
    try:
        importlib.import_module(parent_name)
        source = module_file.read_text(encoding="utf-8")
        module = types.ModuleType(module_name)
        module.__file__ = str(module_file)
        module.__package__ = parent_name
        module.__loader__ = None
        code = compile(source, str(module_file), "exec")
        sys.modules[module_name] = module
        exec(code, module.__dict__)
    except Exception as exc:
        sys.modules.pop(module_name, None)
        raise AppError(400, 40003, "Skill 适配器健康检查失败", str(exc)) from exc


def _extract_entries(entries: list[tuple[str, bytes]], staging_root: Path) -> None:
    staging_root.mkdir(parents=True, exist_ok=False)
    resolved_root = staging_root.resolve()
    for relative, data in entries:
        target = (staging_root / relative).resolve()
        if resolved_root not in target.parents and target != resolved_root:
            raise _package_error("Skill 包文件路径越界", relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


def _existing_skill(skill_id: str) -> Skill | None:
    with SessionLocal() as db:
        return db.scalar(select(Skill).where(Skill.skill_id == skill_id))


def _installed_disk_version(skill_id: str) -> str | None:
    manifest_path = PACKAGE_DIR / skill_id / "manifest.json"
    if not manifest_path.is_file():
        return None
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return str(data.get("version") or "") or None


def install_skill_package(
    filename: str,
    content: bytes,
    *,
    owner_name: str,
) -> dict[str, Any]:
    """校验并在线安装/升级一个 Skill ZIP 包，失败时恢复原包与缓存。"""
    if not str(filename or "").lower().endswith(".zip"):
        raise AppError(400, 40001, "请上传 .zip 格式的 Skill 包")
    entries = _read_zip_entries(content)
    token = uuid.uuid4().hex[:10]
    staging_root = PACKAGE_DIR / f".staging_{token}"
    backup_dir = PACKAGE_DIR / f".backup_{token}"
    target_dir = PACKAGE_DIR / "_pending"  # 校验后再确定实际 skill_id

    try:
        _extract_entries(entries, staging_root)
        package = load_skill_package(staging_root)
        manifest = _validate_manifest_shape(dict(package.manifest))
        target_dir = PACKAGE_DIR / manifest.skill_id

        existing = _existing_skill(manifest.skill_id)
        if existing is not None and existing.owner_name == "builtin":
            raise AppError(409, 40904, "内置 Skill 不能通过上传覆盖")
        if target_dir.exists() and existing is None:
            raise AppError(409, 40904, "同名 Skill 包目录已存在，无法在线覆盖")

        current_version = existing.current_version if existing is not None else None
        disk_version = _installed_disk_version(manifest.skill_id)
        if manifest.version in {current_version, disk_version}:
            raise AppError(
                409,
                40904,
                f"Skill {manifest.skill_id} 版本 {manifest.version} 已安装，请递增 version 后上传",
            )

        had_existing_dir = target_dir.exists()
        if had_existing_dir:
            target_dir.rename(backup_dir)
        staging_root.rename(target_dir)
        _remove_pycache(target_dir)

        try:
            purge_skill_modules(manifest.skill_id)
            importlib.invalidate_caches()
            # 从新包文件直接加载适配器，避免 import 查找缓存命中旧代码；
            # 同时做健康检查，无效入口不会写入数据库。
            _preload_adapter(manifest.entry, target_dir)
            from app.skills.registry import _load_entry

            _load_entry(manifest.entry)
            item = register_manifest(
                manifest.model_dump(mode="json"),
                owner_name=owner_name,
                preserve_state=existing is not None,
            )
            refresh_skill_package(manifest.skill_id)
            item["instructions"] = package.body
            item["package_installed"] = True
            item["source"] = "uploaded"
            return item
        except Exception:
            if target_dir.exists():
                shutil.rmtree(target_dir, ignore_errors=True)
            if backup_dir.exists():
                backup_dir.rename(target_dir)
            purge_skill_modules(manifest.skill_id)
            try:
                refresh_skill_package(manifest.skill_id)
            except AppError:
                pass
            raise
        finally:
            if backup_dir.exists():
                shutil.rmtree(backup_dir, ignore_errors=True)
    finally:
        if staging_root.exists():
            shutil.rmtree(staging_root, ignore_errors=True)


def list_installed_packages() -> list[dict[str, Any]]:
    """列出磁盘上所有 Skill 包，并合并数据库中的启停/版本/来源信息。"""
    packages = list_skill_packages()
    with SessionLocal() as db:
        rows = {
            row.skill_id: row
            for row in db.scalars(select(Skill)).all()
        }
        result: list[dict[str, Any]] = []
        for package in packages:
            row = rows.get(package.name)
            owner = row.owner_name if row is not None else "disk"
            result.append(
                {
                    "skill_id": package.name,
                    "name": package.manifest.get("name", package.description),
                    "version": (
                        row.current_version
                        if row is not None
                        else package.manifest.get("version")
                    ),
                    "disk_version": package.manifest.get("version"),
                    "description": package.description,
                    "permissions": list(package.manifest.get("permissions") or []),
                    "data_scope": package.manifest.get("data_scope", "public"),
                    "enabled": bool(row.enabled) if row is not None else False,
                    "registered": row is not None,
                    "source": "builtin" if owner == "builtin" else "uploaded",
                    "owner_name": owner,
                }
            )
        return result


def uninstall_skill_package(skill_id: str) -> dict[str, Any]:
    """卸载动态上传的 Skill：删除包目录、缓存与数据库记录；保留历史调用审计。"""
    with SessionLocal() as db:
        skill = db.scalar(select(Skill).where(Skill.skill_id == skill_id))
        if skill is None:
            raise AppError(404, 40404, "Skill 不存在")
        if skill.owner_name == "builtin":
            raise AppError(409, 40904, "内置 Skill 不能卸载")
        db.delete(skill)
        db.commit()

    target_dir = PACKAGE_DIR / skill_id
    if target_dir.is_dir():
        shutil.rmtree(target_dir)
    purge_skill_modules(skill_id)
    refresh_skill_package(skill_id)
    return {"skill_id": skill_id, "deleted": True}