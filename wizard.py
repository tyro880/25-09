import os
from pathlib import Path
from PyQt5.QtWidgets import (
    QWizard,
    QWizardPage,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QFileDialog,
    QMessageBox,
    QCheckBox,
    QGroupBox,
    QSpinBox,
    QFormLayout,
)
from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QFont, QPixmap, QIcon

from config_manager import ConfigManager
from logger import get_logger


class WelcomePage(QWizardPage):
    """欢迎页面"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setTitle("欢迎使用文件同步工具")
        self.setSubTitle("此向导将帮助您配置本地同步目录和云端目录。")

        layout = QVBoxLayout(self)

        welcome_label = QLabel(
            "文件同步工具让您可以轻松地在本地和云端之间同步文件。\n"
            "主要功能：\n"
            "• 双向同步：本地修改上传，云端更新下拉\n"
            "• 版本历史：支持回滚到任意历史版本\n"
            "• 冲突检测：自动检测并提示文件冲突\n"
            "• 自动同步：后台静默运行，定时扫描变更\n"
        )
        welcome_label.setWordWrap(True)
        layout.addWidget(welcome_label)

        layout.addSpacing(20)

        hint_label = QLabel(
            "提示：\n"
            "• 本工具使用本地另一个目录来模拟云端存储\n"
            "• 您需要选择两个不同的目录分别作为本地和云端\n"
            "• 首次配置后，您可以随时在设置中修改这些选项"
        )
        hint_label.setWordWrap(True)
        hint_label.setStyleSheet("color: #666666; padding: 10px; background-color: #f5f5f5; border-radius: 5px;")
        layout.addWidget(hint_label)

        layout.addStretch()


class LocalDirPage(QWizardPage):
    """本地目录选择页面"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setTitle("选择本地同步目录")
        self.setSubTitle("选择要同步的本地文件夹。此文件夹中的文件将与云端同步。")

        layout = QVBoxLayout(self)

        form_layout = QFormLayout()

        self.dir_edit = QLineEdit()
        self.dir_edit.setPlaceholderText("例如：C:\\Users\\Documents\\Sync")

        browse_btn = QPushButton("浏览...")
        browse_btn.clicked.connect(self._browse_directory)

        dir_layout = QHBoxLayout()
        dir_layout.addWidget(self.dir_edit)
        dir_layout.addWidget(browse_btn)

        form_layout.addRow("本地目录：", dir_layout)

        layout.addLayout(form_layout)

        layout.addSpacing(10)

        hint_label = QLabel(
            "建议选择一个专门用于同步的目录，例如：\n"
            "• Windows: C:\\Users\\用户名\\SyncFolder\n"
            "• 该目录下的所有子目录和文件都将被监控"
        )
        hint_label.setWordWrap(True)
        hint_label.setStyleSheet("color: #666666;")
        layout.addWidget(hint_label)

        layout.addStretch()

        self.registerField("local_dir*", self.dir_edit)

    def _browse_directory(self):
        directory = QFileDialog.getExistingDirectory(
            self, "选择本地同步目录", "", QFileDialog.ShowDirsOnly
        )
        if directory:
            self.dir_edit.setText(directory)

    def validatePage(self):
        dir_path = Path(self.dir_edit.text().strip())
        if not dir_path.exists():
            reply = QMessageBox.question(
                self,
                "目录不存在",
                f"目录 '{dir_path}' 不存在。是否创建该目录？",
                QMessageBox.Yes | QMessageBox.No,
            )
            if reply == QMessageBox.Yes:
                try:
                    dir_path.mkdir(parents=True, exist_ok=True)
                    return True
                except Exception as e:
                    QMessageBox.warning(self, "创建失败", f"无法创建目录：{e}")
                    return False
            return False

        if not dir_path.is_dir():
            QMessageBox.warning(self, "无效路径", "请选择一个有效的目录。")
            return False

        return True


class CloudDirPage(QWizardPage):
    """云端目录选择页面"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setTitle("选择云端模拟目录")
        self.setSubTitle("选择一个本地目录来模拟云端存储。此目录将作为云端存储使用。")

        layout = QVBoxLayout(self)

        form_layout = QFormLayout()

        self.dir_edit = QLineEdit()
        self.dir_edit.setPlaceholderText("例如：C:\\Users\\Documents\\CloudStorage")

        browse_btn = QPushButton("浏览...")
        browse_btn.clicked.connect(self._browse_directory)

        dir_layout = QHBoxLayout()
        dir_layout.addWidget(self.dir_edit)
        dir_layout.addWidget(browse_btn)

        form_layout.addRow("云端目录：", dir_layout)

        layout.addLayout(form_layout)

        layout.addSpacing(10)

        hint_label = QLabel(
            "重要提示：\n"
            "• 云端目录不能与本地目录相同\n"
            "• 建议选择不同位置的目录，例如不同的磁盘分区\n"
            "• 该目录将存储同步的文件和版本历史数据"
        )
        hint_label.setWordWrap(True)
        hint_label.setStyleSheet("color: #666666;")
        layout.addWidget(hint_label)

        layout.addStretch()

        self.registerField("cloud_dir*", self.dir_edit)

    def _browse_directory(self):
        directory = QFileDialog.getExistingDirectory(
            self, "选择云端模拟目录", "", QFileDialog.ShowDirsOnly
        )
        if directory:
            self.dir_edit.setText(directory)

    def validatePage(self):
        cloud_dir = Path(self.dir_edit.text().strip())
        local_dir = Path(self.field("local_dir")) if self.field("local_dir") else None

        if local_dir and cloud_dir == local_dir:
            QMessageBox.warning(self, "无效选择", "云端目录不能与本地目录相同。请选择另一个目录。")
            return False

        if not cloud_dir.exists():
            reply = QMessageBox.question(
                self,
                "目录不存在",
                f"目录 '{cloud_dir}' 不存在。是否创建该目录？",
                QMessageBox.Yes | QMessageBox.No,
            )
            if reply == QMessageBox.Yes:
                try:
                    cloud_dir.mkdir(parents=True, exist_ok=True)
                    return True
                except Exception as e:
                    QMessageBox.warning(self, "创建失败", f"无法创建目录：{e}")
                    return False
            return False

        if not cloud_dir.is_dir():
            QMessageBox.warning(self, "无效路径", "请选择一个有效的目录。")
            return False

        return True


class SettingsPage(QWizardPage):
    """高级设置页面"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setTitle("同步设置")
        self.setSubTitle("配置同步选项。您可以稍后在设置中修改这些选项。")

        layout = QVBoxLayout(self)

        sync_group = QGroupBox("同步选项")
        sync_layout = QVBoxLayout(sync_group)

        self.auto_sync_check = QCheckBox("启用自动同步")
        self.auto_sync_check.setChecked(True)
        self.auto_sync_check.stateChanged.connect(self._toggle_auto_sync)
        sync_layout.addWidget(self.auto_sync_check)

        interval_layout = QHBoxLayout()
        self.interval_label = QLabel("自动同步间隔：")
        self.interval_spin = QSpinBox()
        self.interval_spin.setRange(10, 3600)
        self.interval_spin.setValue(60)
        self.interval_spin.setSuffix(" 秒")
        interval_layout.addWidget(self.interval_label)
        interval_layout.addWidget(self.interval_spin)
        interval_layout.addStretch()
        sync_layout.addLayout(interval_layout)

        layout.addWidget(sync_group)

        version_group = QGroupBox("版本控制")
        version_layout = QVBoxLayout(version_group)

        max_ver_layout = QHBoxLayout()
        max_ver_label = QLabel("保留的最大版本数：")
        self.max_versions_spin = QSpinBox()
        self.max_versions_spin.setRange(1, 100)
        self.max_versions_spin.setValue(10)
        self.max_versions_spin.setSuffix(" 个版本")
        max_ver_layout.addWidget(max_ver_label)
        max_ver_layout.addWidget(self.max_versions_spin)
        max_ver_layout.addStretch()
        version_layout.addLayout(max_ver_layout)

        version_hint = QLabel("版本历史将存储在云端目录中，用于文件回滚。")
        version_hint.setStyleSheet("color: #666666;")
        version_layout.addWidget(version_hint)

        layout.addWidget(version_group)

        layout.addStretch()

        self.registerField("auto_sync", self.auto_sync_check)
        self.registerField("sync_interval", self.interval_spin)
        self.registerField("max_versions", self.max_versions_spin)

    def _toggle_auto_sync(self, state):
        enabled = state == Qt.Checked
        self.interval_label.setEnabled(enabled)
        self.interval_spin.setEnabled(enabled)


class FinishPage(QWizardPage):
    """完成页面"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setTitle("配置完成")
        self.setSubTitle("您的同步设置已准备就绪。")

        layout = QVBoxLayout(self)

        self.summary_label = QLabel()
        self.summary_label.setWordWrap(True)
        layout.addWidget(self.summary_label)

        layout.addSpacing(20)

        start_label = QLabel(
            "点击「完成」按钮启动同步工具。\n"
            "• 工具将最小化到系统托盘\n"
            "• 开始自动监控并同步您的文件"
        )
        start_label.setWordWrap(True)
        layout.addWidget(start_label)

        layout.addStretch()

    def initializePage(self):
        local_dir = self.field("local_dir") or "未设置"
        cloud_dir = self.field("cloud_dir") or "未设置"
        auto_sync = "启用" if self.field("auto_sync") else "禁用"
        interval = self.field("sync_interval") or 60
        max_versions = self.field("max_versions") or 10

        self.summary_label.setText(
            f"您的配置摘要：\n\n"
            f"📁 本地目录：{local_dir}\n"
            f"☁️  云端目录：{cloud_dir}\n\n"
            f"⚙️  自动同步：{auto_sync}\n"
            f"⏰ 同步间隔：{interval} 秒\n"
            f"📜 最大版本数：{max_versions}"
        )


class SetupWizard(QWizard):
    """设置向导"""

    setup_completed = pyqtSignal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)

        self.setWindowTitle("文件同步工具 - 首次配置")
        self.setMinimumSize(600, 500)
        self.setWizardStyle(QWizard.ModernStyle)
        self.setOption(QWizard.HaveHelpButton, False)

        self.welcome_page = WelcomePage()
        self.local_dir_page = LocalDirPage()
        self.cloud_dir_page = CloudDirPage()
        self.settings_page = SettingsPage()
        self.finish_page = FinishPage()

        self.addPage(self.welcome_page)
        self.addPage(self.local_dir_page)
        self.addPage(self.cloud_dir_page)
        self.addPage(self.settings_page)
        self.addPage(self.finish_page)

        self.config = ConfigManager()
        self.logger = get_logger()

    def accept(self):
        try:
            local_dir = Path(self.field("local_dir"))
            cloud_dir = Path(self.field("cloud_dir"))
            auto_sync = bool(self.field("auto_sync"))
            sync_interval = int(self.field("sync_interval"))
            max_versions = int(self.field("max_versions"))

            self.config.local_dir = local_dir
            self.config.cloud_dir = cloud_dir
            self.config.auto_sync_enabled = auto_sync
            self.config.sync_interval = sync_interval
            self.config.max_versions = max_versions
            self.config.first_run = False
            self.config.save_config()

            self.logger.info("首次配置完成")
            super().accept()
            self.setup_completed.emit(True)

        except Exception as e:
            self.logger.error(f"保存配置失败: {e}")
            QMessageBox.critical(self, "错误", f"保存配置失败：{e}")

    def reject(self):
        self.setup_completed.emit(False)
        super().reject()
