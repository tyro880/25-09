import sys
import os
from pathlib import Path
from PyQt5.QtWidgets import (
    QSystemTrayIcon,
    QMenu,
    QAction,
    QApplication,
    QMessageBox,
)
from PyQt5.QtCore import Qt, pyqtSignal, QObject
from PyQt5.QtGui import QIcon, QPixmap, QPainter, QColor, QFont, QPen

from config_manager import ConfigManager
from logger import get_logger


class TrayIcon(QSystemTrayIcon):
    """系统托盘图标"""

    show_main_window = pyqtSignal()
    exit_app = pyqtSignal()

    def __init__(self, sync_engine, parent=None):
        super().__init__(parent)

        self.config = ConfigManager()
        self.logger = get_logger()
        self.sync_engine = sync_engine

        self._create_icon()
        self._create_menu()
        self._connect_signals()

        self.setToolTip("文件同步工具 - 就绪")
        self.activated.connect(self._on_activated)

    def _create_icon(self):
        """创建托盘图标"""
        pixmap = QPixmap(32, 32)
        pixmap.fill(Qt.transparent)

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)

        painter.setBrush(QColor(52, 152, 219))
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(2, 2, 28, 28)

        painter.setPen(QPen(QColor(255, 255, 255), 3))
        painter.drawLine(16, 8, 16, 24)
        painter.drawLine(8, 16, 24, 16)

        painter.end()

        self._default_icon = QIcon(pixmap)
        self._syncing_icon = self._create_syncing_icon()
        self._paused_icon = self._create_paused_icon()
        self._error_icon = self._create_error_icon()

        self.setIcon(self._default_icon)

    def _create_syncing_icon(self) -> QIcon:
        """创建同步中图标"""
        pixmap = QPixmap(32, 32)
        pixmap.fill(Qt.transparent)

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)

        painter.setBrush(QColor(46, 204, 113))
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(2, 2, 28, 28)

        painter.setPen(QPen(QColor(255, 255, 255), 3))
        painter.drawArc(8, 8, 16, 16, 0, 270 * 16)
        painter.drawLine(20, 12, 24, 10)
        painter.drawLine(20, 12, 18, 16)

        painter.end()

        return QIcon(pixmap)

    def _create_paused_icon(self) -> QIcon:
        """创建已暂停图标"""
        pixmap = QPixmap(32, 32)
        pixmap.fill(Qt.transparent)

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)

        painter.setBrush(QColor(241, 196, 15))
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(2, 2, 28, 28)

        painter.setBrush(QColor(255, 255, 255))
        painter.setPen(Qt.NoPen)
        painter.drawRect(10, 8, 4, 16)
        painter.drawRect(18, 8, 4, 16)

        painter.end()

        return QIcon(pixmap)

    def _create_error_icon(self) -> QIcon:
        """创建错误图标"""
        pixmap = QPixmap(32, 32)
        pixmap.fill(Qt.transparent)

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)

        painter.setBrush(QColor(231, 76, 60))
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(2, 2, 28, 28)

        painter.setPen(QPen(QColor(255, 255, 255), 3))
        painter.drawLine(10, 10, 22, 22)
        painter.drawLine(22, 10, 10, 22)

        painter.end()

        return QIcon(pixmap)

    def _create_menu(self):
        """创建托盘菜单"""
        self.menu = QMenu()

        self.show_action = QAction("显示主窗口", self)
        self.show_action.triggered.connect(self.show_main_window.emit)
        self.menu.addAction(self.show_action)

        self.menu.addSeparator()

        self.sync_now_action = QAction("立即同步", self)
        self.sync_now_action.triggered.connect(self._sync_now)
        self.menu.addAction(self.sync_now_action)

        self.toggle_pause_action = QAction("暂停同步", self)
        self.toggle_pause_action.triggered.connect(self._toggle_pause)
        self.menu.addAction(self.toggle_pause_action)

        self.menu.addSeparator()

        self.auto_sync_action = QAction("启用自动同步", self)
        self.auto_sync_action.setCheckable(True)
        self.auto_sync_action.setChecked(self.config.auto_sync_enabled)
        self.auto_sync_action.triggered.connect(self._toggle_auto_sync)
        self.menu.addAction(self.auto_sync_action)

        self.menu.addSeparator()

        self.status_action = QAction("状态：就绪", self)
        self.status_action.setEnabled(False)
        self.menu.addAction(self.status_action)

        self.menu.addSeparator()

        self.exit_action = QAction("退出", self)
        self.exit_action.triggered.connect(self.exit_app.emit)
        self.menu.addAction(self.exit_action)

        self.setContextMenu(self.menu)

    def _connect_signals(self):
        """连接信号"""
        pass

    def _on_activated(self, reason):
        """托盘图标激活事件"""
        if reason == QSystemTrayIcon.DoubleClick:
            self.show_main_window.emit()

    def _sync_now(self):
        """立即同步"""
        import threading
        thread = threading.Thread(target=self.sync_engine.full_scan_and_sync, daemon=True)
        thread.start()

    def _toggle_pause(self):
        """切换暂停状态"""
        if self.sync_engine.is_paused:
            self.sync_engine.resume()
            self.toggle_pause_action.setText("暂停同步")
        else:
            self.sync_engine.pause()
            self.toggle_pause_action.setText("恢复同步")

    def _toggle_auto_sync(self, checked):
        """切换自动同步"""
        self.config.auto_sync_enabled = checked

    def update_status(self, is_syncing: bool = False, is_paused: bool = False,
                       has_error: bool = False, message: str = ""):
        """更新托盘状态"""
        if has_error:
            self.setIcon(self._error_icon)
            status_text = f"状态：{message}" if message else "状态：错误"
        elif is_syncing:
            self.setIcon(self._syncing_icon)
            status_text = "状态：同步中..."
        elif is_paused:
            self.setIcon(self._paused_icon)
            status_text = "状态：已暂停"
        else:
            self.setIcon(self._default_icon)
            status_text = "状态：就绪"

        self.setToolTip(f"文件同步工具\n{status_text}")
        self.status_action.setText(status_text)

    def show_message(self, title: str, message: str,
                     icon_type=QSystemTrayIcon.Information, timeout: int = 3000):
        """显示气泡通知"""
        if self.isSystemTrayAvailable():
            self.showMessage(title, message, icon_type, timeout)

    def show_sync_complete(self, success: bool = True):
        """显示同步完成通知"""
        if success:
            self.show_message("同步完成", "所有文件已同步完成。", QSystemTrayIcon.Information)
        else:
            self.show_message("同步失败", "部分文件同步失败，请查看日志。", QSystemTrayIcon.Warning)

    def show_conflict_detected(self, file_name: str):
        """显示冲突检测通知"""
        self.show_message(
            "文件冲突",
            f"文件 '{file_name}' 存在冲突，请选择要保留的版本。",
            QSystemTrayIcon.Critical
        )
