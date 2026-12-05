"""Private state paths shared by persistence and offline administration.

These checks do not open a Store or initialize the database schema.
"""

import os
import stat

from .errors import BridgeError
from .platform_paths import is_link, make_private_directory, native_path, open_nofollow, private_metadata


def _private_directory(path):
    directory = native_path(path)
    try:
        # Reject symlinks before creating anything; resolve() would hide them.
        for component in reversed((directory, *directory.parents)):
            try:
                metadata = component.lstat()
            except FileNotFoundError:
                try:
                    make_private_directory(component)
                except FileExistsError:
                    pass
                metadata = component.lstat()
            if is_link(metadata) or not stat.S_ISDIR(metadata.st_mode):
                raise BridgeError("unsafe_state_directory")
        metadata = directory.lstat()
        if not private_metadata(directory, metadata, 0o700):
            raise BridgeError("unsafe_state_directory")
    except BridgeError:
        raise
    except OSError:
        raise BridgeError("state_directory_unavailable") from None
    return directory


def _private_database_file(directory):
    path = directory / "bridge.sqlite3"
    try:
        fd = open_nofollow(path, os.O_RDWR | os.O_CREAT)
        try:
            metadata = os.fstat(fd)
            if (not stat.S_ISREG(metadata.st_mode) or not private_metadata(path, metadata, 0o600) or metadata.st_nlink != 1):
                raise BridgeError("unsafe_database_file")
        finally:
            os.close(fd)
        for suffix in ("-wal", "-shm", "-journal"):
            auxiliary = path.with_name(path.name + suffix)
            try:
                metadata = auxiliary.lstat()
            except FileNotFoundError:
                continue
            if (not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1
                    or not private_metadata(auxiliary, metadata, 0o600)):
                raise BridgeError("unsafe_database_file")
    except BridgeError:
        raise
    except OSError:
        raise BridgeError("unsafe_database_file") from None
    return path

