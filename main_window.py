import os
import threading
from pathlib import Path
from datetime import datetime
from PyQt5.QtWidgets import (
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QSplitter,
    QTreeWidget,
    QTreeWidgetItem,
    QTableWidget,
    QTableWidgetItem,
    QListWidget,
    QListWidgetItem,
    QHeaderView,
    QLabel,
    QPushButton,
    QToolBar,
    QStatusBar,
    QMenu,
    QMenuBar,
    QAction,
    QMessageBox,
    QProgressBar,
    QDialog,
    QDialogButtonBox,
    QGroupBox,
    QCheckBox,
    QSpinBox,
    QFormLayout,
    QFrame,
    QTabWidget,
    QTextEdit,
    QSplitter,
    QAbstractItemView,
)
from PyQt5.QtCore import Qt, QTimer, pyqtSignal, QSize
from PyQt5.QtGui import QIcon, QFont, QColor, QBrush

from config_manager import ConfigManager
from logger import get_logger
from utils import format_size, format_time, format_speed, scan_directory, get_file_info
from sync_engine import SyncEngine, SyncStatus, SyncDirection, ConflictType, ConflictInfo
from version_control import VersionManager


class ConflictDialog(QDialog):
    """冲突解决对话框"""

    def __init__(self, conflict: ConflictInfo, parent=None):
        super().__init__(parent)
        self.conflict = conflict
        self.result_keep_local = None

        self.setWindowTitle("文件冲突")
        self.setMinimumSize(500, 400)
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)

        title_label = QLabel("检测到文件冲突")
        title_label.setStyleSheet("font-size: 14px; font-weight: bold; color: #e74c3c;")
        layout.addWidget(title_label)

        file_label = QLabel(f"文件：{self.conflict.relative_path}")
        file_label.setStyleSheet("font-weight: bold;")
        layout.addWidget(file_label)

        type_label = QLabel(f"冲突类型：{self._get_conflict_type_text()}")
        layout.addWidget(type_label)

        layout.addSpacing(10)

        compare_group = QGroupBox("选择要保留的版本")
        compare_layout = QVBoxLayout(compare_group)

        button_layout = QHBoxLayout()

        self.local_btn = QPushButton("保留本地版本")
        self.local_btn.setMinimumHeight(50)
        self.local_btn.clicked.connect(lambda: self._resolve(True))
        button_layout.addWidget(self.local_btn)

        vs_label = QLabel("VS")
        vs_label.setAlignment(Qt.AlignCenter)
        vs_label.setStyleSheet("font-weight: bold; font-size: 16px; color: #666;")
        button_layout.addWidget(vs_label)

        self.remote_btn = QPushButton("保留云端版本")
        self.remote_btn.setMinimumHeight(50)
        self.remote_btn.clicked.connect(lambda: self._resolve(False))
        button_layout.addWidget(self.remote_btn)

        compare_layout.addLayout(button_layout)

        details_layout = QHBoxLayout()

        local_details = self._get_version_details("本地", self.conflict.local_info)
        remote_details = self._get_version_details("云端", self.conflict.remote_info)

        details_layout.addWidget(local_details)
        details_layout.addWidget(remote_details)

        compare_layout.addLayout(details_layout)

        layout.addWidget(compare_group)

        layout.addSpacing(10)

        hint_label = QLabel("提示：冲突文件的两个版本都会被保留在版本历史中，您可以稍后恢复。")
        hint_label.setStyleSheet("color: #666; font-size: 11px;")
        layout.addWidget(hint_label)

        button_box = QDialogButtonBox(QDialogButtonBox.Cancel)
        button_box.rejected.connect(self.reject)
        layout.addWidget(button_box)

    def _get_conflict_type_text(self) -> str:
        texts = {
            ConflictType.CONTENT_MODIFIED: "两边同时修改了文件内容",
            ConflictType.DELETED_LOCAL: "本地已删除但云端有修改",
            ConflictType.DELETED_REMOTE: "云端已删除但本地有修改",
            ConflictType.BOTH_DELETED: "两边都已删除",
            ConflictType.NAME_CONFLICT: "命名冲突",
        }
        return texts.get(self.conflict.conflict_type, "未知冲突")

    def _get_version_details(self, name: str, info: dict) -> QGroupBox:
        group = QGroupBox(f"{name}版本")
        layout = QVBoxLayout(group)

        if info:
            size_text = format_size(info.get("size", 0))
            mtime = info.get("mtime")
            if mtime:
                if isinstance(mtime, datetime):
                    time_text = mtime.strftime("%Y-%m-%d %H:%M:%S")
                else:
                    time_text = str(mtime)
            else:
                time_text = "未知"

            layout.addWidget(QLabel(f"大小：{size_text}"))
            layout.addWidget(QLabel(f"修改时间：{time_text}"))
        else:
            layout.addWidget(QLabel("该版本已删除或不存在"))

        return group

    def _resolve(self, keep_local: bool):
        self.result_keep_local = keep_local
        self.accept()


class SettingsDialog(QDialog):
    """设置对话框"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.config = ConfigManager()
        self.setWindowTitle("设置")
        self.setMinimumSize(450, 350)
        self._init_ui()
        self._load_settings()

    def _init_ui(self):
        layout = QVBoxLayout(self)

        tabs = QTabWidget()

        sync_tab = QWidget()
        sync_layout = QVBoxLayout(sync_tab)

        auto_group = QGroupBox("自动同步")
        auto_layout = QVBoxLayout(auto_group)

        self.auto_sync_check = QCheckBox("启用自动同步")
        auto_layout.addWidget(self.auto_sync_check)

        interval_layout = QHBoxLayout()
        interval_layout.addWidget(QLabel("同步间隔："))
        self.interval_spin = QSpinBox()
        self.interval_spin.setRange(10, 3600)
        self.interval_spin.setSuffix(" 秒")
        interval_layout.addWidget(self.interval_spin)
        interval_layout.addStretch()
        auto_layout.addLayout(interval_layout)

        sync_layout.addWidget(auto_group)

        version_group = QGroupBox("版本控制")
        version_layout = QVBoxLayout(version_group)

        max_ver_layout = QHBoxLayout()
        max_ver_layout.addWidget(QLabel("保留最大版本数："))
        self.max_versions_spin = QSpinBox()
        self.max_versions_spin.setRange(1, 100)
        max_ver_layout.addWidget(self.max_versions_spin)
        max_ver_layout.addStretch()
        version_layout.addLayout(max_ver_layout)

        sync_layout.addWidget(version_group)
        sync_layout.addStretch()

        tabs.addTab(sync_tab, "同步设置")

        dirs_tab = QWidget()
        dirs_layout = QFormLayout(dirs_tab)

        self.local_dir_label = QLabel()
        self.local_dir_label.setStyleSheet("font-family: Consolas;")
        dirs_layout.addRow("本地目录：", self.local_dir_label)

        self.cloud_dir_label = QLabel()
        self.cloud_dir_label.setStyleSheet("font-family: Consolas;")
        dirs_layout.addRow("云端目录：", self.cloud_dir_label)

        tabs.addTab(dirs_tab, "目录设置")

        layout.addWidget(tabs)

        button_box = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel
        )
        button_box.accepted.connect(self._save_settings)
        button_box.rejected.connect(self.reject)
        layout.addWidget(button_box)

    def _load_settings(self):
        self.auto_sync_check.setChecked(self.config.auto_sync_enabled)
        self.interval_spin.setValue(self.config.sync_interval)
        self.max_versions_spin.setValue(self.config.max_versions)

        local_dir = self.config.local_dir
        cloud_dir = self.config.cloud_dir
        self.local_dir_label.setText(str(local_dir) if local_dir else "未设置")
        self.cloud_dir_label.setText(str(cloud_dir) if cloud_dir else "未设置")

    def _save_settings(self):
        self.config.auto_sync_enabled = self.auto_sync_check.isChecked()
        self.config.sync_interval = self.interval_spin.value()
        self.config.max_versions = self.max_versions_spin.value()
        self.config.save_config()
        self.accept()


class VersionHistoryDialog(QDialog):
    """版本历史对话框"""

    rollback_succeeded = pyqtSignal(str)

    def __init__(self, file_path: str, version_manager: VersionManager, parent=None):
        super().__init__(parent)
        self.file_path = file_path
        self.version_manager = version_manager
        self.selected_version = None

        self.setWindowTitle(f"版本历史 - {Path(file_path).name}")
        self.setMinimumSize(600, 400)
        self._init_ui()
        self._load_versions()

    def _init_ui(self):
        layout = QVBoxLayout(self)

        path_label = QLabel(f"文件：{self.file_path}")
        path_label.setStyleSheet("font-weight: bold;")
        layout.addWidget(path_label)

        layout.addSpacing(5)

        self.version_table = QTableWidget()
        self.version_table.setColumnCount(5)
        self.version_table.setHorizontalHeaderLabels([
            "版本号", "时间", "大小", "备注", "操作"
        ])
        self.version_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Fixed)
        self.version_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.version_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Fixed)
        self.version_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.version_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Fixed)
        self.version_table.setColumnWidth(0, 120)
        self.version_table.setColumnWidth(2, 80)
        self.version_table.setColumnWidth(4, 100)
        self.version_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.version_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.version_table.setAlternatingRowColors(True)
        layout.addWidget(self.version_table)

        button_box = QDialogButtonBox(QDialogButtonBox.Close)
        button_box.rejected.connect(self.reject)
        layout.addWidget(button_box)

    def _load_versions(self):
        versions = self.version_manager.get_versions(self.file_path)
        versions.reverse()

        self.version_table.setRowCount(len(versions))

        for row, version in enumerate(versions):
            version_item = QTableWidgetItem(version.version_id)
            self.version_table.setItem(row, 0, version_item)

            time_text = version.timestamp.strftime("%Y-%m-%d %H:%M:%S")
            time_item = QTableWidgetItem(time_text)
            self.version_table.setItem(row, 1, time_item)

            size_text = format_size(version.size)
            size_item = QTableWidgetItem(size_text)
            self.version_table.setItem(row, 2, size_item)

            comment_item = QTableWidgetItem(version.comment or "自动保存")
            self.version_table.setItem(row, 3, comment_item)

            rollback_btn = QPushButton("回滚")
            rollback_btn.clicked.connect(lambda checked, v=version: self._rollback(v))
            self.version_table.setCellWidget(row, 4, rollback_btn)

    def _rollback(self, version):
        reply = QMessageBox.question(
            self,
            "确认回滚",
            f"确定要将文件回滚到版本 {version.version_id} 吗？\n当前文件将被备份到版本历史。",
            QMessageBox.Yes | QMessageBox.No,
        )

        if reply == QMessageBox.Yes:
            success = self.version_manager.rollback_to_version(
                self.file_path, version.version_id
            )

            if success:
                QMessageBox.information(self, "成功", "文件已成功回滚。")
                self.rollback_succeeded.emit(self.file_path)
                self.accept()
            else:
                QMessageBox.warning(self, "失败", "回滚操作失败。")


class FolderTreeWidget(QTreeWidget):
    """文件夹树组件"""

    selection_changed = pyqtSignal()

    def __init__(self, root_path: Path, sync_dirs: list, parent=None):
        super().__init__(parent)
        self.root_path = root_path
        self.sync_dirs = sync_dirs.copy()

        self.setHeaderLabel("本地目录")
        self.setColumnCount(1)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setAnimated(True)

        self.itemChanged.connect(self._on_item_changed)
        self.itemExpanded.connect(self._on_item_expanded)

        self._load_root()

    def _load_root(self):
        self.clear()

        if not self.root_path or not self.root_path.exists():
            return

        root_item = QTreeWidgetItem(self)
        root_item.setText(0, self.root_path.name)
        root_item.setData(0, Qt.UserRole, str(self.root_path))
        root_item.setCheckState(0, self._get_check_state(str(self.root_path)))
        root_item.setIcon(0, self.style().standardIcon(self.style().SP_DirIcon))

        self._add_dummy_child(root_item)

    def _add_dummy_child(self, item: QTreeWidgetItem):
        dummy = QTreeWidgetItem(item)
        dummy.setText(0, "Loading...")
        dummy.setData(0, Qt.UserRole, "dummy")

    def _remove_dummy_child(self, item: QTreeWidgetItem):
        for i in range(item.childCount()):
            child = item.child(i)
            if child.data(0, Qt.UserRole) == "dummy":
                item.removeChild(child)
                break

    def _on_item_expanded(self, item: QTreeWidgetItem):
        self._remove_dummy_child(item)

        if item.childCount() > 0:
            return

        item_path = Path(item.data(0, Qt.UserRole))

        try:
            for child_path in sorted(item_path.iterdir()):
                if child_path.is_dir() and not child_path.name.startswith("."):
                    child_item = QTreeWidgetItem(item)
                    child_item.setText(0, child_path.name)
                    child_item.setData(0, Qt.UserRole, str(child_path))
                    child_item.setCheckState(0, self._get_check_state(str(child_path)))
                    child_item.setIcon(0, self.style().standardIcon(self.style().SP_DirIcon))

                    try:
                        if any(c.is_dir() for c in child_path.iterdir()):
                            self._add_dummy_child(child_item)
                    except (PermissionError, OSError):
                        pass
        except (PermissionError, OSError):
            pass

    def _get_check_state(self, path: str) -> Qt.CheckState:
        if not self.root_path:
            return Qt.Unchecked

        try:
            relative = str(Path(path).relative_to(self.root_path))
            if relative == ".":
                relative = ""
        except ValueError:
            relative = path

        if relative in self.sync_dirs:
            return Qt.Checked

        for sync_dir in self.sync_dirs:
            if sync_dir.startswith(relative + os.sep) or relative.startswith(sync_dir + os.sep):
                return Qt.PartiallyChecked

        return Qt.Unchecked

    def _on_item_changed(self, item: QTreeWidgetItem, column: int):
        if column != 0:
            return

        item_path = Path(item.data(0, Qt.UserRole))
        try:
            relative = str(item_path.relative_to(self.root_path))
            if relative == ".":
                relative = ""
        except ValueError:
            return

        check_state = item.checkState(0)

        if check_state == Qt.Checked:
            if relative not in self.sync_dirs:
                self.sync_dirs.append(relative)
        elif check_state == Qt.Unchecked:
            self.sync_dirs = [d for d in self.sync_dirs if not d.startswith(relative + os.sep) and d != relative]

        self.selection_changed.emit()

    def get_sync_directories(self) -> list:
        return self.sync_dirs


class TaskTableWidget(QTableWidget):
    """任务列表组件"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setColumnCount(6)
        self.setHorizontalHeaderLabels([
            "任务名称", "方向", "状态", "进度", "速度", "剩余时间"
        ])
        self.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.horizontalHeader().setSectionResizeMode(1, QHeaderView.Fixed)
        self.horizontalHeader().setSectionResizeMode(2, QHeaderView.Fixed)
        self.horizontalHeader().setSectionResizeMode(3, QHeaderView.Fixed)
        self.horizontalHeader().setSectionResizeMode(4, QHeaderView.Fixed)
        self.horizontalHeader().setSectionResizeMode(5, QHeaderView.Fixed)
        self.setColumnWidth(1, 60)
        self.setColumnWidth(2, 80)
        self.setColumnWidth(3, 120)
        self.setColumnWidth(4, 80)
        self.setColumnWidth(5, 80)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setAlternatingRowColors(True)

        self._tasks = {}

    def update_task(self, task):
        task_id = task.id

        if task_id not in self._tasks:
            row = self.rowCount()
            self.insertRow(row)
            self._tasks[task_id] = row

        row = self._tasks[task_id]

        name_item = QTableWidgetItem(task.name)
        self.setItem(row, 0, name_item)

        direction_text = "↑" if task.direction == SyncDirection.UPLOAD else "↓"
        direction_item = QTableWidgetItem(direction_text)
        direction_item.setTextAlignment(Qt.AlignCenter)
        self.setItem(row, 1, direction_item)

        status_text = self._get_status_text(task.status)
        status_item = QTableWidgetItem(status_text)
        status_item.setForeground(self._get_status_color(task.status))
        self.setItem(row, 2, status_item)

        progress_widget = QWidget()
        progress_layout = QHBoxLayout(progress_widget)
        progress_layout.setContentsMargins(2, 2, 2, 2)

        progress_bar = QProgressBar()
        progress_bar.setRange(0, 100)
        progress_bar.setValue(int(task.progress))
        progress_bar.setFormat("%p%")
        progress_layout.addWidget(progress_bar)

        self.setCellWidget(row, 3, progress_widget)

        speed_text = format_speed(task.speed) if task.speed > 0 else "--"
        speed_item = QTableWidgetItem(speed_text)
        self.setItem(row, 4, speed_item)

        time_text = format_time(task.remaining_time) if task.remaining_time > 0 else "--"
        time_item = QTableWidgetItem(time_text)
        self.setItem(row, 5, time_item)

    def _get_status_text(self, status: SyncStatus) -> str:
        texts = {
            SyncStatus.PENDING: "等待中",
            SyncStatus.RUNNING: "同步中",
            SyncStatus.COMPLETED: "已完成",
            SyncStatus.FAILED: "失败",
            SyncStatus.PAUSED: "已暂停",
            SyncStatus.CONFLICT: "冲突",
        }
        return texts.get(status, "未知")

    def _get_status_color(self, status: SyncStatus) -> QBrush:
        colors = {
            SyncStatus.PENDING: QColor("#666666"),
            SyncStatus.RUNNING: QColor("#3498db"),
            SyncStatus.COMPLETED: QColor("#27ae60"),
            SyncStatus.FAILED: QColor("#e74c3c"),
            SyncStatus.PAUSED: QColor("#f39c12"),
            SyncStatus.CONFLICT: QColor("#e74c3c"),
        }
        return QBrush(colors.get(status, QColor("#000000")))

    def clear_completed(self):
        to_remove = []
        for task_id, row in self._tasks.items():
            item = self.item(row, 2)
            if item and item.text() in ["已完成", "失败", "已暂停"]:
                to_remove.append((task_id, row))

        for task_id, row in sorted(to_remove, key=lambda x: x[1], reverse=True):
            self.removeRow(row)
            del self._tasks[task_id]

        new_tasks = {}
        for task_id, old_row in self._tasks.items():
            count = 0
            for _, removed_row in to_remove:
                if old_row > removed_row:
                    count += 1
            new_tasks[task_id] = old_row - count
        self._tasks = new_tasks


class CloudFileWidget(QWidget):
    """云端文件列表组件（支持目录导航）"""

    def __init__(self, cloud_path: Path, version_manager: VersionManager, parent=None):
        super().__init__(parent)
        self.root_path = cloud_path
        self.current_path = cloud_path
        self.version_manager = version_manager
        self.parent_window = parent

        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)

        nav_layout = QHBoxLayout()
        nav_layout.setSpacing(5)

        self.back_btn = QPushButton("← 返回上级")
        self.back_btn.clicked.connect(self._go_back)
        self.back_btn.setEnabled(False)
        nav_layout.addWidget(self.back_btn)

        self.path_label = QLabel()
        self.path_label.setStyleSheet("font-family: Consolas; color: #666;")
        nav_layout.addWidget(self.path_label, 1)

        self.refresh_btn = QPushButton("刷新")
        self.refresh_btn.clicked.connect(self.refresh)
        nav_layout.addWidget(self.refresh_btn)

        layout.addLayout(nav_layout)

        self.table = QTableWidget()
        self.table.setColumnCount(5)
        self.table.setHorizontalHeaderLabels([
            "名称", "类型", "大小", "修改时间", "操作"
        ])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Fixed)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Fixed)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Fixed)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Fixed)
        self.table.setColumnWidth(1, 60)
        self.table.setColumnWidth(2, 80)
        self.table.setColumnWidth(3, 150)
        self.table.setColumnWidth(4, 100)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.doubleClicked.connect(self._on_double_clicked)

        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_context_menu)

        layout.addWidget(self.table)

        self._update_path_label()

    def _update_path_label(self):
        if self.current_path and self.root_path:
            try:
                relative = str(self.current_path.relative_to(self.root_path))
                if relative == ".":
                    display_path = str(self.root_path)
                else:
                    display_path = str(self.root_path / relative)
                self.path_label.setText(display_path)
            except ValueError:
                self.path_label.setText(str(self.current_path) if self.current_path else "")
        else:
            self.path_label.setText("")

        if self.current_path and self.root_path:
            is_root = self.current_path == self.root_path
            self.back_btn.setEnabled(not is_root)
        else:
            self.back_btn.setEnabled(False)

    def _go_back(self):
        if not self.current_path or not self.root_path:
            return

        if self.current_path == self.root_path:
            return

        parent = self.current_path.parent
        if parent:
            self.current_path = parent
            self._update_path_label()
            self.refresh()

    def _on_double_clicked(self, index):
        if not index.isValid():
            return

        row = index.row()
        name_item = self.table.item(row, 0)
        if not name_item:
            return

        file_name = name_item.text()

        if file_name == "..":
            self._go_back()
            return

        if not self.current_path:
            return

        item_path = self.current_path / file_name

        if item_path.is_dir():
            self.current_path = item_path
            self._update_path_label()
            self.refresh()

    def refresh(self):
        self.table.setRowCount(0)

        if not self.current_path or not self.current_path.exists():
            return

        try:
            items = sorted(self.current_path.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))

            has_parent = self.current_path != self.root_path
            total_rows = len(items) + (1 if has_parent else 0)

            self.table.setRowCount(total_rows)

            row_offset = 0
            if has_parent:
                up_item = QTableWidgetItem("..")
                up_item.setForeground(QBrush(QColor("#3498db")))
                self.table.setItem(0, 0, up_item)

                type_item = QTableWidgetItem("返回上级")
                type_item.setForeground(QBrush(QColor("#3498db")))
                self.table.setItem(0, 1, type_item)

                for col in range(2, 5):
                    empty_item = QTableWidgetItem("")
                    self.table.setItem(0, col, empty_item)

                row_offset = 1

            for i, item_path in enumerate(items):
                row = i + row_offset

                name_item = QTableWidgetItem(item_path.name)
                if item_path.is_dir():
                    name_item.setForeground(QBrush(QColor("#2980b9")))
                self.table.setItem(row, 0, name_item)

                type_text = "文件夹" if item_path.is_dir() else item_path.suffix.upper()
                type_item = QTableWidgetItem(type_text)
                self.table.setItem(row, 1, type_item)

                if item_path.is_file():
                    size_text = format_size(item_path.stat().st_size)
                else:
                    size_text = "--"
                size_item = QTableWidgetItem(size_text)
                self.table.setItem(row, 2, size_item)

                try:
                    mtime = datetime.fromtimestamp(item_path.stat().st_mtime)
                    time_text = mtime.strftime("%Y-%m-%d %H:%M")
                except (OSError, Exception):
                    time_text = "--"
                time_item = QTableWidgetItem(time_text)
                self.table.setItem(row, 3, time_item)

                if item_path.is_file():
                    history_btn = QPushButton("版本历史")
                    history_btn.clicked.connect(lambda checked, p=str(item_path): self._show_history(p))
                    self.table.setCellWidget(row, 4, history_btn)
                else:
                    empty_item = QTableWidgetItem("")
                    self.table.setItem(row, 4, empty_item)

        except (PermissionError, OSError, Exception):
            pass

    def _show_history(self, file_path: str):
        dialog = VersionHistoryDialog(file_path, self.version_manager, self)
        dialog.rollback_succeeded.connect(self.refresh)
        dialog.exec_()

    def _show_context_menu(self, pos):
        index = self.table.indexAt(pos)
        if not index.isValid():
            return

        row = index.row()
        name_item = self.table.item(row, 0)
        if not name_item:
            return

        file_name = name_item.text()
        if file_name == "..":
            return

        if not self.current_path:
            return

        file_path = self.current_path / file_name

        menu = QMenu(self)

        if file_path.is_file():
            history_action = menu.addAction("版本历史")
            history_action.triggered.connect(lambda: self._show_history(str(file_path)))

        if file_path.is_dir():
            open_action = menu.addAction("进入目录")
            open_action.triggered.connect(lambda: self._navigate_to(file_path))

        menu.exec_(self.table.viewport().mapToGlobal(pos))

    def _navigate_to(self, path: Path):
        if path.is_dir():
            self.current_path = path
            self._update_path_label()
            self.refresh()

    def set_root_path(self, path: Path):
        self.root_path = path
        self.current_path = path
        self._update_path_label()
        self.refresh()


class MainWindow(QMainWindow):
    """主窗口"""

    def __init__(self, sync_engine: SyncEngine = None, parent=None):
        super().__init__(parent)

        self.config = ConfigManager()
        self.logger = get_logger()
        self.version_manager = VersionManager()
        self.sync_engine = sync_engine or SyncEngine()

        self.setWindowTitle("文件同步工具")
        self.setMinimumSize(1200, 700)

        self._init_ui()
        self._init_menu()
        self._init_toolbar()
        self._init_statusbar()
        self._connect_callbacks()
        self._restore_geometry()

        self.refresh_timer = QTimer(self)
        self.refresh_timer.timeout.connect(self._refresh_ui)
        self.refresh_timer.start(500)

        self.conflict_check_timer = QTimer(self)
        self.conflict_check_timer.timeout.connect(self._check_conflicts)
        self.conflict_check_timer.start(2000)

    def _init_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)

        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(5, 5, 5, 5)

        splitter = QSplitter(Qt.Horizontal)

        left_group = QGroupBox("本地目录 (选择要同步的文件夹)")
        left_layout = QVBoxLayout(left_group)

        local_dir = self.config.local_dir
        sync_dirs = self.config.sync_directories

        self.folder_tree = FolderTreeWidget(local_dir, sync_dirs)
        self.folder_tree.selection_changed.connect(self._on_sync_dirs_changed)
        left_layout.addWidget(self.folder_tree)

        splitter.addWidget(left_group)

        middle_group = QGroupBox("同步任务")
        middle_layout = QVBoxLayout(middle_group)

        self.task_table = TaskTableWidget()
        middle_layout.addWidget(self.task_table)

        task_btn_layout = QHBoxLayout()
        self.sync_now_btn = QPushButton("立即同步")
        self.sync_now_btn.clicked.connect(self._sync_now)
        self.clear_btn = QPushButton("清除已完成")
        self.clear_btn.clicked.connect(self.task_table.clear_completed)
        task_btn_layout.addWidget(self.sync_now_btn)
        task_btn_layout.addStretch()
        task_btn_layout.addWidget(self.clear_btn)
        middle_layout.addLayout(task_btn_layout)

        splitter.addWidget(middle_group)

        right_group = QGroupBox("云端文件列表")
        right_layout = QVBoxLayout(right_group)

        cloud_dir = self.config.cloud_dir
        self.cloud_table = CloudFileWidget(cloud_dir, self.version_manager, self)
        right_layout.addWidget(self.cloud_table)

        cloud_btn_layout = QHBoxLayout()
        self.refresh_cloud_btn = QPushButton("刷新列表")
        self.refresh_cloud_btn.clicked.connect(self.cloud_table.refresh)
        cloud_btn_layout.addWidget(self.refresh_cloud_btn)
        cloud_btn_layout.addStretch()
        right_layout.addLayout(cloud_btn_layout)

        splitter.addWidget(right_group)

        splitter.setSizes([300, 500, 400])

        main_layout.addWidget(splitter)

    def _init_menu(self):
        menubar = self.menuBar()

        file_menu = menubar.addMenu("文件(&F)")

        settings_action = QAction("设置(&S)", self)
        settings_action.setShortcut("Ctrl+,")
        settings_action.triggered.connect(self._show_settings)
        file_menu.addAction(settings_action)

        file_menu.addSeparator()

        exit_action = QAction("退出(&X)", self)
        exit_action.setShortcut("Ctrl+Q")
        exit_action.triggered.connect(self._exit_app)
        file_menu.addAction(exit_action)

        sync_menu = menubar.addMenu("同步(&S)")

        sync_now_action = QAction("立即同步(&N)", self)
        sync_now_action.setShortcut("F5")
        sync_now_action.triggered.connect(self._sync_now)
        sync_menu.addAction(sync_now_action)

        pause_action = QAction("暂停同步(&P)", self)
        pause_action.setShortcut("F6")
        pause_action.triggered.connect(self._toggle_pause)
        sync_menu.addAction(pause_action)

        sync_menu.addSeparator()

        self.auto_sync_action = QAction("启用自动同步", self)
        self.auto_sync_action.setCheckable(True)
        self.auto_sync_action.setChecked(self.config.auto_sync_enabled)
        self.auto_sync_action.triggered.connect(self._toggle_auto_sync)
        sync_menu.addAction(self.auto_sync_action)

        help_menu = menubar.addMenu("帮助(&H)")

        about_action = QAction("关于(&A)", self)
        about_action.triggered.connect(self._show_about)
        help_menu.addAction(about_action)

    def _init_toolbar(self):
        toolbar = self.addToolBar("主工具栏")
        toolbar.setMovable(False)

        self.sync_now_toolbtn = QPushButton("立即同步")
        self.sync_now_toolbtn.clicked.connect(self._sync_now)
        toolbar.addWidget(self.sync_now_toolbtn)

        self.pause_toolbtn = QPushButton("暂停")
        self.pause_toolbtn.clicked.connect(self._toggle_pause)
        toolbar.addWidget(self.pause_toolbtn)

        toolbar.addSeparator()

        settings_btn = QPushButton("设置")
        settings_btn.clicked.connect(self._show_settings)
        toolbar.addWidget(settings_btn)

    def _init_statusbar(self):
        self.statusbar = QStatusBar()
        self.setStatusBar(self.statusbar)

        self.sync_status_label = QLabel("状态：就绪")
        self.statusbar.addWidget(self.sync_status_label)

        self.statusbar.addPermanentWidget(QLabel("  |  "))

        self.last_sync_label = QLabel("上次同步：--")
        self.statusbar.addPermanentWidget(self.last_sync_label)

    def _connect_callbacks(self):
        self.sync_engine.task_started.connect(self._on_task_started)
        self.sync_engine.task_progress.connect(self._on_task_progress)
        self.sync_engine.task_completed.connect(self._on_task_completed)
        self.sync_engine.task_failed.connect(self._on_task_failed)
        self.sync_engine.conflict_detected.connect(self._on_conflict_detected)

    def _restore_geometry(self):
        geo = self.config.window_geometry
        self.setGeometry(geo.get("x", 100), geo.get("y", 100),
                         geo.get("width", 1200), geo.get("height", 700))

    def _save_geometry(self):
        geo = {
            "x": self.geometry().x(),
            "y": self.geometry().y(),
            "width": self.geometry().width(),
            "height": self.geometry().height(),
        }
        self.config.window_geometry = geo

    def _on_sync_dirs_changed(self):
        sync_dirs = self.folder_tree.get_sync_directories()
        self.config.sync_directories = sync_dirs

    def _sync_now(self):
        if not self.config.is_configured():
            QMessageBox.warning(self, "未配置", "请先配置本地和云端目录。")
            return

        def sync_thread():
            self.sync_engine.full_scan_and_sync()

        thread = threading.Thread(target=sync_thread, daemon=True)
        thread.start()

        self.sync_status_label.setText("状态：同步中...")

    def _toggle_pause(self):
        if self.sync_engine.is_paused:
            self.sync_engine.resume()
            self.pause_toolbtn.setText("暂停")
            self.sync_status_label.setText("状态：运行中")
        else:
            self.sync_engine.pause()
            self.pause_toolbtn.setText("继续")
            self.sync_status_label.setText("状态：已暂停")

    def _toggle_auto_sync(self, checked):
        self.config.auto_sync_enabled = checked

    def _show_settings(self):
        dialog = SettingsDialog(self)
        dialog.exec_()

    def _show_about(self):
        QMessageBox.about(
            self,
            "关于文件同步工具",
            "文件同步工具 v1.0\n\n"
            "一个轻量级的文件同步工具，支持：\n"
            "• 双向同步\n"
            "• 版本历史和回滚\n"
            "• 冲突检测和解决\n"
            "• 后台自动同步\n\n"
            "使用 PyQt5 和 watchdog 构建"
        )

    def _exit_app(self):
        self._save_geometry()
        self.close()

    def _on_task_started(self, task):
        self.task_table.update_task(task)

    def _on_task_progress(self, task):
        self.task_table.update_task(task)

    def _on_task_completed(self, task):
        self.task_table.update_task(task)
        self.cloud_table.refresh()

    def _on_task_failed(self, task):
        self.task_table.update_task(task)

    def _on_conflict_detected(self, conflict):
        pass

    def _check_conflicts(self):
        for conflict in self.sync_engine.conflicts[:]:
            self._show_conflict_dialog(conflict)

    def _show_conflict_dialog(self, conflict: ConflictInfo):
        dialog = ConflictDialog(conflict, self)
        result = dialog.exec_()

        if result == QDialog.Accepted:
            self.sync_engine.resolve_conflict(conflict, dialog.result_keep_local)
            self.cloud_table.refresh()

    def _refresh_ui(self):
        last_sync = self.config.last_sync_time
        if last_sync:
            try:
                if isinstance(last_sync, str):
                    last_sync = datetime.fromisoformat(last_sync)
                self.last_sync_label.setText(f"上次同步：{last_sync.strftime('%Y-%m-%d %H:%M:%S')}")
            except (ValueError, Exception):
                self.last_sync_label.setText("上次同步：--")

        if self.sync_engine.is_running:
            if self.sync_engine.is_paused:
                self.sync_status_label.setText("状态：已暂停")
            else:
                self.sync_status_label.setText("状态：运行中")
        else:
            self.sync_status_label.setText("状态：就绪")

    def _on_cloud_item_double_clicked(self, index):
        pass

    def showEvent(self, event):
        super().showEvent(event)
        self.cloud_table.refresh()

    def closeEvent(self, event):
        self._save_geometry()
        event.ignore()
        self.hide()

    def really_close(self):
        self.sync_engine.stop()
        self.refresh_timer.stop()
        self.conflict_check_timer.stop()
        super().close()
