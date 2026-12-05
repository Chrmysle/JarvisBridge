#!/usr/bin/env python3
"""Write a native user service for macOS launchd or Linux systemd."""

import argparse
import os
from pathlib import Path
import plistlib
import sys

from wechat_dot_bridge.platform_paths import data_directory, native_path
from wechat_dot_bridge.tunnel import _new_file, _profile, _settings, _validate_tunnel_settings

LABEL = "org.wechat-dot-bridge.tunnel"


def _systemd_quote(argument):
    value = str(argument).replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$")
    return f'"{value}"'


def service_definition(platform, arguments):
    if platform == "darwin":
        return (Path.home() / "Library" / "LaunchAgents" / (LABEL + ".plist"),
                plistlib.dumps({
                    "Label": LABEL, "ProgramArguments": arguments, "RunAtLoad": True,
                    "KeepAlive": True, "ThrottleInterval": 15, "ProcessType": "Background",
                    "StandardOutPath": "/dev/null", "StandardErrorPath": "/dev/null",
                }))
    if platform == "linux":
        command = " ".join(_systemd_quote(argument) for argument in arguments)
        directory = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "systemd" / "user"
        text = (
            "[Unit]\nDescription=Private WeChat Dot Bridge\nAfter=network-online.target\n"
            f"[Service]\nExecStart={command}\n"
            "Restart=always\nRestartSec=15\nUMask=0077\nNice=5\nNoNewPrivileges=true\n"
            "KillMode=control-group\nTimeoutStopSec=45\nStandardOutput=null\nStandardError=null\n"
            "[Install]\nWantedBy=default.target\n"
        )
        return directory / "jarvis-bridge.service", text.encode("utf-8")
    raise ValueError("unsupported_platform")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=data_directory())
    args = parser.parse_args()
    os.umask(0o077)
    try:
        directory = native_path(args.directory)
        _, identity = _validate_tunnel_settings(_settings(directory))
        _profile(directory, identity)
        arguments = [sys.executable, "-I", "-m", "wechat_dot_bridge.tunnel",
                     "--directory", str(directory), "run", "--background"]
        if any(any(c in value for c in "\n\r\x00") for value in arguments):
            raise ValueError("unsupported_path")
        path, contents = service_definition(sys.platform, arguments)
        path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        _new_file(path, contents)
        print(path)
        return 0
    except Exception as error:
        print("Service installation failed: " + type(error).__name__, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
