"""Launch the official Secure MCP Tunnel with one private stdio bridge."""

import argparse
import getpass
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import warnings

from .errors import BridgeError
from .platform_paths import WINDOWS, check_ancestors, data_directory, native_path, open_nofollow, private_metadata
from .private_paths import _private_directory

SETTINGS = {"JARVIS_TUNNEL_BIN", "JARVIS_TUNNEL_ID", "JARVIS_TUNNEL_KEY"}
SYSTEM_ENV = {"HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "SYSTEMROOT", "WINDIR", "PATH",
              "PATHEXT", "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL", "USERNAME", "USER", "COMSPEC"}
_MAX_SETTINGS_BYTES = 8192
_RUNTIME_KEY_ENV = "CONTROL_PLANE_API_KEY"
_WINDOWS_SERVICE_JOB = None


def _new_file(path, contents):
    with os.fdopen(open_nofollow(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL), "wb") as target:
        target.write(contents)
        target.flush()
        os.fsync(target.fileno())


def _private_file(path, size):
    with os.fdopen(open_nofollow(path, os.O_RDONLY), "rb") as source:
        metadata = os.fstat(source.fileno())
        if (not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1
                or not private_metadata(path, metadata, 0o600) or metadata.st_size > size):
            raise BridgeError("unsafe_settings")
        data = source.read(size + 1)
        if len(data) > size:
            raise BridgeError("unsafe_settings")
        return data


def _settings(directory):
    output = {}
    for line in _private_file(directory / ".env", _MAX_SETTINGS_BYTES).decode("utf-8-sig").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        name, sep, value = line.partition("=")
        name, value = name.strip(), value.strip()
        if not sep or name not in SETTINGS or name in output or not value:
            raise BridgeError("invalid_settings")
        output[name] = value
    if output.keys() != SETTINGS:
        raise BridgeError("invalid_settings")
    return output


def _validate_tunnel_settings(settings):
    identity = settings["JARVIS_TUNNEL_ID"]
    if not re.fullmatch(r"tunnel_[0-9a-f]{32}", identity):
        raise BridgeError("invalid_tunnel_id")
    if not re.fullmatch(r"sk-[A-Za-z0-9_-]{20,512}", settings["JARVIS_TUNNEL_KEY"]):
        raise BridgeError("invalid_runtime_key")
    binary = Path(settings["JARVIS_TUNNEL_BIN"])
    if not binary.is_absolute() or not binary.is_file():
        raise BridgeError("tunnel_binary_missing")
    return binary, identity


def _quoted(value):
    # The official client's command parser supports both quote styles and
    # consumes backslash escapes inside double quotes. This is argv, not shell.
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _profile(directory, identity):
    python = Path(sys.executable)
    if WINDOWS and python.name.lower() == "pythonw.exe":
        python = python.with_name("python.exe")
    config = directory / "bridge.json"
    _private_file(config, 16384)
    argv = [python, "-I", "-m", "wechat_dot_bridge", "--config", config, "serve"]
    if any(any(character in str(arg) for character in "\n\r\x00") for arg in argv):
        raise BridgeError("unsupported_path")
    return {
        "config_version": 1,
        "control_plane": {"base_url": "https://api.openai.com", "tunnel_id": identity,
                          "api_key": "env:" + _RUNTIME_KEY_ENV},
        "health": {"listen_addr": "127.0.0.1:0", "url_file": str(directory / "tunnel-health.url")},
        "log": {"level": "warn", "format": "json"},
        "mcp": {"commands": [{"channel": "main", "command": " ".join(map(_quoted, argv))}],
                "stdio_failure_policy": "restart"},
    }


def _run(directory, action, background):
    from .cli import acquire_lock

    settings = _settings(directory)
    binary, identity = _validate_tunnel_settings(settings)
    with acquire_lock(directory / "tunnel-launch.lock") as lock:
        profile = _profile(directory, identity)
        path = directory / "tunnel.launch.yaml"
        if path.exists() or path.is_symlink():
            _private_file(path, 8192)
            path.unlink()
        _new_file(path, json.dumps(profile, ensure_ascii=False).encode("utf-8"))
        health = directory / "tunnel-health.url"
        check_ancestors(health)
        # Unlink a stale readiness URL before this instance starts.
        if action == "run":
            health.unlink(missing_ok=True)
        environment = {key: value for key, value in os.environ.items() if key.upper() in SYSTEM_ENV}
        environment[_RUNTIME_KEY_ENV] = settings["JARVIS_TUNNEL_KEY"]
        argv = [str(binary), action, "--profile-file", str(path)]
        runtime_only = binary.stem.lower() == "tunnel-client-runtime"
        if action == "doctor":
            if runtime_only:
                raise BridgeError("doctor_requires_full_client")
            argv.append("--explain")
        elif not runtime_only:
            argv.extend(["--admin-ui.log-buffer-events", "256"])
        # The bridge rejects its working directory as private state. All
        # paths in the generated profile are absolute.
        working_directory = Path(directory.anchor)
        flags = subprocess.CREATE_NO_WINDOW if WINDOWS and background else 0
        sink = subprocess.DEVNULL if background else None
        if WINDOWS and background:
            _join_windows_service_job()
        if not WINDOWS and action == "run" and background:
            # Keep one supervisor-owned process. Pass the launcher lock across
            # exec so doctor and parallel launchers cannot rewrite its profile.
            with open(os.devnull, "wb") as discard:
                for fd in (1, 2):
                    os.dup2(discard.fileno(), fd)
            os.set_inheritable(lock.fileno(), True)
            os.chdir(working_directory)
            os.execve(binary, argv, environment)
        code = subprocess.run(argv, cwd=working_directory, env=environment, stdin=sink, stdout=sink, stderr=sink,
                              creationflags=flags, check=False).returncode
        return code


def _join_windows_service_job():
    """Close the tunnel process tree when Task Scheduler stops the launcher."""
    import win32api
    import win32job

    global _WINDOWS_SERVICE_JOB
    job = win32job.CreateJobObject(None, "")
    policy = win32job.QueryInformationJobObject(job, win32job.JobObjectExtendedLimitInformation)
    policy["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    win32job.SetInformationJobObject(job, win32job.JobObjectExtendedLimitInformation, policy)
    win32job.AssignProcessToJobObject(job, win32api.GetCurrentProcess())
    _WINDOWS_SERVICE_JOB = job


def _credentials(directory, binary):
    if (directory / ".env").exists():
        raise BridgeError("settings_exist")
    if not sys.stdin.isatty() or sys.stderr is None:
        raise BridgeError("interactive_terminal_required")
    value = str(native_path(binary))
    if any(character in value for character in "\n\r\x00") or not Path(value).is_file():
        raise BridgeError("tunnel_binary_missing")
    identity = input("Tunnel ID: ").strip()
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        key = getpass.getpass("Tunnel runtime key (hidden): ").strip()
    settings = dict(zip(("JARVIS_TUNNEL_BIN", "JARVIS_TUNNEL_ID", "JARVIS_TUNNEL_KEY"), (value, identity, key)))
    _validate_tunnel_settings(settings)
    _new_file(directory / ".env", "".join(f"{k}={v}\n" for k, v in settings.items()).encode("utf-8"))


def main(argv=None):
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=data_directory())
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("init", help="Initialize a private bridge.json if absent")
    credentials = sub.add_parser("credentials", help="Save the official tunnel credentials from a local terminal")
    credentials.add_argument("--tunnel-bin", required=True, type=Path)
    sub.add_parser("doctor", help="Run the official preflight")
    sub.add_parser("run", help="Run the private MCP tunnel").add_argument("--background", action="store_true")
    args = parser.parse_args(argv)
    try:
        path = native_path(args.directory)
        if path in {Path.home(), Path.cwd(), Path(path.anchor)}:
            raise BridgeError("unsafe_path")
        directory = _private_directory(path)
        if args.action == "init":
            config = {"state_dir": str(directory), "callback_hosts": [], "dot_notifications": False}
            path = directory / "bridge.json"
            if path.exists():
                _private_file(path, 16384)
            else:
                _new_file(path, json.dumps(config, ensure_ascii=False, indent=2).encode("utf-8"))
            print(str(path))
        elif args.action == "credentials":
            _credentials(directory, args.tunnel_bin)
        else:
            return _run(directory, args.action, getattr(args, "background", False))
    except KeyboardInterrupt:
        return 130
    except Exception as error:
        # pythonw has no stderr. Task Scheduler still records the exit code.
        if sys.stderr is not None:
            print(json.dumps({"error": error.code if isinstance(error, BridgeError) else "tunnel_launch_failed"}),
                  file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
