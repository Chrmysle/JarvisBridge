"""Filesystem and process primitives for the native service account."""

import errno
import os
from pathlib import Path
import stat
import sys

from .errors import BridgeError

WINDOWS = os.name == "nt"


def data_directory():
    if WINDOWS:
        return Path(os.environ["LOCALAPPDATA"]) / "WeChat Dot Bridge"
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/WeChat Dot Bridge"
    return Path.home() / ".local/share/wechat-dot-bridge"


def account_lock_directory():
    if WINDOWS or sys.platform == "darwin":
        return data_directory() / "locks"
    return Path.home() / ".local/state/wechat-dot-bridge/locks"


def native_path(path):
    path = Path(os.path.abspath(path))
    if sys.platform == "darwin" and len(path.parts) > 1 and path.parts[1] in {"tmp", "var"}:
        alias = Path("/") / path.parts[1]
        expected = Path("/private") / path.parts[1]
        if alias.is_symlink() and alias.resolve() == expected:
            return expected.joinpath(*path.parts[2:])
    return path


def is_link(metadata):
    return stat.S_ISLNK(metadata.st_mode) or bool(
        getattr(metadata, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def check_ancestors(path):
    for component in (path, *path.parents):
        try:
            metadata = component.lstat()
        except FileNotFoundError:
            continue
        if is_link(metadata):
            raise BridgeError("unsafe_path")


def make_private_directory(path):
    if WINDOWS:
        from .windows_security import create_directory

        create_directory(path)
    else:
        path.mkdir(mode=0o700)


def private_metadata(path, metadata, mode, *, exact=True):
    if is_link(metadata):
        return False
    if WINDOWS:
        from .windows_security import is_private

        return is_private(path)
    permissions = stat.S_IMODE(metadata.st_mode)
    return metadata.st_uid == os.geteuid() and (permissions == mode if exact else not permissions & 0o077)


def open_nofollow(path, flags, mode=0o600):
    if WINDOWS:
        check_ancestors(Path(path))
        flags |= os.O_BINARY
    else:
        flags |= os.O_NOFOLLOW
    return os.open(path, flags, mode)


def lock_descriptor(fd):
    if WINDOWS:
        import msvcrt

        os.lseek(fd, 0, os.SEEK_SET)
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError as error:
            if error.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                raise BlockingIOError(errno.EAGAIN, "already_running") from None
            raise
    else:
        import fcntl

        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def sync_directory(path):
    if not WINDOWS:
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
