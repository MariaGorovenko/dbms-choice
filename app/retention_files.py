"""Actual file operations restricted to the known, expendable demo fixtures."""
from contextlib import contextmanager
import hashlib
import os
import stat
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from app.inventory import DIR_FLAGS, FILE_FLAGS

# These exact original demo payloads, not arbitrary files with matching names.
DEMO_DISPOSABLE = {
    "orders_copy.csv": b"id,total\n1,100\n2,150\n",
    "report_v1.json": b'{"version":1,"orders":1}\n',
    "old_export.json": b'{"archival":true}\n',
}
ARCHIVE_DIR = ".retention"


def known_demo_asset(asset):
    payload = DEMO_DISPOSABLE.get(asset.path_or_name)
    return (payload is not None and asset.asset_type == "export"
            and asset.size_bytes == len(payload)
            and asset.content_hash == hashlib.sha256(payload).hexdigest())


def identity(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink,
            info.st_size, info.st_mtime_ns, info.st_ctime_ns)


@contextmanager
def source_directory(root: Path, source_id: UUID):
    root_fd = os.open(root, DIR_FLAGS)
    try:
        fd = os.open(str(source_id), DIR_FLAGS, dir_fd=root_fd)
        try:
            if os.fstat(fd).st_dev != os.fstat(root_fd).st_dev:
                raise OSError("Unexpected source mount")
            yield fd
        finally:
            os.close(fd)
    finally:
        os.close(root_fd)


def verified_file(fd, name, asset, device):
    """Read only a tiny allowlisted fixture; reject links, changes and wrong dates."""
    if not known_demo_asset(asset):
        raise OSError("Protected file")
    expected = DEMO_DISPOSABLE[asset.path_or_name]
    before = os.stat(name, dir_fd=fd, follow_symlinks=False)
    if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or
            before.st_dev != device or before.st_size != len(expected)):
        raise OSError("Unsafe file")
    if datetime.fromtimestamp(before.st_mtime, timezone.utc) != asset.modified_at_source:
        raise OSError("Metadata changed; scan again")
    with os.fdopen(os.open(name, FILE_FLAGS, dir_fd=fd), "rb") as stream:
        actual = os.fstat(stream.fileno())
        if identity(actual) != identity(before) or stream.read(len(expected) + 1) != expected:
            raise OSError("File changed; scan again")
        if identity(os.fstat(stream.fileno())) != identity(before):
            raise OSError("File changed")
    if identity(os.stat(name, dir_fd=fd, follow_symlinks=False)) != identity(before):
        raise OSError("File changed")
    return before


def archive_file(root: Path, source_id: UUID, asset, *, recovery_only=False):
    """Move the file to a hidden per-source archive; never overwrite.

    Retry can recognize the exact already-moved file after a database failure.
    Source-level DB lock serializes application operations. The host directory
    is trusted and must not be concurrently edited during mutations.
    """
    if not known_demo_asset(asset):
        raise OSError("Protected file")
    with source_directory(root, source_id) as fd:
        try:
            os.mkdir(ARCHIVE_DIR, mode=0o700, dir_fd=fd)
        except FileExistsError:
            pass
        archive = os.open(ARCHIVE_DIR, DIR_FLAGS, dir_fd=fd)
        try:
            device = os.fstat(fd).st_dev
            if os.fstat(archive).st_dev != device:
                raise OSError("Unexpected archive mount")
            name = str(asset.id)
            try:
                os.stat(name, dir_fd=archive, follow_symlinks=False)
            except FileNotFoundError:
                pass
            else:
                try:
                    os.stat(asset.path_or_name, dir_fd=fd, follow_symlinks=False)
                except FileNotFoundError:
                    verified_file(archive, name, asset, device)
                    return  # Recovery after successful move, before DB commit.
                raise OSError("Archive destination exists")
            if recovery_only:
                raise FileNotFoundError("No archived file to recover")
            verified_file(fd, asset.path_or_name, asset, device)
            # Exclusive application lock and private archive dir guard destination.
            os.rename(asset.path_or_name, name, src_dir_fd=fd, dst_dir_fd=archive)
        finally:
            os.close(archive)


def delete_file(root: Path, source_id: UUID, asset):
    """Explicitly authorized physical unlink, only of a verified demo fixture."""
    if not known_demo_asset(asset):
        raise OSError("Protected file")
    with source_directory(root, source_id) as fd:
        verified_file(fd, asset.path_or_name, asset, os.fstat(fd).st_dev)
        os.unlink(asset.path_or_name, dir_fd=fd)
