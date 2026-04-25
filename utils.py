import os
import hashlib
import shutil
from pathlib import Path
from datetime import datetime


def get_file_hash(file_path):
    """计算文件的MD5哈希值"""
    hash_md5 = hashlib.md5()
    try:
        with open(file_path, "rb") as f:
            for chunk in iter(lambda: f.read(4096), b""):
                hash_md5.update(chunk)
        return hash_md5.hexdigest()
    except (IOError, PermissionError):
        return None


def get_file_info(file_path):
    """获取文件信息"""
    path = Path(file_path)
    if not path.exists():
        return None

    try:
        stat = path.stat()
        return {
            "path": str(path),
            "name": path.name,
            "size": stat.st_size,
            "mtime": datetime.fromtimestamp(stat.st_mtime),
            "is_dir": path.is_dir(),
            "extension": path.suffix.lower() if path.is_file() else None,
            "hash": get_file_hash(path) if path.is_file() else None,
        }
    except (IOError, PermissionError):
        return None


def format_size(size_bytes):
    """格式化文件大小"""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    elif size_bytes < 1024 * 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.1f} MB"
    else:
        return f"{size_bytes / (1024 * 1024 * 1024):.1f} GB"


def format_time(seconds):
    """格式化时间（秒转换为可读格式）"""
    if seconds < 0:
        return "--:--"
    if seconds < 60:
        return f"{int(seconds)}秒"
    elif seconds < 3600:
        minutes = int(seconds / 60)
        return f"{minutes}分{int(seconds % 60)}秒"
    else:
        hours = int(seconds / 3600)
        minutes = int((seconds % 3600) / 60)
        return f"{hours}时{minutes}分"


def format_speed(bytes_per_second):
    """格式化速度"""
    if bytes_per_second < 1024:
        return f"{bytes_per_second} B/s"
    elif bytes_per_second < 1024 * 1024:
        return f"{bytes_per_second / 1024:.1f} KB/s"
    elif bytes_per_second < 1024 * 1024 * 1024:
        return f"{bytes_per_second / (1024 * 1024):.1f} MB/s"
    else:
        return f"{bytes_per_second / (1024 * 1024 * 1024):.1f} GB/s"


def ensure_dir_exists(directory):
    """确保目录存在"""
    Path(directory).mkdir(parents=True, exist_ok=True)


def safe_copy(src, dst, chunk_size=4096, callback=None):
    """安全复制文件，支持进度回调"""
    src_path = Path(src)
    dst_path = Path(dst)

    if not src_path.exists():
        return False

    if src_path.is_dir():
        return False

    dst_path.parent.mkdir(parents=True, exist_ok=True)

    total_size = src_path.stat().st_size
    copied_size = 0

    try:
        with open(src_path, "rb") as f_src, open(dst_path, "wb") as f_dst:
            while True:
                chunk = f_src.read(chunk_size)
                if not chunk:
                    break
                f_dst.write(chunk)
                copied_size += len(chunk)

                if callback and total_size > 0:
                    callback(copied_size, total_size)

        src_mtime = src_path.stat().st_mtime
        os.utime(dst_path, (src_mtime, src_mtime))

        return True
    except (IOError, PermissionError, Exception):
        if dst_path.exists():
            try:
                dst_path.unlink()
            except:
                pass
        return False


def safe_move(src, dst):
    """安全移动文件"""
    try:
        shutil.move(str(src), str(dst))
        return True
    except (IOError, PermissionError, Exception):
        return False


def safe_delete(path):
    """安全删除文件或目录"""
    try:
        path = Path(path)
        if path.is_file():
            path.unlink()
        elif path.is_dir():
            shutil.rmtree(path)
        return True
    except (IOError, PermissionError, Exception):
        return False


def get_relative_path(full_path, base_path):
    """获取相对路径"""
    try:
        return str(Path(full_path).relative_to(base_path))
    except ValueError:
        return full_path


def scan_directory(directory, recursive=True):
    """扫描目录获取所有文件和子目录"""
    results = []
    base_path = Path(directory)

    if not base_path.exists() or not base_path.is_dir():
        return results

    try:
        if recursive:
            for root, dirs, files in os.walk(base_path):
                for name in files + dirs:
                    full_path = Path(root) / name
                    info = get_file_info(full_path)
                    if info:
                        results.append(info)
        else:
            for item in base_path.iterdir():
                info = get_file_info(item)
                if info:
                    results.append(info)
    except (IOError, PermissionError):
        pass

    return results


def are_files_same(file1, file2):
    """比较两个文件是否相同"""
    info1 = get_file_info(file1)
    info2 = get_file_info(file2)

    if info1 is None or info2 is None:
        return False

    if info1["size"] != info2["size"]:
        return False

    if info1["hash"] and info2["hash"]:
        return info1["hash"] == info2["hash"]

    return info1["mtime"] == info2["mtime"]


def get_timestamp_string(dt=None):
    """生成时间戳字符串"""
    if dt is None:
        dt = datetime.now()
    return dt.strftime("%Y%m%d_%H%M%S")
