import logging
import os
from pathlib import Path
from datetime import datetime
from config_manager import ConfigManager


class SyncLogger:
    _instance = None
    _initialized = False

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if SyncLogger._initialized:
            return

        config = ConfigManager()
        log_dir = config.log_dir

        self.logger = logging.getLogger("SyncTool")
        self.logger.setLevel(logging.DEBUG)
        self.logger.handlers.clear()

        log_format = logging.Formatter(
            "%(asctime)s - %(name)s - %(levelname)s - %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S"
        )

        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.INFO)
        console_handler.setFormatter(log_format)
        self.logger.addHandler(console_handler)

        today = datetime.now().strftime("%Y-%m-%d")
        log_file = log_dir / f"sync_{today}.log"

        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(log_format)
        self.logger.addHandler(file_handler)

        SyncLogger._initialized = True

    def debug(self, message):
        self.logger.debug(message)

    def info(self, message):
        self.logger.info(message)

    def warning(self, message):
        self.logger.warning(message)

    def error(self, message):
        self.logger.error(message)

    def critical(self, message):
        self.logger.critical(message)

    def sync(self, message):
        self.info(f"[SYNC] {message}")

    def conflict(self, message):
        self.warning(f"[CONFLICT] {message}")

    def version(self, message):
        self.info(f"[VERSION] {message}")


def get_logger():
    return SyncLogger()
