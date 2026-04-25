import sys
import os
from pathlib import Path

from PyQt5.QtWidgets import QApplication, QMessageBox
from PyQt5.QtCore import Qt, QTimer

from config_manager import ConfigManager
from logger import get_logger
from sync_engine import SyncEngine
from wizard import SetupWizard
from main_window import MainWindow
from tray_icon import TrayIcon


def is_first_run() -> bool:
    """检查是否是首次运行"""
    config = ConfigManager()
    return config.first_run or not config.is_configured()


def run_setup_wizard(app: QApplication) -> bool:
    """运行首次配置向导"""
    wizard = SetupWizard()
    result = wizard.exec_()
    return result == SetupWizard.Accepted


class SyncApplication:
    """同步应用主类"""

    def __init__(self):
        self.app = QApplication(sys.argv)
        self.app.setQuitOnLastWindowClosed(False)

        self.config = ConfigManager()
        self.logger = get_logger()

        self.sync_engine = SyncEngine()
        self.main_window = None
        self.tray_icon = None

        self._init_ui()
        self._connect_signals()

    def _init_ui(self):
        """初始化UI"""
        self.main_window = MainWindow(self.sync_engine)

        self.tray_icon = TrayIcon(self.sync_engine)
        self.tray_icon.show()

    def _connect_signals(self):
        """连接信号"""
        self.tray_icon.show_main_window.connect(self._show_main_window)
        self.tray_icon.exit_app.connect(self._exit_app)

        self.sync_engine.connect_callback("task_started", self._on_task_started)
        self.sync_engine.connect_callback("task_completed", self._on_task_completed)
        self.sync_engine.connect_callback("conflict_detected", self._on_conflict_detected)

    def _show_main_window(self):
        """显示主窗口"""
        if self.main_window:
            self.main_window.show()
            self.main_window.raise_()
            self.main_window.activateWindow()

    def _exit_app(self):
        """退出应用"""
        reply = QMessageBox.question(
            None,
            "确认退出",
            "确定要退出文件同步工具吗？\n同步将停止。",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )

        if reply == QMessageBox.Yes:
            self.logger.info("用户请求退出应用")
            self._cleanup_and_exit()

    def _cleanup_and_exit(self):
        """清理并退出"""
        if self.sync_engine:
            self.sync_engine.stop()

        if self.main_window:
            self.main_window.really_close()

        if self.tray_icon:
            self.tray_icon.hide()

        self.logger.info("应用已退出")
        self.app.quit()
        sys.exit(0)

    def _on_task_started(self, task):
        """任务开始"""
        if self.tray_icon:
            self.tray_icon.update_status(is_syncing=True)

    def _on_task_completed(self, task):
        """任务完成"""
        if self.sync_engine.get_running_tasks():
            return

        if self.tray_icon:
            is_paused = self.sync_engine.is_paused
            self.tray_icon.update_status(is_syncing=False, is_paused=is_paused)

        pending = self.sync_engine.get_pending_tasks()
        if not pending:
            if self.tray_icon:
                self.tray_icon.show_sync_complete(success=True)

    def _on_conflict_detected(self, conflict):
        """冲突检测"""
        if self.tray_icon:
            file_name = Path(conflict.relative_path).name
            self.tray_icon.show_conflict_detected(file_name)

    def start(self):
        """启动应用"""
        self.logger.info("启动文件同步工具")

        if self.config.is_configured():
            try:
                self.sync_engine.start()
                self.logger.info("同步引擎已启动")
            except Exception as e:
                self.logger.error(f"启动同步引擎失败: {e}")

        self._show_main_window()

        self.logger.info("应用主循环开始")
        sys.exit(self.app.exec_())


def main():
    """主函数"""
    logger = get_logger()
    logger.info("=" * 50)
    logger.info("文件同步工具启动")
    logger.info("=" * 50)

    try:
        if is_first_run():
            logger.info("检测到首次运行，启动配置向导")

            app = QApplication(sys.argv)

            if run_setup_wizard(app):
                logger.info("配置完成，启动主应用")
                app.quit()
            else:
                logger.info("用户取消配置，退出")
                sys.exit(0)

        sync_app = SyncApplication()
        sync_app.start()

    except Exception as e:
        logger.critical(f"应用发生致命错误: {e}")
        import traceback
        logger.critical(traceback.format_exc())

        try:
            app = QApplication(sys.argv)
            QMessageBox.critical(
                None,
                "错误",
                f"应用发生错误：{e}\n请查看日志文件获取详细信息。"
            )
        except:
            pass

        sys.exit(1)


if __name__ == "__main__":
    main()
