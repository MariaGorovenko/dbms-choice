"""Bounded, read-only filesystem inspection of a server-assigned source directory.

Only the configured mount and UUID-named source directories are accessible.
No symlinks, hard links, special files or nested mounts are followed.
"""
from __future__ import annotations

import errno
import hashlib
import os
import pwd
import re
import stat
import time
import zlib
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from pathlib import Path, PurePosixPath
from uuid import UUID

from app.ecology import AssetInfo, assess_assets

MAX_ENTRIES = 2000
MAX_FILE_BYTES = 50 * 1024**2
MAX_TOTAL_BYTES = 250 * 1024**2
MAX_DEPTH = 20
MAX_SECONDS = 45
DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
FILE_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK


@dataclass
class FileMetadata:
    path: str
    asset_type: str
    size_bytes: int
    content_hash: str
    owner_name: str | None
    created_at: datetime | None
    modified_at: datetime | None
    accessed_at: datetime | None
    compressed_bytes: int | None = None

    def snapshot(self):
        return {
            "path": self.path, "asset_type": self.asset_type, "size_bytes": self.size_bytes,
            "content_hash": self.content_hash, "owner_name": self.owner_name,
            "compressed_bytes": self.compressed_bytes,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "modified_at": self.modified_at.isoformat() if self.modified_at else None,
            "accessed_at": self.accessed_at.isoformat() if self.accessed_at else None,
        }


@dataclass
class InventoryResult:
    files: list[FileMetadata] = field(default_factory=list)
    issues: list[dict] = field(default_factory=list)
    status: str = "completed"
    entries: int = 0
    bytes_read: int = 0

    def issue(self, path: str, reason: str, *, incomplete: bool = False):
        self.issues.append({"path": path, "reason": reason, "incomplete": incomplete})
        if incomplete and self.status == "completed":
            self.status = "partial"


def _date(value):
    if value is None:
        return None
    try:
        return datetime.fromtimestamp(value, timezone.utc)
    except (ValueError, OverflowError, OSError):
        return None


def classify(name: str) -> str:
    suffix = PurePosixPath(name).suffix.lower()
    if suffix in {".bak", ".backup", ".dump", ".sql"}:
        return "backup"
    if suffix in {".csv", ".tsv", ".json", ".jsonl", ".parquet", ".xml"}:
        return "export"
    if suffix in {".pdf", ".docx", ".xlsx", ".txt", ".html", ".md"}:
        return "report"
    return "other"


def create_directory(root: Path, source_id: UUID, *, demo: bool):
    """Create only a fresh, server-generated directory. Never overwrite files."""
    root_fd = os.open(root, DIR_FLAGS)
    try:
        os.mkdir(str(source_id), mode=0o750, dir_fd=root_fd)
        if not demo:
            return
        fd = os.open(str(source_id), DIR_FLAGS, dir_fd=root_fd)
        try:
            fixtures = {
                "orders.csv": (b"id,total\n1,100\n2,150\n", False),
                "orders_copy.csv": (b"id,total\n1,100\n2,150\n", True),
                "report_v1.json": (b'{"version":1,"orders":1}\n', True),
                "report_v2.json": (b'{"version":2,"orders":2}\n', False),
                "old_export.json": (b'{"archival":true}\n', True),
                "backup.sql": (b"-- synthetic demonstration SQL dump\nSELECT 1;\n", False),
                "readme.txt": (b"Demo inventory; no enterprise data.\n", False),
            }
            now = datetime.now(timezone.utc)
            for name, (data, old) in fixtures.items():
                file_fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                                  0o640, dir_fd=fd)
                with os.fdopen(file_fd, "wb") as stream:
                    stream.write(data)
                # Deliberately date only synthetic fixture files, not user files.
                timestamp = (now - timedelta(days=500 if old else 1)).timestamp()
                os.utime(name, (timestamp, timestamp), dir_fd=fd, follow_symlinks=False)
        finally:
            os.close(fd)
    finally:
        os.close(root_fd)


def scan_directory(root: Path, source_id: UUID) -> InventoryResult:
    result = InventoryResult()
    deadline = time.monotonic() + MAX_SECONDS

    def expired():
        return time.monotonic() > deadline

    def read_file(fd, name, path, previous, device):
        noatime = getattr(os, "O_NOATIME", 0)
        try:
            file_fd = os.open(name, FILE_FLAGS | noatime, dir_fd=fd)
        except OSError as exc:
            if not noatime or exc.errno not in (errno.EPERM, errno.EACCES, errno.EINVAL, errno.EOPNOTSUPP):
                raise
            noatime = 0
            file_fd = os.open(name, FILE_FLAGS, dir_fd=fd)
        with os.fdopen(file_fd, "rb") as stream:
            before = os.fstat(stream.fileno())
            if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_dev != device
                    or (before.st_dev, before.st_ino) != (previous.st_dev, previous.st_ino)):
                result.issue(path, "file_replaced_or_unsafe", incomplete=True)
                return
            if before.st_size > MAX_FILE_BYTES or result.bytes_read + before.st_size > MAX_TOTAL_BYTES:
                result.issue(path, "size_limit", incomplete=True)
                return
            digest = hashlib.sha256()
            compressor = zlib.compressobj(level=1, wbits=31)  # gzip stream, no file written
            compressed_bytes = 0
            file_bytes = 0
            while True:
                if expired():
                    result.issue(path, "time_limit", incomplete=True)
                    return
                # Bound the read even if another process keeps growing the file.
                chunk = stream.read(min(1024**2, MAX_FILE_BYTES - file_bytes + 1,
                                        MAX_TOTAL_BYTES - result.bytes_read + 1))
                if not chunk:
                    break
                file_bytes += len(chunk)
                result.bytes_read += len(chunk)
                if file_bytes > MAX_FILE_BYTES or result.bytes_read > MAX_TOTAL_BYTES:
                    result.issue(path, "size_limit", incomplete=True)
                    return
                digest.update(chunk)
                compressed_bytes += len(compressor.compress(chunk))
            compressed_bytes += len(compressor.flush())
            after = os.fstat(stream.fileno())
            final = os.stat(name, dir_fd=fd, follow_symlinks=False)
            identity = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_nlink)
            if identity(before) != identity(after) or identity(after) != identity(final) or file_bytes != before.st_size:
                result.issue(path, "changed_during_scan", incomplete=True)
                return
            # If the scanner could have changed atime, omit unreliable access dates.
            access_time = _date(before.st_atime) if noatime and before.st_atime_ns == after.st_atime_ns else None
            if access_time is None:
                result.issue(path, "access_time_unreliable")
            try:
                owner = pwd.getpwuid(before.st_uid).pw_name
            except (KeyError, OSError):
                owner = None
            result.files.append(FileMetadata(path, classify(name), before.st_size, digest.hexdigest(), owner,
                                             _date(getattr(before, "st_birthtime", None)),
                                             _date(before.st_mtime), access_time, compressed_bytes))

    def visit(fd, prefix, device, depth):
        with os.scandir(fd) as entries:
            for entry in entries:
                if expired() or result.entries >= MAX_ENTRIES or result.bytes_read > MAX_TOTAL_BYTES:
                    result.issue(prefix or ".", "scan_limit", incomplete=True)
                    return
                result.entries += 1
                name = entry.name
                path = f"{prefix}/{name}" if prefix else name
                try:
                    path.encode("utf-8")
                except UnicodeEncodeError:
                    result.issue(prefix or ".", "unsupported_filename", incomplete=True)
                    continue
                if name.startswith("."):
                    result.issue(path, "hidden_excluded")
                    continue
                if len(path) > 2048:
                    result.issue(prefix or ".", "path_limit", incomplete=True)
                    continue
                try:
                    info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                    if info.st_dev != device or stat.S_ISLNK(info.st_mode):
                        result.issue(path, "link_or_mount_excluded")
                    elif stat.S_ISDIR(info.st_mode):
                        if depth >= MAX_DEPTH:
                            result.issue(path, "depth_limit", incomplete=True)
                            continue
                        child = os.open(name, DIR_FLAGS, dir_fd=fd)
                        try:
                            actual = os.fstat(child)
                            if (actual.st_dev, actual.st_ino) != (info.st_dev, info.st_ino):
                                result.issue(path, "directory_replaced", incomplete=True)
                            else:
                                visit(child, path, device, depth + 1)
                        finally:
                            os.close(child)
                    elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                        read_file(fd, name, path, info, device)
                    else:
                        result.issue(path, "special_or_hardlink_excluded")
                except OSError:
                    result.issue(path, "unavailable_or_changed", incomplete=True)

    try:
        root_fd = os.open(root, DIR_FLAGS)
        try:
            source_fd = os.open(str(source_id), DIR_FLAGS, dir_fd=root_fd)
            try:
                root_device = os.fstat(root_fd).st_dev
                if os.fstat(source_fd).st_dev != root_device:
                    raise OSError("source is a mount")
                visit(source_fd, "", root_device, 0)
            finally:
                os.close(source_fd)
        finally:
            os.close(root_fd)
    except OSError:
        result.issue(".", "source_unavailable", incomplete=True)
        if not result.files:
            result.status = "failed"
    result.files.sort(key=lambda file: file.path)
    return result


VERSION_RE = re.compile(r"^(.+?)[_.-]v([0-9]{1,8})(\.[^./]+)$", re.IGNORECASE)


def version_groups(files: list[FileMetadata]) -> list[dict]:
    groups: dict[tuple, list[tuple[int, str]]] = {}
    for file in files:
        path = PurePosixPath(file.path)
        match = VERSION_RE.fullmatch(path.name)
        if match:
            key = (str(path.parent), match.group(1), match.group(3).lower())
            groups.setdefault(key, []).append((int(match.group(2)), file.path))
    results = []
    for values in groups.values():
        if len({version for version, _ in values}) < 2:
            continue
        newest = max(version for version, _ in values)
        results.append({"latest_version": newest,
                        "current": sorted(path for version, path in values if version == newest),
                        "older": sorted(path for version, path in values if version < newest)})
    return sorted(results, key=lambda group: group["current"])


def summarize(files: list[FileMetadata], *, stale_days: int = 365) -> dict:
    """Reuse the existing ecology formula, and expose version candidates separately."""
    info = [AssetInfo(file.path, file.path, file.size_bytes, file.content_hash,
                      file.modified_at, file.accessed_at) for file in files]
    summary = assess_assets(info, stale_days=stale_days)
    groups = version_groups(files)
    version_paths = {path for group in groups for path in group["older"]}
    reasons = {}
    for recommendation in summary["recommendations"]:
        if recommendation["potential_bytes"] is not None:
            reasons.setdefault(recommendation["asset_id"], []).append(recommendation["type"])
    for path in version_paths:
        reasons.setdefault(path, []).append("REVIEW_OLDER_VERSION")
    summary.update({
        "version_groups": groups,
        "older_version_bytes": sum(file.size_bytes for file in files if file.path in version_paths),
        "combined_candidate_bytes": sum(file.size_bytes for file in files if file.path in reasons),
        "candidate_reasons": reasons,
    })
    return summary
