import json
import os
from pathlib import Path
from datetime import datetime


class ConfigManager:
    _instance = None
    _initialized = False

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if ConfigManager._initialized:
            return

        self.app_data_dir = Path.home() / ".sync_tool"
        self.config_file = self.app_data_dir / "config.json"
        self.version_dir = self.app_data_dir / "versions"
        self.log_dir = self.app_data_dir / "logs"

        self._ensure_directories()
        self._config = self._load_config()

        ConfigManager._initialized = True

    def _ensure_directories(self):
        self.app_data_dir.mkdir(parents=True, exist_ok=True)
        self.version_dir.mkdir(parents=True, exist_ok=True)
        self.log_dir.mkdir(parents=True, exist_ok=True)

    def _load_config(self):
        default_config = {
            "local_dir": "",
            "cloud_dir": "",
            "sync_directories": [],
            "auto_sync_enabled": True,
            "sync_interval": 60,
            "max_versions": 10,
            "first_run": True,
            "last_sync_time": None,
            "window_geometry": {"x": 100, "y": 100, "width": 1200, "height": 700},
        }

        if self.config_file.exists():
            try:
                with open(self.config_file, "r", encoding="utf-8") as f:
                    saved_config = json.load(f)
                    default_config.update(saved_config)
            except (json.JSONDecodeError, IOError):
                pass

        return default_config

    def save_config(self):
        try:
            with open(self.config_file, "w", encoding="utf-8") as f:
                json.dump(self._config, f, indent=2, ensure_ascii=False)
            return True
        except IOError:
            return False

    @property
    def local_dir(self):
        return Path(self._config.get("local_dir", "")) if self._config.get("local_dir") else None

    @local_dir.setter
    def local_dir(self, value):
        self._config["local_dir"] = str(value) if value else ""
        self.save_config()

    @property
    def cloud_dir(self):
        return Path(self._config.get("cloud_dir", "")) if self._config.get("cloud_dir") else None

    @cloud_dir.setter
    def cloud_dir(self, value):
        self._config["cloud_dir"] = str(value) if value else ""
        self.save_config()

    @property
    def sync_directories(self):
        return self._config.get("sync_directories", [])

    @sync_directories.setter
    def sync_directories(self, value):
        self._config["sync_directories"] = value
        self.save_config()

    @property
    def auto_sync_enabled(self):
        return self._config.get("auto_sync_enabled", True)

    @auto_sync_enabled.setter
    def auto_sync_enabled(self, value):
        self._config["auto_sync_enabled"] = value
        self.save_config()

    @property
    def sync_interval(self):
        return self._config.get("sync_interval", 60)

    @sync_interval.setter
    def sync_interval(self, value):
        self._config["sync_interval"] = value
        self.save_config()

    @property
    def max_versions(self):
        return self._config.get("max_versions", 10)

    @max_versions.setter
    def max_versions(self, value):
        self._config["max_versions"] = value
        self.save_config()

    @property
    def first_run(self):
        return self._config.get("first_run", True)

    @first_run.setter
    def first_run(self, value):
        self._config["first_run"] = value
        self.save_config()

    @property
    def last_sync_time(self):
        return self._config.get("last_sync_time")

    @last_sync_time.setter
    def last_sync_time(self, value):
        if value:
            self._config["last_sync_time"] = value.isoformat() if isinstance(value, datetime) else value
        else:
            self._config["last_sync_time"] = None
        self.save_config()

    @property
    def window_geometry(self):
        return self._config.get("window_geometry", {"x": 100, "y": 100, "width": 1200, "height": 700})

    @window_geometry.setter
    def window_geometry(self, value):
        self._config["window_geometry"] = value
        self.save_config()

    def is_configured(self):
        return bool(self._config.get("local_dir")) and bool(self._config.get("cloud_dir"))

    def add_sync_directory(self, directory):
        if directory not in self._config["sync_directories"]:
            self._config["sync_directories"].append(directory)
            self.save_config()

    def remove_sync_directory(self, directory):
        if directory in self._config["sync_directories"]:
            self._config["sync_directories"].remove(directory)
            self.save_config()
