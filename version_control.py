import os
import json
import shutil
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Optional

from config_manager import ConfigManager
from logger import get_logger
from utils import (
    get_file_info,
    safe_copy,
    safe_delete,
    get_file_hash,
    get_timestamp_string,
    format_size,
)


class VersionInfo:
    """版本信息类"""

    def __init__(
        self,
        version_id: str,
        file_path: str,
        version_path: str,
        timestamp: datetime,
        size: int,
        hash_value: str,
        comment: str = "",
    ):
        self.version_id = version_id
        self.file_path = file_path
        self.version_path = version_path
        self.timestamp = timestamp
        self.size = size
        self.hash_value = hash_value
        self.comment = comment

    def to_dict(self) -> Dict:
        return {
            "version_id": self.version_id,
            "file_path": self.file_path,
            "version_path": self.version_path,
            "timestamp": self.timestamp.isoformat(),
            "size": self.size,
            "hash_value": self.hash_value,
            "comment": self.comment,
        }

    @classmethod
    def from_dict(cls, data: Dict) -> "VersionInfo":
        return cls(
            version_id=data["version_id"],
            file_path=data["file_path"],
            version_path=data["version_path"],
            timestamp=datetime.fromisoformat(data["timestamp"]),
            size=data["size"],
            hash_value=data["hash_value"],
            comment=data.get("comment", ""),
        )


class VersionManager:
    """版本管理器"""

    def __init__(self):
        self.config = ConfigManager()
        self.logger = get_logger()
        self.version_dir = self.config.version_dir
        self.manifest_file = self.version_dir / "manifest.json"
        self._manifest: Dict[str, List[VersionInfo]] = self._load_manifest()

    def _load_manifest(self) -> Dict[str, List[VersionInfo]]:
        """加载版本清单"""
        if not self.manifest_file.exists():
            return {}

        try:
            with open(self.manifest_file, "r", encoding="utf-8") as f:
                data = json.load(f)

            manifest = {}
            for file_path, versions_data in data.items():
                manifest[file_path] = [
                    VersionInfo.from_dict(v) for v in versions_data
                ]
            return manifest
        except (json.JSONDecodeError, IOError):
            return {}

    def _save_manifest(self):
        """保存版本清单"""
        try:
            data = {}
            for file_path, versions in self._manifest.items():
                data[file_path] = [v.to_dict() for v in versions]

            self.version_dir.mkdir(parents=True, exist_ok=True)
            with open(self.manifest_file, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            return True
        except IOError:
            return False

    def create_version(self, file_path: str, comment: str = "") -> Optional[VersionInfo]:
        """为文件创建新版本"""
        path = Path(file_path)

        if not path.exists() or not path.is_file():
            self.logger.warning(f"无法为不存在的文件创建版本: {file_path}")
            return None

        file_info = get_file_info(file_path)
        if not file_info:
            return None

        version_id = get_timestamp_string()
        relative_path = str(path)

        existing_versions = self._manifest.get(relative_path, [])
        if existing_versions:
            latest_version = existing_versions[-1]
            if (
                latest_version.size == file_info["size"]
                and latest_version.hash_value == file_info["hash"]
            ):
                self.logger.debug(f"文件未变化，跳过版本创建: {file_path}")
                return None

        version_file_name = f"{version_id}_{path.name}"
        version_subdir = self._get_version_subdir(relative_path)
        version_path = version_subdir / version_file_name

        try:
            version_subdir.mkdir(parents=True, exist_ok=True)
            safe_copy(file_path, version_path)

            version_info = VersionInfo(
                version_id=version_id,
                file_path=relative_path,
                version_path=str(version_path),
                timestamp=datetime.now(),
                size=file_info["size"],
                hash_value=file_info["hash"] or "",
                comment=comment,
            )

            if relative_path not in self._manifest:
                self._manifest[relative_path] = []
            self._manifest[relative_path].append(version_info)

            self._cleanup_old_versions(relative_path)
            self._save_manifest()

            self.logger.version(f"创建新版本: {file_path} -> {version_id}")
            return version_info

        except Exception as e:
            self.logger.error(f"创建版本失败: {file_path}, 错误: {e}")
            return None

    def _get_version_subdir(self, relative_path: str) -> Path:
        """获取版本存储子目录（基于原文件路径的哈希）"""
        import hashlib

        path_hash = hashlib.md5(relative_path.encode("utf-8")).hexdigest()[:8]
        return self.version_dir / "files" / path_hash

    def _cleanup_old_versions(self, file_path: str):
        """清理旧版本，保留配置的最大数量"""
        max_versions = self.config.max_versions
        versions = self._manifest.get(file_path, [])

        if len(versions) <= max_versions:
            return

        versions_to_remove = versions[:-max_versions]
        remaining_versions = versions[-max_versions:]

        for version in versions_to_remove:
            try:
                version_path = Path(version.version_path)
                if version_path.exists():
                    version_path.unlink()
                self.logger.version(f"删除旧版本: {version.version_id}")
            except Exception as e:
                self.logger.error(f"删除旧版本失败: {e}")

        self._manifest[file_path] = remaining_versions

    def get_versions(self, file_path: str) -> List[VersionInfo]:
        """获取文件的所有版本"""
        return self._manifest.get(str(Path(file_path)), [])

    def get_latest_version(self, file_path: str) -> Optional[VersionInfo]:
        """获取文件的最新版本"""
        versions = self.get_versions(file_path)
        return versions[-1] if versions else None

    def rollback_to_version(
        self, file_path: str, version_id: str, target_path: Optional[str] = None
    ) -> bool:
        """回滚到指定版本"""
        versions = self.get_versions(file_path)
        target_version = None

        for version in versions:
            if version.version_id == version_id:
                target_version = version
                break

        if not target_version:
            self.logger.warning(f"未找到版本: {version_id}")
            return False

        version_path = Path(target_version.version_path)
        if not version_path.exists():
            self.logger.warning(f"版本文件不存在: {version_path}")
            return False

        if target_path is None:
            target_path = file_path

        try:
            safe_copy(version_path, target_path)
            self.logger.version(f"回滚到版本: {version_id} -> {target_path}")
            return True
        except Exception as e:
            self.logger.error(f"回滚失败: {e}")
            return False

    def delete_version(self, file_path: str, version_id: str) -> bool:
        """删除指定版本"""
        versions = self._manifest.get(file_path, [])
        version_to_delete = None
        index_to_delete = -1

        for i, version in enumerate(versions):
            if version.version_id == version_id:
                version_to_delete = version
                index_to_delete = i
                break

        if not version_to_delete:
            return False

        try:
            version_path = Path(version_to_delete.version_path)
            if version_path.exists():
                version_path.unlink()

            del versions[index_to_delete]
            if not versions:
                del self._manifest[file_path]

            self._save_manifest()
            self.logger.version(f"删除版本: {version_id}")
            return True
        except Exception as e:
            self.logger.error(f"删除版本失败: {e}")
            return False

    def list_all_versioned_files(self) -> List[str]:
        """列出所有有版本记录的文件"""
        return list(self._manifest.keys())

    def get_version_stats(self) -> Dict:
        """获取版本统计信息"""
        total_versions = 0
        total_size = 0
        file_count = len(self._manifest)

        for versions in self._manifest.values():
            total_versions += len(versions)
            for version in versions:
                total_size += version.size

        return {
            "file_count": file_count,
            "total_versions": total_versions,
            "total_size": total_size,
            "total_size_formatted": format_size(total_size),
        }

    def clear_all_versions(self) -> bool:
        """清理所有版本"""
        try:
            if self.version_dir.exists():
                shutil.rmtree(self.version_dir)
            self.version_dir.mkdir(parents=True, exist_ok=True)
            self._manifest = {}
            self.logger.version("清理所有版本")
            return True
        except Exception as e:
            self.logger.error(f"清理版本失败: {e}")
            return False
