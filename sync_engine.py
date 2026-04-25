import os
import threading
import time
from pathlib import Path
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional, Callable
from dataclasses import dataclass, field
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler, FileSystemEvent

from PyQt5.QtCore import QObject, pyqtSignal

from config_manager import ConfigManager
from logger import get_logger
from utils import (
    get_file_info,
    safe_copy,
    safe_delete,
    are_files_same,
    get_relative_path,
    scan_directory,
    get_file_hash,
    format_size,
)
from version_control import VersionManager


class SyncDirection(Enum):
    UPLOAD = "upload"
    DOWNLOAD = "download"
    BIDIRECTIONAL = "bidirectional"


class SyncStatus(Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    PAUSED = "paused"
    CONFLICT = "conflict"


class ConflictType(Enum):
    CONTENT_MODIFIED = "content_modified"
    DELETED_LOCAL = "deleted_local"
    DELETED_REMOTE = "deleted_remote"
    BOTH_DELETED = "both_deleted"
    NAME_CONFLICT = "name_conflict"


@dataclass
class SyncTask:
    """同步任务"""

    id: str
    name: str
    direction: SyncDirection
    source_path: str
    target_path: str
    is_directory: bool = False

    status: SyncStatus = SyncStatus.PENDING
    progress: float = 0.0
    speed: float = 0.0
    total_size: int = 0
    transferred_size: int = 0
    remaining_time: float = 0.0

    error_message: str = ""
    created_at: datetime = field(default_factory=datetime.now)
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None

    conflict_info: Optional[Dict] = None


@dataclass
class ConflictInfo:
    """冲突信息"""

    conflict_type: ConflictType
    relative_path: str
    local_info: Optional[Dict]
    remote_info: Optional[Dict]
    local_hash: Optional[str]
    remote_hash: Optional[str]
    last_sync_hash: Optional[str]

    def to_dict(self) -> Dict:
        return {
            "conflict_type": self.conflict_type.value,
            "relative_path": self.relative_path,
            "local_info": self.local_info,
            "remote_info": self.remote_info,
            "local_hash": self.local_hash,
            "remote_hash": self.remote_hash,
            "last_sync_hash": self.last_sync_hash,
        }


class SyncState:
    """同步状态跟踪"""

    def __init__(self, state_file: Path):
        self.state_file = state_file
        self.file_hashes: Dict[str, str] = {}
        self._load()

    def _load(self):
        if not self.state_file.exists():
            return

        try:
            import json

            with open(self.state_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                self.file_hashes = data.get("file_hashes", {})
        except (json.JSONDecodeError, IOError):
            pass

    def _save(self):
        try:
            import json

            self.state_file.parent.mkdir(parents=True, exist_ok=True)
            with open(self.state_file, "w", encoding="utf-8") as f:
                json.dump({"file_hashes": self.file_hashes}, f, indent=2)
        except IOError:
            pass

    def get_last_hash(self, relative_path: str) -> Optional[str]:
        return self.file_hashes.get(relative_path)

    def update_hash(self, relative_path: str, file_hash: str):
        self.file_hashes[relative_path] = file_hash
        self._save()

    def remove_hash(self, relative_path: str):
        if relative_path in self.file_hashes:
            del self.file_hashes[relative_path]
            self._save()


class ChangeHandler(FileSystemEventHandler):
    """文件变更处理器"""

    def __init__(self, sync_engine: "SyncEngine", watch_path: str):
        self.sync_engine = sync_engine
        self.watch_path = Path(watch_path)
        self.logger = get_logger()
        self._pending_events: Dict[str, float] = {}
        self._lock = threading.Lock()
        self._debounce_time = 1.0

    def on_any_event(self, event: FileSystemEvent):
        if event.is_directory:
            return

        if event.event_type in ["modified", "created", "deleted", "moved"]:
            with self._lock:
                file_path = event.dest_path if hasattr(event, "dest_path") else event.src_path
                self._pending_events[file_path] = time.time()

    def process_pending_events(self):
        now = time.time()
        events_to_process = []

        with self._lock:
            for path, event_time in list(self._pending_events.items()):
                if now - event_time >= self._debounce_time:
                    events_to_process.append(path)
                    del self._pending_events[path]

        for path in events_to_process:
            try:
                self.sync_engine.on_file_changed(path)
            except Exception as e:
                self.logger.error(f"处理文件变更失败: {e}")


class SyncEngine(QObject):
    """同步引擎"""

    task_started = pyqtSignal(object)
    task_progress = pyqtSignal(object)
    task_completed = pyqtSignal(object)
    task_failed = pyqtSignal(object)
    conflict_detected = pyqtSignal(object)
    sync_completed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.config = ConfigManager()
        self.logger = get_logger()
        self.version_manager = VersionManager()

        self.sync_tasks: Dict[str, SyncTask] = {}
        self.conflicts: List[ConflictInfo] = []
        self._task_id_counter = 0

        self.is_running = False
        self.is_paused = False
        self.current_task: Optional[SyncTask] = None

        self._observer_local: Optional[Observer] = None
        self._observer_cloud: Optional[Observer] = None
        self._handler_local: Optional[ChangeHandler] = None
        self._handler_cloud: Optional[ChangeHandler] = None

        self._sync_timer: Optional[threading.Timer] = None
        self._watchdog_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()

        state_file = self.config.app_data_dir / "sync_state.json"
        self.sync_state = SyncState(state_file)

        self._callbacks: Dict[str, List[Callable]] = {
            "task_started": [],
            "task_progress": [],
            "task_completed": [],
            "task_failed": [],
            "conflict_detected": [],
            "sync_completed": [],
        }

    def connect_callback(self, event: str, callback: Callable):
        """连接回调函数（兼容旧接口）"""
        if event in self._callbacks:
            self._callbacks[event].append(callback)

    def _emit_callback(self, event: str, *args, **kwargs):
        """触发回调（使用信号槽机制，跨线程安全）"""
        if event == "task_started" and args:
            self.task_started.emit(args[0])
        elif event == "task_progress" and args:
            self.task_progress.emit(args[0])
        elif event == "task_completed" and args:
            self.task_completed.emit(args[0])
        elif event == "task_failed" and args:
            self.task_failed.emit(args[0])
        elif event == "conflict_detected" and args:
            self.conflict_detected.emit(args[0])
        elif event == "sync_completed":
            self.sync_completed.emit()

        if event in self._callbacks:
            for callback in self._callbacks[event]:
                try:
                    callback(*args, **kwargs)
                except Exception as e:
                    self.logger.error(f"回调执行失败: {e}")

    def start(self):
        """启动同步引擎"""
        if self.is_running:
            return

        if not self.config.is_configured():
            self.logger.warning("同步目录未配置")
            return

        self.is_running = True
        self.is_paused = False
        self._stop_event.clear()

        self._start_file_watchers()
        self._start_auto_sync()

        self.logger.info("同步引擎已启动")

    def stop(self):
        """停止同步引擎"""
        self.is_running = False
        self._stop_event.set()

        self._stop_file_watchers()
        self._stop_auto_sync()

        self.logger.info("同步引擎已停止")

    def pause(self):
        """暂停同步"""
        self.is_paused = True
        self.logger.info("同步已暂停")

    def resume(self):
        """恢复同步"""
        self.is_paused = False
        self.logger.info("同步已恢复")

    def _start_file_watchers(self):
        """启动文件监控"""
        local_dir = self.config.local_dir
        cloud_dir = self.config.cloud_dir

        if local_dir and local_dir.exists():
            self._handler_local = ChangeHandler(self, str(local_dir))
            self._observer_local = Observer()
            self._observer_local.schedule(self._handler_local, str(local_dir), recursive=True)
            self._observer_local.start()

        if cloud_dir and cloud_dir.exists():
            self._handler_cloud = ChangeHandler(self, str(cloud_dir))
            self._observer_cloud = Observer()
            self._observer_cloud.schedule(self._handler_cloud, str(cloud_dir), recursive=True)
            self._observer_cloud.start()

        self._watchdog_thread = threading.Thread(target=self._watchdog_loop, daemon=True)
        self._watchdog_thread.start()

    def _stop_file_watchers(self):
        """停止文件监控"""
        if self._observer_local:
            self._observer_local.stop()
            self._observer_local.join(timeout=2)
            self._observer_local = None

        if self._observer_cloud:
            self._observer_cloud.stop()
            self._observer_cloud.join(timeout=2)
            self._observer_cloud = None

    def _watchdog_loop(self):
        """监控循环，处理防抖事件"""
        while self.is_running and not self._stop_event.is_set():
            if self._handler_local:
                self._handler_local.process_pending_events()
            if self._handler_cloud:
                self._handler_cloud.process_pending_events()
            time.sleep(0.5)

    def _start_auto_sync(self):
        """启动自动同步定时器"""
        if self.config.auto_sync_enabled:
            interval = self.config.sync_interval
            self._schedule_next_sync(interval)

    def _stop_auto_sync(self):
        """停止自动同步定时器"""
        if self._sync_timer:
            self._sync_timer.cancel()
            self._sync_timer = None

    def _schedule_next_sync(self, interval: int):
        """安排下一次同步"""
        self._stop_auto_sync()

        def on_timer():
            if self.is_running and not self.is_paused:
                try:
                    self.full_scan_and_sync()
                except Exception as e:
                    self.logger.error(f"定时同步失败: {e}")
            if self.is_running:
                self._schedule_next_sync(interval)

        self._sync_timer = threading.Timer(interval, on_timer)
        self._sync_timer.daemon = True
        self._sync_timer.start()

    def on_file_changed(self, file_path: str):
        """文件变更回调"""
        if self.is_paused or not self.is_running:
            return

        local_dir = self.config.local_dir
        cloud_dir = self.config.cloud_dir

        if not local_dir or not cloud_dir:
            return

        path = Path(file_path)

        try:
            if str(local_dir) in str(path):
                relative = str(path.relative_to(local_dir))
                if not self._should_sync(relative):
                    return

                if path.exists():
                    self._upload_single_file(relative)
                else:
                    self._handle_deletion(local_dir, cloud_dir, relative, "local")

            elif str(cloud_dir) in str(path):
                relative = str(path.relative_to(cloud_dir))
                if not self._should_sync(relative):
                    return

                if path.exists():
                    self._download_single_file(relative)
                else:
                    self._handle_deletion(cloud_dir, local_dir, relative, "cloud")

        except ValueError:
            pass

    def _should_sync(self, relative_path: str) -> bool:
        """检查是否应该同步该路径"""
        sync_dirs = self.config.sync_directories

        if not sync_dirs:
            return True

        for sync_dir in sync_dirs:
            if relative_path.startswith(sync_dir) or sync_dir.startswith(relative_path):
                return True

        return False

    def _upload_single_file(self, relative_path: str):
        """上传单个文件"""
        local_dir = self.config.local_dir
        cloud_dir = self.config.cloud_dir

        if not local_dir or not cloud_dir:
            return

        local_path = local_dir / relative_path
        cloud_path = cloud_dir / relative_path

        conflict = self._detect_conflict(relative_path, local_path, cloud_path, "upload")
        if conflict:
            self._handle_conflict(conflict)
            return

        task_id = self._generate_task_id()
        task = SyncTask(
            id=task_id,
            name=f"上传: {relative_path}",
            direction=SyncDirection.UPLOAD,
            source_path=str(local_path),
            target_path=str(cloud_path),
            is_directory=local_path.is_dir(),
        )

        self.sync_tasks[task_id] = task
        self._execute_task(task)

    def _download_single_file(self, relative_path: str):
        """下载单个文件"""
        local_dir = self.config.local_dir
        cloud_dir = self.config.cloud_dir

        if not local_dir or not cloud_dir:
            return

        local_path = local_dir / relative_path
        cloud_path = cloud_dir / relative_path

        conflict = self._detect_conflict(relative_path, local_path, cloud_path, "download")
        if conflict:
            self._handle_conflict(conflict)
            return

        task_id = self._generate_task_id()
        task = SyncTask(
            id=task_id,
            name=f"下载: {relative_path}",
            direction=SyncDirection.DOWNLOAD,
            source_path=str(cloud_path),
            target_path=str(local_path),
            is_directory=cloud_path.is_dir(),
        )

        self.sync_tasks[task_id] = task
        self._execute_task(task)

    def _handle_deletion(self, source_dir: Path, target_dir: Path, relative_path: str, side: str):
        """处理文件删除"""
        target_path = target_dir / relative_path

        if not target_path.exists():
            return

        local_dir = self.config.local_dir
        cloud_dir = self.config.cloud_dir

        if side == "local":
            local_path = None
            cloud_path = target_path
        else:
            local_path = target_path
            cloud_path = None

        conflict = self._detect_conflict(relative_path, local_path, cloud_path, side)
        if conflict:
            self._handle_conflict(conflict)
            return

        task_id = self._generate_task_id()
        direction = SyncDirection.UPLOAD if side == "local" else SyncDirection.DOWNLOAD

        task = SyncTask(
            id=task_id,
            name=f"删除: {relative_path}",
            direction=direction,
            source_path="",
            target_path=str(target_path),
            is_directory=target_path.is_dir(),
        )

        self.sync_tasks[task_id] = task
        self._execute_deletion(task, target_path)

    def _detect_conflict(
        self, relative_path: str, local_path: Optional[Path], cloud_path: Optional[Path], operation: str
    ) -> Optional[ConflictInfo]:
        """检测冲突
        
        冲突规则：
        1. 只有两边都修改了且都与上次同步不同时才弹窗
        2. 首次同步（last_hash is None）不弹窗，直接单向同步
        3. 删除操作中，只有当另一边也修改了才是冲突
        """
        last_hash = self.sync_state.get_last_hash(relative_path)

        local_exists = local_path is not None and local_path.exists()
        cloud_exists = cloud_path is not None and cloud_path.exists()

        local_hash = None
        cloud_hash = None

        if local_exists and local_path.is_file():
            local_hash = get_file_hash(str(local_path))
        if cloud_exists and cloud_path.is_file():
            cloud_hash = get_file_hash(str(cloud_path))

        if not local_exists and not cloud_exists:
            return None

        if not local_exists and cloud_exists:
            if last_hash is None:
                return None

            if cloud_hash == last_hash:
                return None

            return ConflictInfo(
                conflict_type=ConflictType.DELETED_LOCAL,
                relative_path=relative_path,
                local_info=None,
                remote_info=get_file_info(str(cloud_path)),
                local_hash=None,
                remote_hash=cloud_hash,
                last_sync_hash=last_hash,
            )

        if local_exists and not cloud_exists:
            if last_hash is None:
                return None

            if local_hash == last_hash:
                return None

            return ConflictInfo(
                conflict_type=ConflictType.DELETED_REMOTE,
                relative_path=relative_path,
                local_info=get_file_info(str(local_path)),
                remote_info=None,
                local_hash=local_hash,
                remote_hash=None,
                last_sync_hash=last_hash,
            )

        if local_hash and cloud_hash and local_hash != cloud_hash:
            if last_hash is None:
                return None

            local_modified = local_hash != last_hash
            cloud_modified = cloud_hash != last_hash

            if local_modified and cloud_modified:
                return ConflictInfo(
                    conflict_type=ConflictType.CONTENT_MODIFIED,
                    relative_path=relative_path,
                    local_info=get_file_info(str(local_path)),
                    remote_info=get_file_info(str(cloud_path)),
                    local_hash=local_hash,
                    remote_hash=cloud_hash,
                    last_sync_hash=last_hash,
                )

        return None

    def _handle_conflict(self, conflict: ConflictInfo):
        """处理冲突"""
        self.conflicts.append(conflict)
        self.logger.conflict(f"检测到冲突: {conflict.relative_path} ({conflict.conflict_type.value})")
        self._emit_callback("conflict_detected", conflict)

    def resolve_conflict(self, conflict: ConflictInfo, keep_local: bool):
        """解决冲突"""
        if conflict not in self.conflicts:
            return

        local_dir = self.config.local_dir
        cloud_dir = self.config.cloud_dir

        if not local_dir or not cloud_dir:
            return

        local_path = local_dir / conflict.relative_path
        cloud_path = cloud_dir / conflict.relative_path

        try:
            if conflict.conflict_type == ConflictType.BOTH_DELETED:
                self.sync_state.remove_hash(conflict.relative_path)

            elif conflict.conflict_type == ConflictType.DELETED_LOCAL:
                if keep_local:
                    safe_delete(cloud_path)
                    self.sync_state.remove_hash(conflict.relative_path)
                else:
                    safe_copy(cloud_path, local_path)
                    self._update_sync_state(conflict.relative_path, local_path)

            elif conflict.conflict_type == ConflictType.DELETED_REMOTE:
                if keep_local:
                    safe_copy(local_path, cloud_path)
                    self._update_sync_state(conflict.relative_path, local_path)
                else:
                    safe_delete(local_path)
                    self.sync_state.remove_hash(conflict.relative_path)

            elif conflict.conflict_type == ConflictType.CONTENT_MODIFIED:
                if keep_local:
                    self.version_manager.create_version(str(cloud_path), "冲突解决：保留本地版本前的云端版本")
                    safe_copy(local_path, cloud_path)
                else:
                    self.version_manager.create_version(str(local_path), "冲突解决：保留云端版本前的本地版本")
                    safe_copy(cloud_path, local_path)
                self._update_sync_state(conflict.relative_path, local_path)

            self.conflicts.remove(conflict)
            self.logger.sync(f"冲突已解决: {conflict.relative_path}")

        except Exception as e:
            self.logger.error(f"解决冲突失败: {e}")

    def _update_sync_state(self, relative_path: str, file_path: Path):
        """更新同步状态"""
        if file_path.exists() and file_path.is_file():
            file_hash = get_file_hash(str(file_path))
            if file_hash:
                self.sync_state.update_hash(relative_path, file_hash)

    def full_scan_and_sync(self):
        """全量扫描并同步"""
        if self.is_paused:
            return

        local_dir = self.config.local_dir
        cloud_dir = self.config.cloud_dir

        if not local_dir or not cloud_dir:
            return

        self.logger.sync("开始全量扫描...")

        local_files = self._scan_sync_files(local_dir)
        cloud_files = self._scan_sync_files(cloud_dir)

        all_relative_paths = set(local_files.keys()).union(set(cloud_files.keys()))

        for relative_path in sorted(all_relative_paths):
            if self._stop_event.is_set():
                break

            local_info = local_files.get(relative_path)
            cloud_info = cloud_files.get(relative_path)

            local_path = local_dir / relative_path if local_info else None
            cloud_path = cloud_dir / relative_path if cloud_info else None

            conflict = None
            if local_info and cloud_info:
                conflict = self._detect_conflict(relative_path, local_path, cloud_path, "sync")
            elif local_info or cloud_info:
                conflict = self._detect_conflict(relative_path, local_path, cloud_path, "sync")

            if conflict:
                self._handle_conflict(conflict)
                continue

            if local_info and cloud_info:
                if not are_files_same(local_path, cloud_path):
                    if local_info["mtime"] > cloud_info["mtime"]:
                        self._upload_single_file(relative_path)
                    else:
                        self._download_single_file(relative_path)

            elif local_info and not cloud_info:
                self._upload_single_file(relative_path)

            elif not local_info and cloud_info:
                self._download_single_file(relative_path)

        self.config.last_sync_time = datetime.now()
        self._emit_callback("sync_completed")
        self.logger.sync("全量扫描完成")

    def _scan_sync_files(self, base_dir: Path) -> Dict[str, Dict]:
        """扫描同步目录中的文件"""
        result = {}
        sync_dirs = self.config.sync_directories

        def is_in_sync_dir(relative_path: str) -> bool:
            if not sync_dirs:
                return True
            for sync_dir in sync_dirs:
                if relative_path.startswith(sync_dir) or sync_dir.startswith(relative_path):
                    return True
            return False

        try:
            for root, dirs, files in os.walk(base_dir):
                for name in files + dirs:
                    full_path = Path(root) / name
                    try:
                        relative = str(full_path.relative_to(base_dir))
                        if is_in_sync_dir(relative):
                            info = get_file_info(full_path)
                            if info:
                                result[relative] = info
                    except ValueError:
                        pass
        except (IOError, PermissionError):
            pass

        return result

    def _generate_task_id(self) -> str:
        """生成任务ID"""
        self._task_id_counter += 1
        return f"task_{int(time.time())}_{self._task_id_counter}"

    def _execute_task(self, task: SyncTask):
        """执行同步任务"""
        task.status = SyncStatus.RUNNING
        task.started_at = datetime.now()
        self.current_task = task
        self._emit_callback("task_started", task)

        def progress_callback(copied: int, total: int):
            if total > 0:
                task.progress = (copied / total) * 100
                task.transferred_size = copied
                task.total_size = total

                elapsed = (datetime.now() - task.started_at).total_seconds()
                if elapsed > 0 and copied > 0:
                    task.speed = copied / elapsed
                    remaining = total - copied
                    task.remaining_time = remaining / task.speed if task.speed > 0 else 0

                self._emit_callback("task_progress", task)

        try:
            source_path = Path(task.source_path)
            target_path = Path(task.target_path)

            if source_path.is_file():
                self.version_manager.create_version(str(target_path))

                success = safe_copy(str(source_path), str(target_path), callback=progress_callback)
                if success:
                    task.progress = 100.0
                    task.status = SyncStatus.COMPLETED
                    task.completed_at = datetime.now()

                    local_dir = self.config.local_dir
                    try:
                        if str(local_dir) in str(source_path):
                            relative = str(source_path.relative_to(local_dir))
                            self._update_sync_state(relative, target_path)
                    except ValueError:
                        pass

                    self._emit_callback("task_completed", task)
                    self.logger.sync(f"任务完成: {task.name}")
                else:
                    task.status = SyncStatus.FAILED
                    task.error_message = "文件复制失败"
                    self._emit_callback("task_failed", task)
                    self.logger.error(f"任务失败: {task.name} - {task.error_message}")

            elif source_path.is_dir():
                self._sync_directory(task, source_path, target_path, progress_callback)

        except Exception as e:
            task.status = SyncStatus.FAILED
            task.error_message = str(e)
            self._emit_callback("task_failed", task)
            self.logger.error(f"任务异常: {task.name} - {e}")

        finally:
            self.current_task = None

    def _sync_directory(self, task: SyncTask, source_dir: Path, target_dir: Path, progress_callback):
        """同步目录"""
        source_files = scan_directory(source_dir)
        target_dir.mkdir(parents=True, exist_ok=True)

        for source_info in source_files:
            if self._stop_event.is_set():
                break

            relative = get_relative_path(source_info["path"], str(source_dir))
            target_path = target_dir / relative

            if source_info["is_dir"]:
                Path(target_path).mkdir(parents=True, exist_ok=True)
            else:
                self.version_manager.create_version(str(target_path))
                safe_copy(source_info["path"], str(target_path), callback=progress_callback)

        task.progress = 100.0
        task.status = SyncStatus.COMPLETED
        task.completed_at = datetime.now()
        self._emit_callback("task_completed", task)
        self.logger.sync(f"目录同步完成: {task.name}")

    def _execute_deletion(self, task: SyncTask, target_path: Path):
        """执行删除任务"""
        task.status = SyncStatus.RUNNING
        task.started_at = datetime.now()
        self._emit_callback("task_started", task)

        try:
            if safe_delete(target_path):
                task.status = SyncStatus.COMPLETED
                task.completed_at = datetime.now()

                local_dir = self.config.local_dir
                try:
                    relative = str(target_path.relative_to(local_dir))
                    self.sync_state.remove_hash(relative)
                except ValueError:
                    pass

                self._emit_callback("task_completed", task)
                self.logger.sync(f"删除完成: {task.name}")
            else:
                task.status = SyncStatus.FAILED
                task.error_message = "删除失败"
                self._emit_callback("task_failed", task)
        except Exception as e:
            task.status = SyncStatus.FAILED
            task.error_message = str(e)
            self._emit_callback("task_failed", task)
            self.logger.error(f"删除异常: {task.name} - {e}")

    def get_all_tasks(self) -> List[SyncTask]:
        """获取所有任务"""
        return list(self.sync_tasks.values())

    def get_pending_tasks(self) -> List[SyncTask]:
        """获取待处理任务"""
        return [t for t in self.sync_tasks.values() if t.status == SyncStatus.PENDING]

    def get_running_tasks(self) -> List[SyncTask]:
        """获取运行中任务"""
        return [t for t in self.sync_tasks.values() if t.status == SyncStatus.RUNNING]

    def get_completed_tasks(self, limit: int = 50) -> List[SyncTask]:
        """获取已完成任务"""
        completed = [t for t in self.sync_tasks.values() if t.status in (SyncStatus.COMPLETED, SyncStatus.FAILED)]
        return sorted(completed, key=lambda t: t.completed_at or t.created_at, reverse=True)[:limit]

    def clear_completed_tasks(self):
        """清除已完成的任务"""
        to_remove = [
            task_id
            for task_id, task in self.sync_tasks.items()
            if task.status in (SyncStatus.COMPLETED, SyncStatus.FAILED, SyncStatus.PAUSED)
        ]
        for task_id in to_remove:
            del self.sync_tasks[task_id]
